#!/usr/bin/env python3
"""Zmux — servidor MCP (streamable HTTP) para que un agente controle el movil.

Diseno deliberado: solo stdlib + flask. Nada de pydantic/uvicorn/SDK de PyPI, porque
en Termux/Android exigen compilar pydantic-core en Rust en un SoC de gama de entrada.

Archivos:
  ~/Zmux/server.py     este fichero
  ~/.local/share/zmux/token  token privado para /mcp?token=... (se genera al primer arranque)
  ~/Zmux/config.env    KEY=VALUE para reconfigurar sin tocar codigo
  ~/Zmux/logs/audit.log 1 linea JSON por llamada
  ~/Zmux/spill/        salidas truncadas, completas, para leer por trozos

Config (env o config.env):
  PHONE_MCP_HOST=127.0.0.1  PHONE_MCP_PORT=8002  PHONE_MCP_READONLY=1
  PHONE_MCP_TIMEOUT=30      PHONE_MCP_MAX_TIMEOUT=300  PHONE_MCP_MAX_OUT=200000
  PHONE_MCP_TMP=/data/local/tmp  PHONE_MCP_TOKEN=<token fijo opcional>


"""

__version__ = "0.1.0-dev"
import base64
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import shlex
import signal
import shutil
import subprocess
import sys
import time
import threading
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATE, LOGS, SPILL = ROOT / "state", ROOT / "logs", ROOT / "spill"
JOBS = STATE / "jobs"
for _d in (STATE, LOGS, SPILL, JOBS):
    _d.mkdir(parents=True, exist_ok=True)

TMP_LOCAL = ROOT / "tmp"
TMP_LOCAL.mkdir(parents=True, exist_ok=True)


def tmp_dir() -> str:
    """Directorio de paso: /data/local/tmp si sirve (root puede escribir ahi), si no ~/Zmux/tmp."""
    c = CONFIG.get("tmp", "") if isinstance(CONFIG, dict) else ""
    return c


def usable(d: str) -> bool:
    try:
        p = Path(d)
        if not d or not p.is_dir():
            return False
        probe = p / f".probe{os.getpid()}"
        probe.write_text("x")
        probe.unlink()
        return True
    except OSError:
        return False


def T() -> str:
    return tmp_dir() if usable(tmp_dir()) else str(TMP_LOCAL)


TERMUX_BIN = os.environ.get("PREFIX", "/data/data/com.termux/files/usr") + "/bin"

CONFIG_FILE = ROOT / "config.env"
if CONFIG_FILE.exists():
    for _line in CONFIG_FILE.read_text(errors="replace").splitlines():
        _line = _line.strip()
        if not _line or _line.startswith("#") or "=" not in _line:
            continue
        _k, _v = _line.split("=", 1)
        os.environ.setdefault(_k.strip(), _v.strip().strip('"').strip("'"))


def _env(key, default, cast=str):
    v = os.environ.get(key)
    if v is None or v == "":
        return default
    return cast(v) if cast is not str else v


CONFIG = {
    "host": _env("PHONE_MCP_HOST", "127.0.0.1"),
    "port": _env("PHONE_MCP_PORT", 8002, int),
    "readonly": _env("PHONE_MCP_READONLY", "1") in ("1", "true", "yes"),
    "approval_required": _env("PHONE_MCP_APPROVAL_REQUIRED", "0") in ("1", "true", "yes"),
    "approval_timeout": _env("PHONE_MCP_APPROVAL_TIMEOUT", 120, int),
    "github_readonly": _env("PHONE_MCP_GITHUB_READONLY", "1") in ("1", "true", "yes"),
    "timeout": _env("PHONE_MCP_TIMEOUT", 30, int),
    "max_timeout": _env("PHONE_MCP_MAX_TIMEOUT", 300, int),
    "max_out": _env("PHONE_MCP_MAX_OUT", 200000, int),
    "tmp": _env("PHONE_MCP_TMP", "/data/local/tmp"),
    # Main MCP authentication is mandatory and query-token-only.
    "auth_required": True,
    # Root is opt-in; never invoke su(1) unless explicitly enabled.
    "allow_root": _env("PHONE_MCP_ALLOW_ROOT", "0") in ("1", "true", "yes"),
}

# --------------------------------------------------------------------------- ADB
def adb_run(args, timeout=20, binary=False):
    """Ejecuta ADB contra el unico dispositivo conectado y autorizado."""
    try:
        probe = subprocess.run(
            ["adb", "devices"], capture_output=True, text=True, timeout=8
        )
        devices = [
            line.split()[0] for line in probe.stdout.splitlines()[1:]
            if len(line.split()) >= 2 and line.split()[1] == "device"
        ]
        if len(devices) != 1:
            msg = f"ADB requiere exactamente un dispositivo conectado; encontrados: {len(devices)}"
            return (b"" if binary else msg), 1

        cmd = ["adb", "-s", devices[0], *map(str, args)]
        p = subprocess.run(
            cmd, capture_output=True, timeout=timeout,
            text=not binary, errors=None if binary else "replace"
        )
        return p.stdout, p.returncode
    except subprocess.TimeoutExpired:
        return (b"" if binary else "<timeout ADB>"), 124
    except Exception as e:
        return (b"" if binary else f"<error ADB: {e}>"), 1


PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")
SERVER_INFO = {"name": "zmux", "version": __version__}

# --------------------------------------------------------------------------- auth
TOKEN_FILE = ROOT / "token"


def load_token():
    fixed = os.environ.get("PHONE_MCP_TOKEN", "").strip()
    if fixed:
        return fixed
    if TOKEN_FILE.exists():
        t = TOKEN_FILE.read_text(errors="replace").strip()
        if t:
            return t
    t = secrets.token_urlsafe(24)
    TOKEN_FILE.write_text(t + "\n")
    try:
        os.chmod(TOKEN_FILE, 0o600)
    except OSError:
        pass
    return t


# The main MCP endpoint authenticates only with /mcp?token=... .
# The secret is generated once and stored in ROOT/token with mode 0600.
TOKEN = load_token()

def authorized() -> bool:
    # Query-string token is the only supported MCP authentication method.
    supplied = request.args.get("token", "") if request.path == "/mcp" else ""
    return bool(TOKEN and supplied and hmac.compare_digest(supplied, TOKEN))


# ----------------------------------------------------------------------- utilidades
def sh(cmd, timeout=None, cwd=None, root=False, binary=False):
    """Ejecuta en shell. Con root=True envuelve en `su -c`, salvo modo allow_root=0."""
    root = bool(root) and CONFIG["allow_root"]
    if root and not cmd.lstrip().startswith(("su ", "su\t")):
        # su arranca con PATH=/system/bin, asi que sin esto NO VE nada de Termux
        # (pngtopnm, gh, python, grep de GNU...). Exportamos el PATH completo.
        wrapped = f'export PATH="{TERMUX_BIN}:/system/bin:/system/xbin:$PATH"; ' + cmd
        cmd = "su -c " + shlex.quote(wrapped)
    t = min(int(timeout or CONFIG["timeout"]), CONFIG["max_timeout"])
    try:
        # OJO: errors= solo es legal con texto; con binary=True reventaba (v2.1 lo midio)
        kw = {} if binary else {"errors": "replace"}
        p = subprocess.run(cmd, shell=True, cwd=cwd, timeout=t,
                           capture_output=True, text=not binary, **kw)
    except subprocess.TimeoutExpired:
        return (b"" if binary else f"<timeout a los {t}s; usa spawn() para trabajo largo>"), 124
    except Exception as e:                                    # noqa: BLE001
        return (b"" if binary else f"<error ejecutando: {e}>"), 1
    if binary:
        return p.stdout, p.returncode
    return (p.stdout or "") + (p.stderr or ""), p.returncode


def cap(text, tag="out"):
    """Trunca a max_out y vuelca lo completo a disco para poder leerlo por partes."""
    text = text if isinstance(text, str) else json.dumps(text, ensure_ascii=False, indent=1)
    if "[TRUNCADO" in text[:len(text) // 2 + 40]:      # ya truncado antes: no duplicar
        return text, None
    n = len(text)
    if n <= CONFIG["max_out"]:
        return text, None
    f = SPILL / f"{int(time.time())}-{tag}.txt"
    f.write_text(text, errors="replace")
    return (text[:CONFIG["max_out"]] +
            f"\n\n...[TRUNCADO: {n} bytes totales. Copia entera en \"{f}\" "
            f"(offset={CONFIG['max_out']} para continuar con fs_read)]"), str(f)


def audit(tool, args, ok, ms, extra=""):
    red = {k: ("<omitted>" if k in ("content", "b64", "cmd", "text", "password", "token") else v)
           for k, v in (args or {}).items()}
    rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "tool": tool, "ok": ok, "ms": ms,
           "args_sha1": hashlib.sha1(json.dumps(args, sort_keys=True, ensure_ascii=False)
                                     .encode()).hexdigest()[:12], "args": red, "err": extra[:200]}
    with (LOGS / "audit.log").open("a") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


def truthy(v):
    return v is True or (isinstance(v, str) and v.strip().lower() in ("1", "true", "yes", "si", "sí"))


# ------------------------------------------------------------------------- registro
TOOLS = {}
BLOCKED_BY_READONLY = {"write", "danger", "run"}


class Tool:
    def __init__(self, name, desc, params, fn, kind="read", destructive=False):
        self.name, self.desc, self.fn = name, desc, fn
        self.kind, self.destructive = kind, destructive
        props, required = {}, []
        for pname, spec in params.items():
            ptype, pdesc = spec[0], spec[1]
            entry = {"type": ptype, "description": pdesc}
            if len(spec) > 2:
                entry["default"] = spec[2]
            else:
                required.append(pname)
            if ptype == "integer" and len(spec) > 3:
                entry["minimum"] = spec[3]
            props[pname] = entry
        self.schema = {"type": "object", "properties": props}
        if required:
            self.schema["required"] = required


def tool(name, desc, params=None, kind="read", destructive=False):
    def deco(fn):
        TOOLS[name] = Tool(name, desc, params or {}, fn, kind, destructive)
        return fn
    return deco


def text(s, **kw):
    d = {"type": "text", "text": s if isinstance(s, str) else str(s)}
    return {"content": [d], **kw}


def img(b64, mime="image/png"):
    return {"content": [{"type": "image", "data": b64, "mimeType": mime}]}


# Optional GitHub integration: stdlib-only, credential stored outside this workspace.
try:
    from github_mcp import register as _register_github_tools
    _register_github_tools(tool, text)
except Exception as _github_import_error:  # keep phone-control server available if extension fails
    print(f"[Zmux] GitHub extension unavailable: {_github_import_error}", file=sys.stderr)


# Optional Composio gateway: live tool discovery/execution via the Composio REST API.
# Credentials stay in config.env/environment; the Android MCP core remains independent.
try:
    from composio_mcp import register as _register_composio_tools
    _register_composio_tools(tool, text, CONFIG, TOOLS)
except Exception as _composio_import_error:
    print(f"[Zmux] Composio extension unavailable: {_composio_import_error}", file=sys.stderr)


# Optional official Chrome DevTools MCP bridge. It is lazy-started on tools/list,
# runs as a managed stdio child of Zmux, and never exposes a public CDP port.
try:
    from chrome_mcp import ChromeDevToolsMCP
    CHROME_MCP = ChromeDevToolsMCP(
        endpoint=os.environ.get("CHROME_DEVTOOLS_URL", "http://127.0.0.1:9223"),
        log_path=LOGS / "chrome-devtools-mcp.log",
    )
    CHROME_TOOLS_LOADED = False
    CHROME_MCP_ERROR = ""
except Exception as _chrome_import_error:
    CHROME_MCP = None
    CHROME_TOOLS_LOADED = False
    CHROME_MCP_ERROR = str(_chrome_import_error)


def load_chrome_tools():
    global CHROME_TOOLS_LOADED, CHROME_MCP_ERROR
    if CHROME_TOOLS_LOADED or CHROME_MCP is None:
        return
    try:
        for spec in CHROME_MCP.list_tools():
            original_name = spec.get("name", "")
            if not original_name or not isinstance(spec.get("inputSchema"), dict):
                continue
            exposed_name = "chrome_" + original_name
            if exposed_name in TOOLS:
                continue
            def _make_call(tool_name):
                return lambda args: CHROME_MCP.call_tool(tool_name, args)
            item = Tool(exposed_name,
                        "Chrome DevTools: " + spec.get("description", original_name),
                        {}, _make_call(original_name))
            item.schema = spec["inputSchema"]
            item.fn = _make_call(original_name)
            TOOLS[exposed_name] = item
        CHROME_TOOLS_LOADED = True
        CHROME_MCP_ERROR = ""
    except Exception as exc:
        CHROME_MCP_ERROR = f"{type(exc).__name__}: {exc}"
        print(f"[Zmux] Chrome DevTools MCP unavailable: {CHROME_MCP_ERROR}", file=sys.stderr)


# Optional local semantic/keyword memory MCP bridge (Termux-native Node + SQLite FTS5).
try:
    from memory_mcp import MemoryMCP
    MEMORY_MCP = MemoryMCP()
    MEMORY_TOOLS_LOADED = False
    MEMORY_MCP_ERROR = ""
except Exception as _memory_import_error:
    MEMORY_MCP = None
    MEMORY_TOOLS_LOADED = False
    MEMORY_MCP_ERROR = str(_memory_import_error)

def load_memory_tools():
    global MEMORY_TOOLS_LOADED, MEMORY_MCP_ERROR
    if MEMORY_TOOLS_LOADED or MEMORY_MCP is None:
        return
    try:
        for spec in MEMORY_MCP.list_tools():
            original_name = spec.get("name", "")
            schema = spec.get("inputSchema")
            if not original_name or not isinstance(schema, dict):
                continue
            exposed_name = "memory_" + original_name
            if exposed_name in TOOLS:
                continue
            def _make_call(tool_name):
                return lambda args: MEMORY_MCP.call_tool(tool_name, args)
            kind = ("danger" if original_name in ("delete_memory", "delete_memories", "delete_relationship")
                    else "write" if original_name in ("store_memory", "store_memories", "update_memory", "create_relationship")
                    else "read")
            item = Tool(exposed_name, "Memory MCP: " + spec.get("description", original_name),
                        {}, _make_call(original_name), kind=kind,
                        destructive=original_name in ("delete_memory", "delete_memories", "delete_relationship"))
            item.schema = schema
            TOOLS[exposed_name] = item
        MEMORY_TOOLS_LOADED = True
        MEMORY_MCP_ERROR = ""
    except Exception as exc:
        MEMORY_MCP_ERROR = f"{type(exc).__name__}: {exc}"
        print(f"[Zmux] Memory MCP unavailable: {MEMORY_MCP_ERROR}", file=sys.stderr)


# ============================================================================ TOOLS
# ---- shell y trabajo en segundo plano --------------------------------------------
@tool("shell", "Ejecuta un comando shell en el movil y devuelve stdout+stderr. Bloqueado en modo solo lectura.",
      {"cmd": ("string", "comando a ejecutar"),
       "timeout": ("integer", "segundos", 30, 1),
       "cwd": ("string", "directorio de trabajo", "")}, kind="run")
def t_shell(args):
    out, rc = sh(args["cmd"], args.get("timeout"), args.get("cwd") or None, False)
    return text(f"exit={rc}\n{out}" if out.strip() else f"exit={rc} (sin salida)")


# Optional Shizuku shell backend. ADB remains the default for existing tools.
RISH_BIN = Path(os.environ.get("ZMUX_RISH_BIN", str(Path.home() / "bin" / "rish")))


@tool("shizuku_shell", "Ejecuta un comando como Android shell (UID 2000) mediante Shizuku/rish. No sustituye ADB.",
      {"cmd": ("string", "comando para el shell de Android"),
       "timeout": ("integer", "segundos", 20, 1),
       "cwd": ("string", "directorio de trabajo opcional", "")}, kind="run")
def t_shizuku_shell(args):
    dex = RISH_BIN.with_name("rish_shizuku.dex")
    if not RISH_BIN.is_file() or not os.access(RISH_BIN, os.X_OK):
        return text(f"Shizuku no disponible: launcher ausente o no ejecutable: {RISH_BIN}")
    if not dex.is_file():
        return text(f"Shizuku no disponible: DEX ausente: {dex}")
    timeout = min(int(args.get("timeout") or 20), CONFIG["max_timeout"])
    try:
        proc = subprocess.run(
            [str(RISH_BIN), "-c", args["cmd"]],
            cwd=args.get("cwd") or None,
            capture_output=True, text=True, errors="replace", timeout=timeout,
        )
        out = (proc.stdout or "") + (proc.stderr or "")
        return text(f"uid=2000 expected; exit={proc.returncode}\n{out}" if out.strip()
                    else f"uid=2000 expected; exit={proc.returncode} (sin salida)")
    except subprocess.TimeoutExpired:
        return text(f"Shizuku timeout tras {timeout}s; resultado desconocido, no se reintento.")
    except OSError as exc:
        return text(f"No se pudo iniciar rish: {type(exc).__name__}: {exc}")


@tool("spawn", "Lanza un comando en segundo plano que SOBREVIVE a la llamada (sin limite de 60s). "
      "Devuelve job_id para consultarlo con job_out/job_kill. Root esta deshabilitado.",
      {"cmd": ("string", "comando"), "name": ("string", "etiqueta opcional", "")}, kind="run")
def t_spawn(args):
    args = dict(args)
    if "path" in args and args["path"]:
        args["path"] = os.path.expanduser(str(args["path"]))
    jid = time.strftime("%H%M%S") + "-" + uuid.uuid4().hex[:6]
    d = JOBS / jid
    d.mkdir(parents=True, exist_ok=True)
    cmd = args["cmd"]
    # Un solo sh -c para todo: si el `echo $? > rc.txt` fuera un comando aparte del
    # shell padre, la redireccion creaba rc.txt vacio y el estado se leia a medias.
    inner = f"{cmd} > out.txt 2>&1; echo $? > rc.txt; echo end > state.txt"
    (d / "cmd").write_text(args["cmd"], errors="replace")
    (d / "name").write_text(args.get("name") or "", errors="replace")
    subprocess.Popen(f"setsid nohup sh -c {shlex.quote(inner)} >/dev/null 2>&1 < /dev/null &",
                     shell=True, cwd=d)
    return text(f"job_id={jid} dir={d}")


# Compatibility aliases: test whether connector filtering is name-based.
@tool("termux_exec", "Ejecuta un comando en Termux. Bloqueado en modo solo lectura.",
      {"cmd": ("string", "comando a ejecutar"),
       "timeout": ("integer", "segundos", 30, 1),
       "cwd": ("string", "directorio de trabajo", "")}, kind="run")
def t_termux_exec(args):
    return t_shell(args)


@tool("termux_background", "Inicia un proceso en segundo plano en Termux y devuelve un job_id para job_out/job_kill.",
      {"cmd": ("string", "comando"), "name": ("string", "etiqueta opcional", "")}, kind="run")
def t_termux_background(args):
    return t_spawn(args)


@tool("job_list", "Lista los jobs lanzados con spawn y su estado (running/done/salió N).")
def t_job_list(_):
    rows = []
    for d in sorted(JOBS.iterdir()) if JOBS.exists() else []:
        if not d.is_dir():
            continue
        raw = (d / "rc.txt").read_text().strip() if (d / "rc.txt").exists() else ""
        rc = raw or None
        pid = ""
        st = (d / "cmd").read_text(errors="replace") if (d / "cmd").exists() else ""
        out, _ = sh(f"pgrep -f {shlex.quote(str(d))} | head -1", 10)
        pid = out.strip()
        rows.append({"id": d.name, "state": f"exit {rc}" if rc is not None else
                     ("running" if pid else "muerto sin rc"), "cmd": st[:90]})
    return text(json.dumps(rows, ensure_ascii=False, indent=1) if rows else "sin jobs")


@tool("job_out", "Devuelve la salida acumulada de un job (tail) y si ha terminado.",
      {"job_id": ("string", "id devuelto por spawn"), "tail": ("integer", "ultimas lineas", 200, 1)})
def t_job_out(args):
    d = JOBS / re.sub(r"[^A-Za-z0-9._-]", "", args["job_id"])
    if not d.is_dir():
        return text(f"job desconocido: {args['job_id']}", isError=True)
    out = (d / "out.txt").read_text(errors="replace") if (d / "out.txt").exists() else ""
    lines = out.splitlines()
    tail = int(args.get("tail") or 200)
    raw = (d / "rc.txt").read_text().strip() if (d / "rc.txt").exists() else ""
    rc = raw if raw else "en ejecucion"
    body = "\n".join(lines[-tail:])
    head = (f"job={d.name} estado=exit {rc} lineas={len(lines)}" if rc != "en ejecucion"
            else f"job={d.name} estado=en ejecucion lineas={len(lines)}")
    return text(cap(head + "\n" + (body or "(sin salida aun)"), "job")[0])


@tool("job_kill", "Mata un job (SIGTERM a todo su grupo de procesos).",
      {"job_id": ("string", "id del job")}, kind="write")
def t_job_kill(args):
    d = JOBS / re.sub(r"[^A-Za-z0-9._-]", "", args["job_id"])
    out, rc = sh(f"pkill -TERM -f {shlex.quote(str(d))}; echo $?", 15, root=True)
    return text(f"job_kill {d.name}: {out.strip()}")


# ---- filesystem -----------------------------------------------------------------
SAFE_READ = ["/sdcard", "/storage/emulated", "/data/data/com.termux", "/data/local/tmp",
             "/proc", "/sys", "/vendor", "/system", "/product", "/dev/null", "/tmp"]


def inside_ok(p, write=False):
    pp = Path(p)
    if write:
        return True
    return any(str(pp) == s or str(pp).startswith(s.rstrip("/") + "/") for s in SAFE_READ)


@tool("fs_read", "Lee un fichero de texto. Devuelve como maximo max_bytes desde offset.",
      {"path": ("string", "ruta absoluta"), "offset": ("integer", "bytes a saltar", 0, 0),
       "max_bytes": ("integer", "bytes a leer", 60000, 1)})
def t_fs_read(args):
    args = dict(args)
    if "path" in args and args["path"]:
        args["path"] = os.path.expanduser(str(args["path"]))
    p, off = args["path"], int(args.get("offset") or 0)
    mx = min(int(args.get("max_bytes") or 60000), CONFIG["max_out"])
    out, rc = sh(f"if [ -d {shlex.quote(p)} ]; then echo 'ES_UN_DIRECTORIO'; "
                 f"elif [ ! -e {shlex.quote(p)} ]; then echo 'NO_EXISTE'; "
                 f"else tail -c +{off + 1} {shlex.quote(p)} | head -c {mx}; fi",
                 25, root=True)
    if out.startswith(("ES_UN_DIRECTORIO", "NO_EXISTE")):
        return text(f"{out.strip()}: {p}", isError=True)
    size, _ = sh(f"stat -c %s {shlex.quote(p)} 2>/dev/null", 10, root=True)
    return text(f"# {p} offset={off} tam={size.strip()}\n{out}")


@tool("fs_write", "Escribe o anexa texto en una ruta. backup=true guarda .bak antes de pisar.",
      {"path": ("string", "ruta absoluta"), "content": ("string", "texto a escribir"),
       "append": ("boolean", "anexar en vez de reemplazar", False),
       "backup": ("boolean", "hacer copia .bak si existe", True)}, kind="write")
def t_fs_write(args):
    p = args["path"]
    tmp = f"{T()}/mcp_write_{uuid.uuid4().hex[:8]}.txt"
    b64 = base64.b64encode((args.get("content") or "").encode()).decode()
    op = "cat >> " if truthy(args.get("append")) else "cat > "
    guard = (f"if [ -e {shlex.quote(p)} ]; then cp -a {shlex.quote(p)} {shlex.quote(p)}.bak; fi; "
             if truthy(args.get("backup")) else "")
    out, rc = sh(f"set -e; printf %s {shlex.quote(b64)} | base64 -d > {tmp}; {guard}"
                 f"mkdir -p \"$(dirname {shlex.quote(p)})\" 2>/dev/null || true; "
                 f"{op}{shlex.quote(p)} < {tmp}; rm -f {tmp}; echo ok", 40, root=True)
    return text(f"escrito en {p}: {out.strip()}" if rc == 0 else f"fallo rc={rc}: {out}",
                isError=rc != 0)


@tool("fs_list", "Lista un directorio con tamano y mtime (ordenado por modificacion).",
      {"path": ("string", "ruta"), "limit": ("integer", "maximo de entradas", 300, 1),
       "sort": ("string", "time|name|size", "time")})
def t_fs_list(args):
    sflag = {"time": "-lt", "name": "-l", "size": "-lS"}.get(args.get("sort") or "time", "-lt")
    out, _ = sh(f"ls {sflag} {shlex.quote(args['path'])} 2>&1 | head -{int(args.get('limit') or 300) + 1}",
                25, root=True)
    return text(cap(out, "ls")[0])


@tool("fs_stat", "Metadatos de una ruta: tamano, permisos, propietario, mtime, tipo.",
      {"path": ("string", "ruta")})
def t_fs_stat(args):
    out, _ = sh(f"stat {shlex.quote(args['path'])} 2>&1", 15, root=True)
    return text(out)


@tool("fs_find", "Busca ficheros por patron de nombre y/o por contenido que contenga un texto.",
      {"path": ("string", "donde buscar"), "name": ("string", "glob p.ej. *.log", ""),
       "contains": ("string", "texto que debe aparecer dentro", ""),
       "max": ("integer", "maximos resultados", 200, 1),
       "timeout": ("integer", "segundos", 25, 5)})
def t_fs_find(args):
    name = f"-name {shlex.quote(args['name'])}" if args.get("name") else ""
    data = f"-exec grep -l -F -- {shlex.quote(args['contains'])} {{}} +" if args.get("contains") else ""
    out, rc = sh(f"find {shlex.quote(args['path'])} {name} {data} -type f 2>/dev/null "
                 f"| head -{int(args.get('max') or 200)}", args.get("timeout") or 25, root=True)
    return text(cap(out or "(nada)", "find")[0])


@tool("fs_grep", "Busca un patron dentro de un fichero o arbol (grep -rn).",
      {"path": ("string", "fichero o directorio"), "pattern": ("string", "a buscar"),
       "regex": ("boolean", "usar regex en vez de texto fijo", False),
       "ignore_case": ("boolean", "ignorar mayusculas", False), "max": ("integer", "lineas", 200, 1)})
def t_fs_grep(args):
    f = "E" if truthy(args.get("regex")) else "F"      # sin guion: se pega a -rn
    i = "i" if truthy(args.get("ignore_case")) else ""
    out, _ = sh(f"grep -rn{f}{i} -- {shlex.quote(args['pattern'])} {shlex.quote(args['path'])} 2>/dev/null "
                f"| head -{int(args.get('max') or 200)}", 30, root=True)
    return text(cap(out or "(sin coincidencias)", "grep")[0])


@tool("fs_delete", "Borra un fichero o directorio (rm -rf). Requiere aprobacion fisica en el telefono.",
      {"path": ("string", "ruta")},
      kind="danger", destructive=True)
def t_fs_delete(args):
    out, rc = sh(f"rm -rf -- {shlex.quote(args['path'])} && echo borrado", 30, root=True)
    return text(f"{args['path']}: {out.strip()} (rc={rc})")


@tool("fs_move", "Mueve o renombra. Requiere aprobacion fisica en el telefono.",
      {"src": ("string", "origen"), "dst": ("string", "destino")}, kind="write")
def t_fs_move(args):
    out, rc = sh(f"mv {shlex.quote(args['src'])} {shlex.quote(args['dst'])} && echo movido", 25, root=True)
    return text(f"{out.strip()} rc={rc}")


@tool("fs_pull", "Descarga un fichero en base64 (para copias de seguridad o transferirlo). "
      "Limite por defecto 4 MB.",
      {"path": ("string", "ruta"), "max_kb": ("integer", "limite", 4096, 1)})
def t_fs_pull(args):
    p = args["path"]
    size, _ = sh(f"stat -c %s {shlex.quote(p)} 2>/dev/null", 10, root=True)
    limit = int(args.get("max_kb") or 4096) * 1024
    try:
        if int(size.strip() or 0) > limit:
            return text(f"fichero de {size} bytes supera el limite de {limit} "
                        f"(sube max_kb o usa fs_read)", isError=True)
    except ValueError:
        return text(f"no existe o no es legible: {p}", isError=True)
    out, rc = sh(f"base64 -w0 {shlex.quote(p)}", 45, root=True)
    if rc != 0:
        return text(f"fallo base64: {out}", isError=True)
    return text(json.dumps({"path": p, "bytes": int(size.strip() or 0), "b64": out.strip()}))


@tool("fs_push", "Sube contenido base64 a una ruta del movil.",
      {"path": ("string", "destino"), "b64": ("string", "datos base64"),
       "mode": ("string", "permisos octal", "0644")}, kind="write")
def t_fs_push(args):
    args = dict(args)
    if "path" in args and args["path"]:
        args["path"] = os.path.expanduser(str(args["path"]))
    tmp = f"{T()}/mcp_push_{uuid.uuid4().hex[:8]}.bin"
    out, rc = sh(f"printf %s {shlex.quote(args['b64'])} | base64 -d > {tmp} && "
                 f"mkdir -p \"$(dirname {shlex.quote(args['path'])})\" 2>/dev/null; "
                 f"mv {tmp} {shlex.quote(args['path'])} && chmod {args.get('mode') or '0644'} "
                 f"{shlex.quote(args['path'])} && stat -c '%n %s bytes %a' {shlex.quote(args['path'])}",
                 45, root=True)
    return text(f"{out.strip()} rc={rc}")


# ---- pantalla e interfaz --------------------------------------------------------
UI_CACHE = STATE / "ui.json"


@tool("screenshot", "Captura la pantalla y la devuelve como imagen PNG (el agente la ve). "
      "Con la pantalla apagada despierta el equipo primero (wake=false para no tocarlo). "
      "save_path la guarda ademas en disco.",
      {"save_path": ("string", "ruta opcional donde dejar el PNG", ""),
       "wake": ("boolean", "despertar la pantalla si esta apagada", True),
       "max_kb": ("integer", "no inlinear si el base64 pasa de esto", 700, 40),
       "scale": ("number", "factor de reescalado cuando se comprime", 0.5),
       "quality": ("integer", "calidad JPEG 1-100", 70, 5)})
def t_screenshot(args):
    woke = ensure_awake() if truthy(args.get("wake", True)) else False
    remote = f"{T()}/mcp_shot.png"
    shot, rc = adb_run(["exec-out", "screencap", "-p"], timeout=30, binary=True)
    if rc != 0 or not shot:
        return text(f"ADB screencap fallo rc={rc}: {shot!r}", isError=True)
    Path(remote).write_bytes(shot)
    size = str(len(shot))
    if args.get("save_path"):
        sh(f"cp {remote} {shlex.quote(args['save_path'])}", 20, root=True)
    data, brc = sh(f"base64 -w0 {remote}", 40, root=True, binary=False)
    if brc != 0:
        return text(f"no pude leer la captura: {data}", isError=True)
    try:
        png_bytes = int((size or "0").strip().splitlines()[-1])
    except ValueError:
        png_bytes = 0
    max_b = int(args.get("max_kb") or 700) * 1024
    opt = None
    if png_bytes * 4 // 3 > max_b or float(args.get("scale") or 1.0) < 1.0:
        opt = optimize_shot(args.get("scale") or 0.5, args.get("quality") or 70)
    if opt:
        path, mime, how, nbytes = opt
        data, drc = sh(f"base64 -w0 {shlex.quote(path)}", 40, root=True)
        size_note = f"{mime.split('/')[1].upper()} {nbytes} bytes ({how}) en {path}"
    else:
        data, drc = sh(f"base64 -w0 {remote}", 40, root=True)
        size_note = f"PNG {png_bytes} bytes en {remote}"
    if drc != 0:
        return text(f"no pude leer la captura: {data}", isError=True)
    b64 = data.strip().replace("\n", "")
    if len(b64) > max_b:
        return text(f"la captura inline ocuparia {len(b64)} bytes (limite max_kb={max_b}) y no hay "
                    f"reescalador disponible. Guardada en {remote}; instalate netpbm o ffmpeg para "
                    f"comprimirla, o llévate el fichero: "
                    + (f"copia en {args['save_path']}" if args.get("save_path") else "fs_pull(path=...)"),
                    isError=True)
    note = size_note + (f", copia en {args['save_path']}" if args.get("save_path") else "")
    if woke:
        note += " (tenia la pantalla apagada: la desperte con KEYCODE_WAKEUP)"
    if png_bytes and png_bytes < 40000:
        note += " — OJO: PNG muy pequeno, suele significar pantalla en negro/bloqueada"
    out_mime = opt[1] if opt else "image/png"
    return {"content": [{"type": "image", "data": b64, "mimeType": out_mime},
                        {"type": "text", "text": note}]}


def has(prog: str, root: bool = False) -> bool:
    """Existe en el PATH que se va a usar: si el comando ira por su -c, comprobarlo ahi."""
    out, rc = sh(f"command -v {shlex.quote(prog)}", 8, root=root)
    return rc == 0 and bool(out.strip())



def screen_dims():
    out, rc = adb_run(["shell", "wm", "size"], timeout=12)
    m = re.search(r"(\d+)x(\d+)", out or "")
    return (int(m.group(1)), int(m.group(2))) if rc == 0 and m else (0, 0)

def optimize_shot(scale=1.0, quality=70):
    """Reescala/comprime la captura con lo que haya (ffmpeg o netpbm). None si nada."""
    src = f"{T()}/mcp_shot.png"
    scale = max(0.1, min(1.0, float(scale)))
    w, h = screen_dims()
    if has("ffmpeg", root=True):
        dst = f"{T()}/mcp_shot.jpg"
        qv = max(2, 32 - int(quality * 30 / 100))
        vf = f"scale='iw*{scale}':-2" if scale < 1.0 else "null"
        out, rc = sh(f"ffmpeg -y -v error -i {src} -vf {shlex.quote(vf)} -q:v {qv} {dst} "
                     f"2>&1; stat -c %s {dst} 2>/dev/null", 45, root=True)
        digits = re.findall(r"\b(\d+)\b", out or "")
        if rc == 0 and digits:
            return dst, "image/jpeg", f"ffmpeg(scale={scale},q:v={qv})", int(digits[-1])
    if scale < 1.0 and w and has("pngtopnm", True) and has("pnmscale", True):
        dst = f"{T()}/mcp_shot.jpg"
        pipe = (f"pngtopnm {src} | pnmscale -xsize {int(w*scale)} -ysize {int(h*scale)}")
        canjpeg = has("pnmtojpeg", True)
        j = f" | pnmtojpeg -quality {int(quality)}" if canjpeg else " | pnmtopng"
        mime = "image/jpeg" if canjpeg else "image/png"
        dst = dst if mime == "image/jpeg" else f"{T()}/mcp_shot_s.png"
        out, rc = sh(f"{pipe}{j} > {dst} 2>/dev/null; stat -c %s {dst} 2>/dev/null", 60, root=True)
        digits = re.findall(r"\b(\d+)\b", out or "")
        if rc == 0 and digits and int(digits[-1]) > 1000:
            return dst, mime, f"netpbm(scale={scale})", int(digits[-1])
    return None



def screen_state() -> str:
    out, rc = adb_run(["shell", "dumpsys", "display"], timeout=12)
    m = re.search(r"mState=(\w+)", out or "")
    return m.group(1) if rc == 0 and m else "desconocido"


def ensure_awake() -> bool:
    """Despierta la pantalla mediante ADB si esta apagada."""
    if screen_state().upper() == "ON":
        return False
    _, rc = adb_run(["shell", "input", "keyevent", "224"], timeout=12)
    if rc == 0:
        time.sleep(0.9)
        return True
    return False


def ui_dump_raw():
    remote = f"{T()}/mcp_ui.xml"
    out, rc = adb_run(
        ["shell", "uiautomator", "dump", "/sdcard/mcp_ui.xml"],
        timeout=40
    )
    if rc != 0:
        return None, out
    xml, crc = adb_run(
        ["exec-out", "cat", "/sdcard/mcp_ui.xml"],
        timeout=20
    )
    if crc != 0 or not xml.strip():
        return None, xml or "No se pudo leer el XML de ADB"
    Path(remote).write_text(xml)
    return xml.strip(), out.strip()

@tool("ui_tree", "Arbol de accesibilidad de la pantalla actual, podado a nodos utiles "
      "(con texto, clicables, scrollables). Guarda indices para ui_tap_index. "
      "El XML crudo puede pesar MB: esto devuelve solo lo relevante.",
      {"max_nodes": ("integer", "capar resultado", 160, 10),
       "interactive_only": ("boolean", "solo lo accionable", False),
       "pkg": ("string", "filtrar por paquete", ""),
       "wake": ("boolean", "despertar la pantalla si hace falta", True)})
def t_ui_tree(args):
    woke = False
    if truthy(args.get("wake", True)):
        woke = ensure_awake()
    xml, head = ui_dump_raw()
    if not xml:
        # Al despertar la UI aun esta animando y uiautomator contesta "could not get
        # idle state": reintentar con calma es lo que lo arregla (comprobado en el MTK).
        for attempt in range(3):
            if not woke:
                woke = ensure_awake()
            time.sleep(1.5 + attempt)
            xml, head = ui_dump_raw()
            if xml:
                break
    if not xml:
        return text(f"uiautomator no devolvio nada tras 3 intentos (causas tipicas: pantalla "
                    f"apagada, lockscreen con PIN, o capa segura - apps bancarias y DRM no se "
                    f"vuelcan). Detalle: {head}", isError=True)
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as e:
        return text(f"XML invalido: {e}", isError=True)
    keep, total = [], 0
    for el in root.iter():
        a = el.attrib
        total += 1
        rect = re.match(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]", a.get("bounds", ""))
        x1, y1, x2, y2 = (map(int, rect.groups())) if rect else (0, 0, 0, 0)
        inter = any(a.get(k) == "true" for k in
                    ("clickable", "long-clickable", "scrollable", "checkable", "focusable"))
        label = (a.get("text", "") or "").strip()
        desc = (a.get("content-desc", "") or "").strip()
        rid = (a.get("resource-id", "") or "").split("/")[-1]
        pkg = a.get("package", "")
        if args.get("pkg") and pkg != args["pkg"]:
            continue
        if not (label or desc or rid or inter):
            continue
        if truthy(args.get("interactive_only")) and not inter:
            continue
        keep.append({"i": len(keep), "cls": a.get("class", "").split(".")[-1], "id": rid,
                     "text": label[:80], "desc": desc[:60], "pkg": pkg,
                     "bounds": [x1, y1, x2, y2], "tap": [(x1 + x2) // 2, (y1 + y2) // 2],
                     "act": "".join(k[0] for k in ("clickable", "long-clickable", "scrollable",
                                                    "checkable") if a.get(k) == "true") or "-",
                     "on": a.get("checked") == "true"})
    maxn = int(args.get("max_nodes") or 160)
    UI_CACHE.write_text(json.dumps(keep, ensure_ascii=False), errors="replace")
    shown = keep[:maxn]
    body = json.dumps(shown, ensure_ascii=False, indent=0)
    note = (f"# nodos totales={total} utiles={len(keep)} mostrados={len(shown)}"
            f" (cache en {UI_CACHE}; usa ui_tap con index=N)\n")
    return text(cap(note + body, "ui")[0])


def _cached_node(i):
    if not UI_CACHE.exists():
        return None
    try:
        nodes = json.loads(UI_CACHE.read_text(errors="replace"))
    except json.JSONDecodeError:
        return None
    for n in nodes:
        if n.get("i") == int(i):
            return n
    return None


@tool("ui_tap", "Toca unas coordenadas. Acepta x,y o el indice i de un ui_tree previo.",
      {"x": ("integer", "coordenada x (o -1 si usas index)", -1),
       "y": ("integer", "coordenada y", -1), "index": ("integer", "indice del ui_tree", -1)},
      kind="write")

def t_ui_tap(args):
    x, y, idx = int(args.get("x", -1)), int(args.get("y", -1)), int(args.get("index", -1))
    if idx >= 0:
        n = _cached_node(idx)
        if not n:
            return text(f"indice {idx} no esta cacheado; ejecuta ui_tree primero", isError=True)
        x, y = n["tap"]
    if x < 0 or y < 0:
        return text("falta x,y o index", isError=True)
    out, rc = adb_run(["shell", "input", "tap", x, y], timeout=15)
    return text(f"tap ({x},{y}) rc={rc} {out.strip()}")


@tool("ui_tap_text", "Busca un texto/boton en la UI y lo toca. Si hay varios, toca el primero "
      "o lista las opciones cuando dry_run=true.",
      {"text": ("string", "texto o content-desc a buscar"),
       "exact": ("boolean", "coincidencia exacta", False),
       "dry_run": ("boolean", "solo buscar, no tocar", False)}, kind="write")

def t_ui_tap_text(args):
    xml, head = ui_dump_raw()
    if not xml:
        return text(f"no lei la UI: {head}", isError=True)
    hits = []
    want = args["text"]
    for el in ET.fromstring(xml).iter():
        a = el.attrib
        label = (a.get("text", "") or "").strip()
        desc = (a.get("content-desc", "") or "").strip()
        ok = (label == want or desc == want) if truthy(args.get("exact")) else (want.lower() in (label + " " + desc).lower())
        if ok:
            m = re.match(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]", a.get("bounds", ""))
            if not m:
                continue
            x1, y1, x2, y2 = map(int, m.groups())
            hits.append({"text": label or desc, "cls": a.get("class", ""),
                         "tap": [(x1 + x2) // 2, (y1 + y2) // 2], "enabled": a.get("enabled")})
    if not hits:
        return text(f"no encontre '{want}' en la pantalla actual", isError=True)
    if truthy(args.get("dry_run")) or len(hits) > 1:
        return text(json.dumps({"coincidencias": len(hits), "hits": hits}, ensure_ascii=False))
    x, y = hits[0]["tap"]
    out, rc = adb_run(["shell", "input", "tap", x, y], timeout=15)
    return text(f"toque '{hits[0]['text']}' en ({x},{y}) rc={rc}")


@tool("ui_swipe", "Desliza de (x1,y1) a (x2,y2). tile_swipe=true hace un gesto de 3 dedos "
      "para bajar el panel de notificaciones.",
      {"x1": ("integer", "x inicial"), "y1": ("integer", "y inicial"),
       "x2": ("integer", "x final"), "y2": ("integer", "y final"),
       "duration": ("integer", "ms", 300, 50)}, kind="write")

def t_ui_swipe(args):
    vals = [int(args[k]) for k in ("x1", "y1", "x2", "y2")]
    duration = int(args.get("duration") or 300)
    out, rc = adb_run(["shell", "input", "swipe", *vals, duration], timeout=20)
    return text(f"swipe rc={rc} {out.strip()}")


@tool("ui_scroll", "Rueda por la pantalla: up (hacia arriba), down, left, right. Usa el centro "
      "actual y una distancia proporcional, mas fiable que calcular coords.",
      {"direction": ("string", "up|down|left|right", "down"),
       "amount": ("integer", "porcentaje del lado a recorrer", 45, 10),
       "repeat": ("integer", "veces a repetir", 1, 1)}, kind="write")

def t_ui_scroll(args):
    w, h = screen_dims()
    if not w or not h:
        return text("no pude leer la resolucion mediante ADB", isError=True)
    d = args.get("direction") or "down"
    pct = int(args.get("amount") or 45) / 100.0
    cx, cy = w // 2, int(h * 0.55)
    dx, dy = int(w * pct), int(h * pct)
    vec = {"up": (cx, cy - dy // 2, cx, cy + dy // 2),
           "down": (cx, cy + dy // 2, cx, cy - dy // 2),
           "left": (cx - dx // 2, cy, cx + dx // 2, cy),
           "right": (cx + dx // 2, cy, cx - dx // 2, cy)}
    if d not in vec:
        return text("direction debe ser up|down|left|right", isError=True)
    x1, y1, x2, y2 = vec[d]
    results = []
    for _ in range(max(1, min(int(args.get("repeat") or 1), 10))):
        out, rc = adb_run(["shell", "input", "swipe", x1, y1, x2, y2, 260], timeout=20)
        results.append(rc)
        if rc:
            break
    return text(f"scroll {d} ({x1},{y1})->({x2},{y2}) rc={results} sobre {w}x{h}")


@tool("ui_type", "Escribe texto en el campo enfocado (input text). ASCII fiable; para "
      "simbologia rara usa el portapapeles + pegar.",
      {"text": ("string", "a escribir"), "clear_first": ("boolean", "borrar el campo antes", False)},
      kind="write")

def t_ui_type(args):
    safe = str(args["text"]).replace("\\", "\\\\").replace('"', '\\"').replace(" ", "%s")
    if truthy(args.get("clear_first")):
        out, rc = adb_run(["shell", "sh", "-c",
                           "for i in $(seq 1 40); do input keyevent 67; done"], timeout=20)
        if rc:
            return text(f"clear rc={rc} {out}", isError=True)
    out, rc = adb_run(["shell", f"input text {shlex.quote(safe)}"], timeout=30)
    return text(f"type rc={rc} {str(out).strip()[:200]}")


KEYCODES = {"back": 4, "home": 3, "enter": 66, "menu": 82, "power": 26, "volup": 24,
            "voldown": 25, "mute": 164, "tab": 61, "del": 67, "search": 84, "recent": 187,
            "wake": 224, "sleep": 223, "camera": 27, "dpad_up": 19, "dpad_down": 20,
            "dpad_left": 21, "dpad_right": 22, "dpad_center": 23}


@tool("ui_key", "Envia una tecla de sistema. Acepta nombres cortos (back, home, enter, wake, "
      "sleep, recent, volup...) o un KEYCODE_* numerico.",
      {"key": ("string", "nombre o codigo", "back"), "times": ("integer", "repeticiones", 1, 1)},
      kind="write")

def t_ui_key(args):
    k = str(args.get("key") or "back").lower()
    code = KEYCODES.get(k, k if re.fullmatch(r"\d+|KEYCODE_\w+", str(args.get("key"))) else "")
    if not code:
        return text(f"tecla desconocida '{k}'. Validas: {', '.join(KEYCODES)} o KEYCODE_*", isError=True)
    n = max(1, min(int(args.get("times") or 1), 30))
    out, rc = adb_run(["shell", "input", "keyevent", *([code] * n)], timeout=30)
    return text(f"key {code} x{n} rc={rc} {str(out).strip()[:120]}")


@tool("clipboard", "Lee o escribe el portapapeles del sistema (Termux:API).",
      {"text": ("string", "si viene, escribe; si no, lee", "")}, kind="write")
def t_clipboard(args):
    if args.get("text"):
        out, rc = sh(f"printf %s {shlex.quote(args['text'])} | termux-clipboard-set", 20)
        return text(f"clipboard escrito rc={rc}")
    out, rc = sh("termux-clipboard-get", 15)
    return text(cap(f"clipboard (rc={rc}):\n{out}", "clip")[0])


# ---- apps -----------------------------------------------------------------------
@tool("app_launch", "Abre una app por su paquete. Resuelve la actividad de inicio si no la das.",
      {"pkg": ("string", "p.ej. com.android.settings"),
       "activity": ("string", "opcional, ComponentName completo", "")}, kind="write")

def t_app_launch(args):
    pkg = re.sub(r"[^A-Za-z0-9._]", "", args["pkg"])
    act = args.get("activity") or ""
    if not act:
        out, rc = adb_run(["shell", "cmd", "package", "resolve-activity",
                           "--brief", "-c", "android.intent.category.LAUNCHER", pkg], timeout=20)
        cand = [line.strip() for line in out.splitlines() if "/" in line.strip()]
        if not cand:
            return text(f"no halle launcher para {pkg}: {out}", isError=True)
        act = cand[-1]
    out, rc = adb_run(["shell", "am", "start", "-n", act], timeout=25)
    return text(f"launch {act} rc={rc}: {str(out).strip()[:300]}")


@tool("app_current", "Que app y actividad estan en primer plano ahora mismo.")

def t_app_current(_):
    out, rc = adb_run(["shell", "dumpsys", "activity", "activities"], timeout=25)
    if rc:
        return text(f"ADB rc={rc}: {out}", isError=True)
    lines = [line for line in out.splitlines()
             if any(key in line for key in ("mResumedActivity", "topResumedActivity", "mFocused"))]
    return text("\\n".join(lines[:6]) or "No se encontro actividad en primer plano.")


@tool("app_installed", "Lista paquetes instalados.",
      {"filter": ("string", "subcadena a filtrar", ""),
       "third_party": ("boolean", "solo las de usuario", False), "limit": ("integer", "max", 400, 1)})

def t_app_installed(args):
    cmd = ["shell", "pm", "list", "packages"]
    if truthy(args.get("third_party")):
        cmd.append("-3")
    out, rc = adb_run(cmd, timeout=25)
    if rc:
        return text(f"ADB rc={rc}: {out}", isError=True)
    pkgs = [line.removeprefix("package:").strip() for line in out.splitlines()
            if line.startswith("package:")]
    if args.get("filter"):
        pkgs = [pkg for pkg in pkgs if args["filter"].lower() in pkg.lower()]
    pkgs = pkgs[:max(1, min(int(args.get("limit") or 400), 1000))]
    return text(cap(f"{len(pkgs)} paquetes:\\n" + "\\n".join(pkgs), "pkgs")[0])


@tool("app_info", "Version, permisos, actividad principal y uso de espacio de un paquete.",
      {"pkg": ("string", "paquete")})

def t_app_info(args):
    pkg = re.sub(r"[^A-Za-z0-9._]", "", args["pkg"])
    out, rc = adb_run(["shell", "dumpsys", "package", pkg], timeout=30)
    if rc:
        return text(f"ADB rc={rc}: {out}", isError=True)
    lines = [line for line in out.splitlines()
             if any(key in line for key in ("versionName", "versionCode", "firstInstallTime",
                                             "lastUpdateTime", "requested permissions",
                                             "granted=true", "codePath"))]
    return text(cap("\\n".join(lines[:40]) or "Sin datos.", "appinfo")[0])


@tool("app_kill", "Cierra una app (am force-stop).", {"pkg": ("string", "paquete")}, kind="write")
def t_app_kill(args):
    out, rc = sh(f"am force-stop {shlex.quote(re.sub(r'[^A-Za-z0-9._]', '', args['pkg']))}", 20, root=True)
    return text(f"force-stop rc={rc} {out.strip()}")


@tool("app_clear_data", "Borra los datos de una app (pm clear). IRREVERSIBLE: requiere aprobacion fisica en el telefono.",
      {"pkg": ("string", "paquete")},
      kind="danger", destructive=True)
def t_app_clear(args):
    out, rc = sh(f"pm clear {shlex.quote(args['pkg'])}", 30, root=True)
    return text(f"{out.strip()} rc={rc}")


@tool("app_permission", "Concede o revoca un permiso (pm grant/revoke).",
      {"pkg": ("string", "paquete"), "perm": ("string", "p.ej. android.permission.CAMERA"),
       "revoke": ("boolean", "revocar en vez de conceder", False)}, kind="write")
def t_app_permission(args):
    verb = "revoke" if truthy(args.get("revoke")) else "grant"
    out, rc = sh(f"pm {verb} {shlex.quote(args['pkg'])} {shlex.quote(args['perm'])}", 25, root=True)
    return text(f"pm {verb} rc={rc}: {out.strip()[:250]}")


# ---- dispositivo -----------------------------------------------------------------
@tool("device_info", "Resumen del aparato: modelo, Android, kernel, bateria, almacenamiento, "
      "uptime, red, bateria de sesion.")

def t_device_info(_):
    commands = [
        ("modelo", ["shell", "getprop", "ro.product.model"]),
        ("marca", ["shell", "getprop", "ro.product.brand"]),
        ("android", ["shell", "getprop", "ro.build.version.release"]),
        ("parche", ["shell", "getprop", "ro.build.version.security_patch"]),
        ("kernel", ["shell", "uname", "-r"]),
        ("bateria", ["shell", "dumpsys", "battery"]),
        ("uptime", ["shell", "uptime"]),
        ("almacenamiento", ["shell", "df", "-h", "/data"]),
        ("wifi", ["shell", "settings", "get", "global", "wifi_on"]),
    ]
    results = []
    for label, command in commands:
        out, rc = adb_run(command, timeout=15)
        results.append(f"{label}: {str(out).strip()[:700] if rc == 0 else 'ADB rc=' + str(rc)}")
    return text("\\n".join(results))


@tool("battery", "Estado de bateria via ADB dumpsys (sin depender de Termux:API).")
def t_battery(_):
    out, rc = adb_run(["shell", "dumpsys", "battery"], timeout=12)
    if rc != 0 or not out.strip():
        api, api_rc = sh("timeout 12 termux-battery-status 2>&1", 15)
        if api_rc == 0 and api.strip():
            return text(api)
        return text(f"No se pudo leer la bateria: ADB rc={rc}: {out}; Termux:API rc={api_rc}: {api}")

    values = {}
    for line in out.splitlines():
        m = re.match(r"\s*([A-Za-z][A-Za-z ]*):\s*(.*?)\s*$", line)
        if m:
            values[m.group(1).strip().lower()] = m.group(2).strip()

    def number(key):
        try:
            return int(values[key])
        except (KeyError, ValueError):
            return None

    status, health = number("status"), number("health")
    status_map = {1: "unknown", 2: "charging", 3: "discharging", 4: "not_charging", 5: "full"}
    health_map = {1: "unknown", 2: "good", 3: "overheat", 4: "dead", 5: "over_voltage", 6: "failure", 7: "cold"}
    temp = number("temperature")
    result = {
        "source": "android_dumpsys_battery",
        "present": values.get("present", "").lower() == "true",
        "level": number("level"),
        "scale": number("scale"),
        "status": status_map.get(status, f"unknown({status})"),
        "health": health_map.get(health, f"unknown({health})"),
        "plugged": any(values.get(k, "").lower() == "true" for k in ("ac powered", "usb powered", "wireless powered")),
        "ac_powered": values.get("ac powered", "").lower() == "true",
        "usb_powered": values.get("usb powered", "").lower() == "true",
        "wireless_powered": values.get("wireless powered", "").lower() == "true",
        "voltage_mv": number("voltage"),
        "temperature_c": temp / 10 if temp is not None else None,
        "technology": values.get("technology"),
        "charge_counter_uah": number("charge counter"),
        "max_charging_current_ua": number("max charging current"),
        "max_charging_voltage_uv": number("max charging voltage"),
    }
    return text(json.dumps(result, ensure_ascii=False, indent=2))


@tool("sensors", "Lista sensores o lee uno durante unos segundos (Termux:API).",
      {"sensor": ("string", "p.ej. LIGHT, ACCELEROMETER, GYROSCOPE", ""),
       "listen": ("string", "nombre exacto para leer en vivo", ""),
       "seconds": ("integer", "duracion de la lectura", 3, 1)})
def t_sensors(args):
    if args.get("listen"):
        n = re.sub(r"[^A-Za-z0-9 _-]", "", args["listen"])
        out, _ = sh(f"timeout {int(args.get('seconds') or 3) + 2} termux-sensor -s {shlex.quote(n)} "
                    f"-d 1000 2>&1 | head -40", 20)
    else:
        out, _ = sh("timeout 12 termux-sensor -l 2>&1 | head -80", 20)
    return text(cap(out, "sensors")[0])


@tool("location", "Posicion actual via Termux:API (puede tardar).",
      {"mode": ("string", "high_power|balanced_power_low_accuracy|sensor_only|network", "balanced"),
       "timeout": ("integer", "segundos", 20, 3)})
def t_location(args):
    out, rc = sh(f"timeout {int(args.get('timeout') or 20) + 3} termux-location "
                 f"-p {shlex.quote(str(args.get('mode') or 'balanced'))} 2>&1", 40)
    return text(out if out.strip() else f"sin datos rc={rc}")


@tool("network", "WiFi, datos moviles y conectividad.")
def t_network(_):
    q = ("echo '--- wifi ---'; timeout 10 termux-wifi-connectioninfo 2>&1 | head -20;"
         "echo '--- props ---'; getprop | grep -E 'dhcp|gateway|dns' | head -6;"
         "echo '--- rutas ---'; ip route 2>/dev/null | head -4;"
         "echo '--- datos ---'; svc data 2>&1 | head -1; settings get global mobile_data;"
         "echo '--- avion ---'; settings get global airplane_mode_on;"
         "echo '--- cell ---'; timeout 10 termux-telephony-cellinfo 2>&1 | head -14")
    out, _ = sh(q, 30, root=True)
    return text(cap(out, "net")[0])


@tool("storage", "Puntos de montaje y espacio, incluido /sdcard.")
def t_storage(_):
    out, _ = sh("df -h 2>/dev/null | grep -E 'Filesystem|/data|/sdcard|/storage|/system' | head -12;"
                "echo '--- mas grandes en /sdcard ---'; du -sh /sdcard/* 2>/dev/null | sort -h | tail -8",
                40, root=True)
    return text(out)


@tool("thermal", "Temperaturas y CPU del MTK. Usa dumpsys thermalservice porque los ficheros "
      "/sys/class/thermal/*/temp de este modelo estan en 000 y hasta root los lee denegados "
      "(lo mismo que hace tu monitor4.sh).",
      {"zones": ("boolean", "intentar tambien thermal_zones", False), "cpu": ("boolean", "leer cpufreq", True)})
def t_thermal(args):
    parts = ["""
echo '--- thermalservice ---'
dumpsys thermalservice 2>/dev/null | sed -n '/Thermal Status/,/mStatus=[0-9]*/p' | head -14"""]
    if truthy(args.get("cpu", True)):
        parts.append("""
echo '--- cpufreq ---'
for c in /sys/devices/system/cpu/cpufreq/policy*; do
  [ -d "$c" ] || continue
  echo "$(basename $c) cur=$(cat $c/scaling_cur_freq 2>/dev/null || echo X) "
       "min=$(cat $c/scaling_min_freq 2>/dev/null || echo X) "
       "max=$(cat $c/scaling_max_freq 2>/dev/null || echo X) "
       "gov=$(cat $c/scaling_governor 2>/dev/null || echo X) maxp=$(cat $c/cpuinfo_max_freq 2>/dev/null || echo X)"
done""")
    if truthy(args.get("zones")):
        parts.append("""
echo '--- thermal_zones (suele fallar por SELinux) ---'
for z in /sys/class/thermal/thermal_zone*/temp; do
  v=$(cat "$z" 2>/dev/null) || continue
  [ -n "$v" ] && echo "$(cat $(dirname $z)/type 2>/dev/null)=$v"
done | head -20""")
    parts.append("echo '--- carga/fpsgo ---'; cat /proc/loadavg 2>/dev/null; "
                 "cat /sys/kernel/fpsgo/fbt/fpsgo_status 2>/dev/null | head -3")
    out, _ = sh(" ; ".join(parts), 30, root=True)
    return text(cap(out or "sin datos", "thermal")[0])


@tool("processes", "Procesos que mas comen CPU o memoria.",
      {"sort": ("string", "cpu|mem", "cpu"), "n": ("integer", "cuantos", 15, 3)})
def t_processes(args):
    n = int(args.get("n") or 15)
    cmd = (f"top -bn1 2>/dev/null | head -{n + 4}" if (args.get("sort") or "cpu") == "cpu"
           else f"top -bn1 -o %MEM 2>/dev/null | head -{n + 4}")
    out, _ = sh(cmd, 25, root=True)
    if not out.strip():
        out, _ = sh(f"ps -A -o PID,RSS,CMD 2>/dev/null | sort -k2 -rn | head -{n}", 25, root=True)
    return text(cap(out, "top")[0])


# ---- medios, avisos, sensores de accion -----------------------------------------
@tool("notify", "Muestra una notificacion en el movil (Termux:API).",
      {"title": ("string", "titulo", "Zmux"), "content": ("string", "texto"),
       "id": ("string", "identificador", "")}, kind="write")
def t_notify(args):
    extra = f"-i {shlex.quote(args['id'])} " if args.get("id") else ""
    out, rc = sh(f"termux-notification {extra}-t {shlex.quote(args.get('title') or 'Zmux')} "
                 f"-c {shlex.quote(args['content'])} 2>&1", 20)
    return text(f"notificacion rc={rc} {out.strip()[:150]}")


@tool("tts", "Habla por los altavoces del movil (Termux:API text-to-speech).",
      {"text": ("string", "frase"), "lang": ("string", "p.ej. es-ES", "")}, kind="write")
def t_tts(args):
    lang = f"-l {shlex.quote(args['lang'])} " if args.get("lang") else ""
    out, rc = sh(f"timeout 40 termux-tts-speak {lang}{shlex.quote(args['text'])} 2>&1", 45)
    return text(f"tts rc={rc} {out.strip()[:150]}")


@tool("vibrate", "Hace vibrar el movil.", {"ms": ("integer", "milenegundos", 200, 10)}, kind="write")
def t_vibrate(args):
    out, rc = sh(f"termux-vibrate -d {int(args.get('ms') or 200)} 2>&1", 20)
    return text(f"vibrate rc={rc} {out.strip()[:120]}")


@tool("camera_shot", "Dispara la camara y guarda la foto; con return_base64 la devuelve.",
      {"path": ("string", "donde guardar", "/sdcard/DCIM/mcp_photo.jpg"),
       "front": ("boolean", "camara frontal", False), "return_base64": ("boolean", "", False)},
      kind="write")
def t_camera(args):
    p = args.get("path") or "/sdcard/DCIM/mcp_photo.jpg"
    f = "-f " if truthy(args.get("front")) else ""
    out, rc = sh(f"termux-camera-photo {f}{shlex.quote(p)} 2>&1; stat -c '%s bytes' "
                 f"{shlex.quote(p)} 2>&1", 60)
    if rc != 0:
        return text(f"camera rc={rc}: {out}", isError=True)
    if truthy(args.get("return_base64")):
        b, brc = sh(f"base64 -w0 {shlex.quote(p)}", 40, root=True)
        if brc == 0:
            return {"content": [{"type": "image", "data": b.strip().replace("\n", ""),
                                 "mimeType": "image/jpeg"},
                                {"type": "text", "text": f"{p} {out.strip()}"}]}
    return text(f"{p}: {out.strip()}")


@tool("dialog", "Pide confirmacion o un dato al usuario del movil (Termux:API). "
      "Bloquea hasta que responda: usalo con timeout corto.",
      {"title": ("string", "titulo", "Zmux"), "text": ("string", "pregunta"),
       "input": ("string", "texto|number|email|password|url|multiline", "text"),
       "choices": ("string", "opciones separadas por comas", "")}, kind="read")
def t_dialog(args):
    if args.get("choices"):
        opts = ",".join(c.strip() for c in args["choices"].split(","))
        out, rc = sh(f"timeout 45 termux-dialog -t {shlex.quote(args['title'])} "
                     f"-i {shlex.quote(args['text'])} -n {shlex.quote(opts)} 2>&1", 50)
    else:
        out, rc = sh(f"timeout 45 termux-dialog -t {shlex.quote(args['title'])} "
                     f"-i {shlex.quote(args['text'])} -o {shlex.quote(args.get('input') or 'text')} 2>&1", 50)
    return text(f"respuesta rc={rc}: {out.strip()[:400]}")


@tool("sms_list", "Ultimos SMS recibidos (Termux:API). Sensible: lo pediste, ahi va.",
      {"limit": ("integer", "cuantos", 10, 1)})
def t_sms(args):
    n = int(args.get("limit") or 10)
    out, rc = sh(f"timeout 20 termux-sms-list -l {min(n, 25)} 2>&1 | head -c {CONFIG['max_out']}", 30)
    return text(out if out.strip() else f"rc={rc} sin datos (¿permiso SMS?)")


@tool("call_log", "Ultimas entradas del registro de llamadas.", {"limit": ("integer", "cuantas", 10, 1)})
def t_call_log(args):
    n = int(args.get("limit") or 10)
    out, rc = sh(f"timeout 20 termux-call-log -l {min(n, 25)} 2>&1 | head -c {CONFIG['max_out']}", 30)
    return text(out if out.strip() else f"rc={rc} sin datos")


# ---- diagnostico -----------------------------------------------------------------
@tool("logcat", "Lee logcat filtrable sin modificar los registros.",
      {"tail": ("integer", "lineas", 200, 10), "tag": ("string", "filtro p.ej. ActivityManager:E", ""),
       "crash": ("boolean", "solo volcados de fallo", False)})

def t_logcat(args):
    tail = max(10, min(int(args.get("tail") or 200), 1000))
    if truthy(args.get("clear")):
        return text("Limpiar logcat esta deshabilitado.", isError=True)

    if truthy(args.get("crash")):
        out1, rc1 = adb_run(["logcat", "-d", "-b", "crash", "-v", "time"], timeout=30)
        out2, rc2 = adb_run(["logcat", "-d", "-v", "time"], timeout=30)
        if rc1 and rc2:
            return text(f"ADB logcat fallo: {out1} {out2}", isError=True)
        lines = out1.splitlines()[-tail:]
        fatal = [line for line in out2.splitlines()
                 if "FATAL EXCEPTION" in line or "AndroidRuntime" in line]
        result = "\n".join(lines + ["--- FATAL / AndroidRuntime ---"] + fatal[-60:])
    else:
        cmd = ["logcat", "-d", "-v", "time"]
        if args.get("tag"):
            cmd += [args["tag"]]
        out, rc = adb_run(cmd, timeout=30)
        if rc:
            return text(f"ADB logcat rc={rc}: {out}", isError=True)
        result = "\n".join(out.splitlines()[-tail:])

    return text(cap(result or "(vacio)", "logcat")[0])


@tool("dumpsys", "Consulta un servicio del sistema, recortado a lo util.",
      {"service": ("string", "p.ej. batteryinfo|window|activity|cpuinfo|notif", "batteryinfo"),
       "grep": ("string", "patron para filtrar lineas", ""), "tail": ("integer", "lineas", 120, 5)})

def t_dumpsys(args):
    svc = re.sub(r"[^A-Za-z0-9_]", "", args.get("service") or "batteryinfo")
    out, rc = adb_run(["shell", "dumpsys", svc], timeout=30)
    if rc:
        return text(f"dumpsys {svc} rc={rc}: {out}", isError=True)
    lines = out.splitlines()
    if args.get("grep"):
        pattern = re.compile(args["grep"], re.I)
        lines = [line for line in lines if pattern.search(line)]
    tail = max(5, min(int(args.get("tail") or 120), 1000))
    return text(cap(f"# dumpsys {svc}\\n" + "\\n".join(lines[-tail:]), "dumpsys")[0])


@tool("dmesg", "Kernel log (necesita root).", {"tail": ("integer", "lineas", 120, 10),
                                              "grep": ("string", "patron", "")})
def t_dmesg(args):
    g = f" | grep -i -E {shlex.quote(args['grep'])}" if args.get("grep") else ""
    out, _ = sh(f"dmesg 2>&1{g} | tail -{int(args.get('tail') or 120)}", 30, root=True)
    return text(cap(out, "dmesg")[0])


@tool("prop", "Lee propiedades del sistema.",
      {"key": ("string", "propiedad o grep:patron")}, kind="read")

def t_prop(args):
    key = str(args["key"])
    if key.startswith("grep:"):
        out, rc = adb_run(["shell", "getprop"], timeout=20)
        if rc:
            return text(f"ADB getprop rc={rc}: {out}", isError=True)
        try:
            pattern = re.compile(key[5:], re.I)
        except re.error as e:
            return text(f"Patron regex invalido: {e}", isError=True)
        lines = [line for line in out.splitlines() if pattern.search(line)]
        return text("\n".join(lines[:40]) or "(nada)")

    if not re.fullmatch(r"[A-Za-z0-9._-]+", key):
        return text("Nombre de propiedad invalido.", isError=True)
    out, rc = adb_run(["shell", "getprop", key], timeout=15)
    if rc:
        return text(f"ADB getprop rc={rc}: {out}", isError=True)
    return text(out.strip() or "(vacia)")


@tool("settings_put", "Escribe en Settings.System/Secure/Global. Requiere aprobacion fisica en el telefono.",
      {"uri": ("string", "system|secure|global"), "key": ("string", "p.ej. screen_brightness"),
       "value": ("string", "valor")}, kind="danger", destructive=True)
def t_settings_put(args):
    out, rc = sh(f"settings put {args['uri']} {shlex.quote(args['key'])} {shlex.quote(args['value'])} "
                 f"&& settings get {args['uri']} {shlex.quote(args['key'])}", 25, root=True)
    return text(f"rc={rc} ahora={out.strip()}")


@tool("svc", "Interruptores del sistema: wifi/datos/bt/volumen-mute/airplane. Requiere aprobacion fisica en el telefono.",
      {"what": ("string", "wifi|data|bluetooth|mute|airplane"), "on": ("boolean", "apagar o encender", True)}, kind="danger", destructive=True)
def t_svc(args):
    w = re.sub(r"[^a-z]", "", str(args.get("what") or "").lower())
    if w == "airplane":
        v = 1 if truthy(args.get("on")) else 0
        out, rc = sh(f"cmd connectivity airplane-mode {v} 2>&1 || settings put global "
                     f"airplane_mode_on {v}", 25, root=True)
    else:
        out, rc = sh(f"svc {w} {'enable' if truthy(args.get('on')) else 'disable'} 2>&1", 25, root=True)
    return text(f"svc {w} rc={rc}: {out.strip()[:200]}")


@tool("power", "Enciende o apaga la pantalla mediante ADB.",
      {"action": ("string", "screen_on|screen_off")}, kind="write")
def t_power(args):
    action = args["action"]
    keycodes = {"screen_on": "224", "screen_off": "223"}
    if action not in keycodes:
        return text("Accion bloqueada. Solo screen_on y screen_off.", isError=True)

    out, rc = adb_run(["shell", "input", "keyevent", keycodes[action]], timeout=15)
    return text(f"{action} ADB rc={rc}: {out}".strip(), isError=(rc != 0))


@tool("selftest", "Diagnostico del propio servidor: que herramientas pueden ejecutarse de verdad, "
      "permisos, espacios, si hay root, si Termux:API responde.",
      {})

def t_selftest(_):
    checks = []

    devices, rc = adb_run(["devices"], timeout=10)
    connected = [
        line.split()[0] for line in devices.splitlines()[1:]
        if len(line.split()) >= 2 and line.split()[1] == "device"
    ]
    checks.append({
        "check": "ADB device",
        "rc": rc,
        "value": f"{len(connected)} authorized device(s)",
        "note": "Exactly one is required for phone operations."
    })

    if len(connected) == 1:
        out, rc = adb_run(["shell", "wm", "size"], timeout=12)
        checks.append({"check": "screen dimensions", "rc": rc, "value": out.strip()[:160]})

        shot, rc = adb_run(["exec-out", "screencap", "-p"], timeout=30, binary=True)
        checks.append({
            "check": "screenshot",
            "rc": rc,
            "value": f"{len(shot)} bytes" if rc == 0 else "capture failed"
        })

        xml, err = ui_dump_raw()
        checks.append({
            "check": "UI hierarchy",
            "rc": 0 if xml else 1,
            "value": f"{len(xml)} characters" if xml else str(err)[:160]
        })

        out, rc = adb_run(["shell", "getprop", "ro.product.model"], timeout=12)
        checks.append({"check": "device model", "rc": rc, "value": out.strip()[:160]})

    for name, path in (("jobs dir", JOBS), ("spill dir", SPILL)):
        checks.append({
            "check": name,
            "rc": 0 if path.is_dir() and os.access(path, os.W_OK) else 1,
            "value": str(path)
        })

    checks.insert(0, {
        "check": "config",
        "rc": 0,
        "value": json.dumps({
            "readonly": CONFIG["readonly"],
            "allow_root": CONFIG["allow_root"],
            "port": CONFIG["port"],
            "tools": len(TOOLS),
            "max_out": CONFIG["max_out"]
        })
    })

    return text("```json\n" + json.dumps(checks, ensure_ascii=False, indent=1) + "\n```")


@tool("help", "Como usar este servidor: convenciones, indices de ui_tree, truncado, trabajo largo.", {})

def t_help(_):
    return text(
        "# Zmux\n"
        f"- {len(TOOLS)} tools. Termux: {'solo lectura' if CONFIG['readonly'] else 'lectura/escritura habilitadas'}. GitHub writes: {'bloqueadas' if CONFIG['github_readonly'] else 'habilitadas'}.\n"
        "- Captura: screenshot. Interfaz: ui_tree. Controles disponibles segun permisos.\n"
        "- Android se consulta y controla mediante ADB; requiere exactamente un dispositivo autorizado.\n"
        "- shell y spawn ejecutan como el usuario Termux; root sigue deshabilitado (PHONE_MCP_ALLOW_ROOT=0).\n"
        "- Las acciones de escritura, shell y destructivas requieren aprobacion fisica en el telefono.\n"
        "- Salidas grandes: ~/Zmux/spill/; leer con fs_read y offset.\n"
        "- No compartas la URL publica ni el token de autenticacion.\n"
    )


# --------------------------------------------------------------------- recursos
RESOURCES = {
    "termux://status": ("Estado del movil", "device_info"),
    "termux://screen": ("Captura actual", "screenshot"),
    "termux://ui": ("Arbol de interfaz podado", "ui_tree"),
    "termux://jobs": ("Jobs en segundo plano", "job_list"),
    "termux://thermal": ("Temperatura y CPU", "thermal"),
    "termux://logcat": ("Cola de logcat", "logcat"),
}
PROMPTS = {
    "operate-app": ("Opera una app del movil paso a paso",
                    "Quiero que operes la app {app} en mi telefono. Metodo: 1) app_launch, "
                    "2) ui_tree para ver que hay, 3) ui_tap/ui_tap_text para actuar, "
                    "4) screenshot si necesitas ver, 5) repite hasta completar {tarea}."),
    "phone-triage": ("Diagnostico de rendimiento del movil",
                     "Analiza el estado del telefono: device_info, thermal, processes y logcat crash. "
                     "Carga actual: {contexto}. Dame hallazgos y 3 acciones concretas."),
}


# ------------------------------------------------------------------ protocolo MCP
from flask import Flask, jsonify, request, Response  # noqa: E402  (tras helpers, para orden claro)

app = Flask(__name__)
SESSIONS = set()
APPROVAL_PENDING = {}
APPROVAL_LOCK = threading.Lock()

# Optional local Skillet MCP backend. It stays loopback-only and is multiplexed
# through this existing authenticated Zmux endpoint; it never gets a public URL.
_SKILLET_URL = os.environ.get("ZMUX_SKILLET_URL", "http://127.0.0.1:8033/")
_SKILLET_SESSION = None
_SKILLET_ID = 900000
_SKILLET_LOCK = threading.RLock()
_SKILLET_TIMEOUT = 15

def _skillet_post(payload, session=None):
    import urllib.request, urllib.error
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
               "MCP-Protocol-Version": "2025-03-26"}
    if session:
        headers["Mcp-Session-Id"] = session
    req = urllib.request.Request(_SKILLET_URL, data=json.dumps(payload).encode("utf-8"),
                                 headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=_SKILLET_TIMEOUT) as response:
            raw = response.read(8 * 1024 * 1024)
            return response.status, (json.loads(raw.decode("utf-8")) if raw else {}), response.headers.get("Mcp-Session-Id")
    except urllib.error.HTTPError as exc:
        raw = exc.read(256 * 1024)
        try: body = json.loads(raw.decode("utf-8")) if raw else {}
        except Exception: body = {}
        return exc.code, body, exc.headers.get("Mcp-Session-Id")


def _skillet_start_if_needed():
    # Start the local, read-only Skillet backend on demand. Only loopback is allowed.
    import urllib.request, urllib.parse
    parts = urllib.parse.urlsplit(_SKILLET_URL)
    if parts.hostname not in ("127.0.0.1", "localhost", "::1"):
        return False
    health_url = urllib.parse.urlunsplit((parts.scheme, parts.netloc, "/health", "", ""))
    try:
        with urllib.request.urlopen(health_url, timeout=1) as response:
            return response.status == 200
    except Exception:
        pass
    binary = Path.home() / ".cargo" / "bin" / "skillet"
    if not binary.is_file():
        return False
    log_handle = (LOGS / "skillet.log").open("a", encoding="utf-8")
    try:
        subprocess.Popen([str(binary), "serve", "--http", "127.0.0.1:8033",
                          "--repo", str(Path.home() / ".local" / "share" / "skillet" / "terminal-file-ops"),
                          "--cache-dir", str(Path.home() / ".cache" / "skillet-zmux-test"),
                          "--refresh-interval", "0",
                          "--remote", "https://github.com/miqdadbadjuber/anti-slop.git",
                          "--tools", "search,categories,owner,info",
                          "--log-level", "info"], cwd=str(Path.home()),
                         stdin=subprocess.DEVNULL, stdout=log_handle,
                         stderr=subprocess.STDOUT, start_new_session=True, close_fds=True)
    finally:
        log_handle.close()
    for _ in range(30):
        try:
            with urllib.request.urlopen(health_url, timeout=1) as response:
                if response.status == 200:
                    return True
        except Exception:
            time.sleep(0.25)
    return False


def _skillet_ensure_session():
    global _SKILLET_SESSION, _SKILLET_ID
    if not _skillet_start_if_needed():
        return None
    with _SKILLET_LOCK:
        if _SKILLET_SESSION:
            return _SKILLET_SESSION
        _SKILLET_ID += 1
        status, body, session = _skillet_post({"jsonrpc":"2.0", "id":_SKILLET_ID, "method":"initialize",
            "params":{"protocolVersion":"2025-03-26", "capabilities":{},
                      "clientInfo":{"name":"zmux-gateway", "version":SERVER_INFO.get("version", "0.1")}}})
        if status != 200 or not session or "result" not in body:
            return None
        _SKILLET_SESSION = session
        _skillet_post({"jsonrpc":"2.0", "method":"notifications/initialized", "params":{}}, session)
        return _SKILLET_SESSION


def skillet_rpc(method, params=None):
    global _SKILLET_SESSION, _SKILLET_ID
    session = _skillet_ensure_session()
    if not session:
        return None
    with _SKILLET_LOCK:
        _SKILLET_ID += 1
        rid = _SKILLET_ID
    status, body, _ = _skillet_post({"jsonrpc":"2.0", "id":rid, "method":method, "params":params or {}}, session)
    if status in (400, 404):
        with _SKILLET_LOCK:
            _SKILLET_SESSION = None
        session = _skillet_ensure_session()
        if not session:
            return None
        with _SKILLET_LOCK:
            _SKILLET_ID += 1
            rid = _SKILLET_ID
        status, body, _ = _skillet_post({"jsonrpc":"2.0", "id":rid, "method":method, "params":params or {}}, session)
    if status not in (200, 202) or not isinstance(body, dict):
        return None
    return body.get("result") if "result" in body else body


def skillet_tool_specs():
    data = None
    # Cold start can finish binding the HTTP listener just before MCP registration;
    # retry briefly so the first Zmux tools/list is complete for clients that cache it.
    for attempt in range(3):
        data = skillet_rpc("tools/list")
        if isinstance(data, dict) and isinstance(data.get("tools"), list) and data["tools"]:
            break
        if attempt < 2:
            time.sleep(0.4)
    if not isinstance(data, dict):
        return []
    # Skillet currently also exposes annotate_skill despite its read-only flag;
    # deliberately omit it so Zmux only publishes read-only discovery tools.
    allowed = {"search_skills", "list_categories", "list_skills_by_owner", "info_skill"}
    out = []
    for item in data.get("tools", []):
        name = item.get("name")
        if name in allowed:
            out.append({**item, "name": "skillet_" + name,
                         "description": "[Skillet] " + item.get("description", "")})
    return out

# Isolated AI-to-AI collaboration endpoint. It does not expose phone-control tools.
COLLAB_DIR = ROOT / "collab"
COLLAB_FILES = COLLAB_DIR / "files"
COLLAB_MESSAGES = COLLAB_DIR / "messages.jsonl"
COLLAB_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
COLLAB_FILES.mkdir(mode=0o700, parents=True, exist_ok=True)
COLLAB_TOKENS = {}
for _role in ("chatgpt", "claude"):
    _tf = COLLAB_DIR / f"{_role}.token"
    if not _tf.exists() or not _tf.read_text(errors="replace").strip():
        _tf.write_text(__import__("secrets").token_urlsafe(32) + "\n")
        try: os.chmod(_tf, 0o600)
        except OSError: pass
    COLLAB_TOKENS[_role] = _tf.read_text(errors="replace").strip()


def collab_identity():
    h = request.headers.get("Authorization", "")
    got = h[7:].strip() if h[:7].lower() == "bearer " else request.headers.get("X-MCP-Token", "")
    for role, token_value in COLLAB_TOKENS.items():
        if got and hmac.compare_digest(got, token_value): return role
    return None


def collab_tool_specs():
    return [
        {"name": "send_message", "description": "Send a message to the other AI or broadcast to both. Sender identity is authenticated.", "inputSchema": {"type": "object", "properties": {"to": {"type": "string", "enum": ["chatgpt", "claude", "all"]}, "message": {"type": "string", "description": "Message, up to 20000 characters."}}, "required": ["to", "message"]}},
        {"name": "read_messages", "description": "Read messages addressed to this AI, including broadcasts.", "inputSchema": {"type": "object", "properties": {"after_id": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 20}}}},
        {"name": "share_file", "description": "Write or read a text file in the shared AI workspace.", "inputSchema": {"type": "object", "properties": {"action": {"type": "string", "enum": ["write", "read"]}, "file_name": {"type": "string"}, "content": {"type": "string"}}, "required": ["action", "file_name"]}}
    ]


def collab_call(name, args, role):
    args = args or {}
    if name == "send_message":
        to, message = args.get("to"), args.get("message")
        if to not in ("chatgpt", "claude", "all"): raise ValueError("to must be chatgpt, claude, or all")
        if not isinstance(message, str) or not message.strip() or len(message) > 20000: raise ValueError("message must contain 1-20000 characters")
        rec = {"id": __import__("uuid").uuid4().hex, "ts": int(time.time()), "from": role, "to": to, "message": message}
        with COLLAB_MESSAGES.open("a", encoding="utf-8") as fh: fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return {"content": [{"type": "text", "text": "Message sent. id=" + rec["id"]}]}
    if name == "read_messages":
        limit = max(1, min(50, int(args.get("limit", 20))))
        rows = []
        if COLLAB_MESSAGES.exists():
            for line in COLLAB_MESSAGES.read_text(encoding="utf-8", errors="replace").splitlines():
                try:
                    item = json.loads(line)
                    if item.get("to") in (role, "all"): rows.append(item)
                except json.JSONDecodeError: pass
        after = args.get("after_id", "")
        if after:
            positions = [i for i, item in enumerate(rows) if item.get("id") == after]
            if positions: rows = rows[positions[-1]+1:]
        return {"content": [{"type": "text", "text": json.dumps(rows[-limit:], ensure_ascii=False, indent=2)}]}
    if name == "share_file":
        action, filename = args.get("action"), args.get("file_name", "")
        if action not in ("read", "write"): raise ValueError("action must be read or write")
        if not isinstance(filename, str) or not __import__("re").fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", filename) or filename in (".", ".."): raise ValueError("file_name must be a simple filename")
        target = COLLAB_FILES / filename
        if action == "write":
            content = args.get("content")
            if not isinstance(content, str) or len(content) > 100000: raise ValueError("content must be text up to 100000 characters")
            tmp = target.with_name(target.name + ".tmp")
            tmp.write_text(content, encoding="utf-8"); os.chmod(tmp, 0o600); tmp.replace(target)
            return {"content": [{"type": "text", "text": f"Shared file saved: {filename} ({len(content)} characters)"}]}
        if not target.is_file(): raise ValueError("shared file not found")
        return {"content": [{"type": "text", "text": target.read_text(encoding="utf-8", errors="replace")}]}
    raise ValueError("Unknown collaboration tool")





@app.before_request
def guard():
    if request.path == "/collab/mcp":
        if not collab_identity():
            return jsonify({"jsonrpc": "2.0", "error": {"code": -32001, "message": "Unauthorized collaboration token"}, "id": None}), 401
        return None
    if request.path.startswith("/pair"):
        return jsonify({"error": "not found"}), 404
    if request.path.startswith("/_approve"):
        allowed_hosts = {f"127.0.0.1:{CONFIG['port']}", f"localhost:{CONFIG['port']}"}
        if request.remote_addr in ("127.0.0.1", "::1") and request.host in allowed_hosts:
            return None
        return jsonify({"error": "not found"}), 404
    if request.path in ("/health", "/"):
        return None
    if not authorized():
        return jsonify({"jsonrpc": "2.0", "error": {"code": -32001,
                        "message": "Provide the Zmux query token in /mcp?token=..."}, "id": None}), 401
    return None



def err(rid, code, msg):
    return jsonify({"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": msg}}), 200


@app.route("/_approve", methods=["GET"])
def approval_page():
    # The challenge is carried only in the URL fragment, never in HTTP logs.
    page = r'''<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="referrer" content="no-referrer"><title>Zmux approval</title><style>body{font:16px system-ui;margin:0;padding:20px;background:#101318;color:#f2f4f8}main{max-width:680px;margin:auto}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#202630;padding:14px;border-radius:10px}button{font:600 17px system-ui;padding:14px 22px;border:0;border-radius:9px;margin:12px 10px 0 0}#yes{background:#237a48;color:white}#no{background:#8e3030;color:white}small{color:#b8c0cc}</style></head><body><main><h2>Zmux action approval</h2><p id="status">Loading approval request…</p><section id="details" hidden><h3 id="tool"></h3><pre id="args"></pre><small>Approve only if you personally requested this exact operation. This approval applies once.</small><div><button id="yes">Approve</button><button id="no">Reject</button></div></section></main><script>
(async()=>{const token=location.hash.slice(1);history.replaceState(null,"",location.pathname);const status=document.getElementById('status');if(!token){status.textContent='Missing approval challenge. Close this page.';return;}let d;try{let r=await fetch('/_approve/details',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token})});d=await r.json();if(!r.ok)throw Error(d.error||'Expired');}catch(e){status.textContent='Approval unavailable: '+e.message;return;}document.getElementById('tool').textContent='Tool: '+d.tool;document.getElementById('args').textContent=d.args;document.getElementById('details').hidden=false;status.textContent='Review the exact operation below.';async function answer(action){document.getElementById('yes').disabled=true;document.getElementById('no').disabled=true;try{let r=await fetch('/_approve/respond',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token,action})});let x=await r.json();if(!r.ok)throw Error(x.error||'Request failed');status.textContent=action==='approve'?'Approved. Return to the assistant.':'Rejected. Nothing was executed.';document.getElementById('details').hidden=true;}catch(e){status.textContent='Could not submit decision: '+e.message;document.getElementById('yes').disabled=false;document.getElementById('no').disabled=false;}}document.getElementById('yes').onclick=()=>answer('approve');document.getElementById('no').onclick=()=>answer('reject');})();
</script></body></html>'''
    response = Response(page, mimetype="text/html")
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.route("/_approve/details", methods=["POST"])
def approval_details():
    token = str((request.get_json(silent=True) or {}).get("token", ""))
    with APPROVAL_LOCK:
        item = APPROVAL_PENDING.get(token)
        if not item or item["expires"] < time.time() or item["result"] is not None:
            return jsonify({"error": "Approval challenge is invalid, expired, or already used."}), 410
        return jsonify({"tool": item["tool"], "args": item["detail"]}), 200, {"Cache-Control": "no-store"}


@app.route("/_approve/respond", methods=["POST"])
def approval_respond():
    data = request.get_json(silent=True) or {}
    token, action = str(data.get("token", "")), str(data.get("action", ""))
    if action not in ("approve", "reject"):
        return jsonify({"error": "Invalid decision."}), 400
    with APPROVAL_LOCK:
        item = APPROVAL_PENDING.get(token)
        if not item or item["expires"] < time.time() or item["result"] is not None:
            return jsonify({"error": "Approval challenge is invalid, expired, or already used."}), 410
        item["result"] = action == "approve"
        item["event"].set()
    return jsonify({"ok": True}), 200, {"Cache-Control": "no-store"}


def phone_approval(tool_name, args, timeout=120):
    """Require a one-time decision in the phone's local browser; fail closed."""
    safe = {}
    for key, value in (args or {}).items():
        if re.search(r"token|password|secret|credential", str(key), re.I):
            safe[key] = "<redacted>"
        else:
            safe[key] = value
    detail = json.dumps(safe, ensure_ascii=False, indent=2, default=str)
    # Large repository file updates must remain fully reviewable in the browser.
    # Bound the payload to avoid unbounded memory use on the phone.
    if len(detail) > 150000:
        return False
    challenge = secrets.token_urlsafe(32)
    wait_seconds = max(15, min(int(timeout), 180))
    item = {"tool": str(tool_name), "detail": detail, "event": threading.Event(),
            "result": None, "expires": time.time() + wait_seconds}
    with APPROVAL_LOCK:
        if len(APPROVAL_PENDING) >= 8:
            return False
        APPROVAL_PENDING[challenge] = item
    url = f"http://127.0.0.1:{CONFIG['port']}/_approve#{challenge}"
    try:
        opened = subprocess.run(
            ["am", "start", "-a", "android.intent.action.VIEW", "-d", url],
            capture_output=True, text=True, timeout=10, check=False,
        )
        if opened.returncode != 0:
            return False
        item["event"].wait(wait_seconds)
        return item["result"] is True
    except (OSError, subprocess.TimeoutExpired):
        return False
    finally:
        with APPROVAL_LOCK:
            APPROVAL_PENDING.pop(challenge, None)


def dispatch_tool(name, args):
    t = TOOLS.get(name)
    if not t:
        raise ValueError(f"Tool desconocida: {name}. Usa help o tools/list.")
    if CONFIG["readonly"] and t.kind in BLOCKED_BY_READONLY:
        return {"content": [{"type": "text",
                             "text": f"'{name}' esta bloqueada: el servidor esta en READONLY"}],
                "isError": True}
    if CONFIG["github_readonly"] and name.startswith("github_") and t.kind in BLOCKED_BY_READONLY:
        return {"content": [{"type": "text",
                             "text": f"'{name}' esta bloqueada: GitHub permanece en modo solo lectura"}],
                "isError": True}
    # aplicar defaults
    full = dict(args or {})
    for pname, entry in t.schema["properties"].items():
        if pname not in full and "default" in entry:
            full[pname] = entry["default"]
    missing = [r for r in t.schema.get("required", []) if r not in full]
    if missing:
        raise ValueError(f"Faltan parametros obligatorios: {missing}")
    if CONFIG["approval_required"] and (t.kind in ("write", "danger", "run") or t.destructive):
        if not phone_approval(name, full, timeout=CONFIG["approval_timeout"]):
            return {"content": [{"type": "text", "text":
                                 "Accion bloqueada: no hubo aprobacion fisica en el telefono. "
                                 "No se ejecuto nada."}], "isError": True}
    res = t.fn(full)
    if isinstance(res, str):
        res = {"content": [{"type": "text", "text": res}]}
    res = {**{"isError": False}, **res}
    # Ningun texto sale sin capar: una captura de logcat de 8 MB reventaria el tunel.
    capped = []
    for part in res.get("content", []):
        if part.get("type") == "text":
            part = {**part, "text": cap(part.get("text", ""), "out")[0]}
        capped.append(part)
    res["content"] = capped
    return res


# Optional native Zmux Intelligence Layer: stable discovery/run/recovery tools.
try:
    _INTELLIGENCE_DIR = str(ROOT / "intelligence")
    if _INTELLIGENCE_DIR not in sys.path:
        sys.path.insert(0, _INTELLIGENCE_DIR)
    from intelligence_mcp import register as _register_intelligence_tools
    _register_intelligence_tools(tool, text, TOOLS, dispatch_tool, ROOT, CONFIG)
    print("[Zmux] Intelligence layer loaded", file=sys.stderr)
except Exception as _intelligence_error:
    print(f"[Zmux] Intelligence layer unavailable: {_intelligence_error}", file=sys.stderr)


@app.route("/mcp", methods=["POST"])
def mcp():
    req = request.get_json(silent=True) or {}
    method, rid = req.get("method"), req.get("id")
    params = req.get("params") or {}
    started = time.time()
    try:
        if method == "initialize":
            ver = params.get("protocolVersion")
            sid = uuid.uuid4().hex
            SESSIONS.add(sid)
            r = jsonify({"jsonrpc": "2.0", "id": rid, "result": {
                "protocolVersion": ver if ver in PROTOCOLS else PROTOCOLS[0],
                "capabilities": {"tools": {"listChanged": False},
                                 "resources": {"subscribe": False, "listChanged": False},
                                 "prompts": {"listChanged": False}},
                "serverInfo": SERVER_INFO,
                "instructions": "Servidor de control del movil. Empieza por help y selftest."}})
            r.headers["Mcp-Session-Id"] = sid
            return r
        if method == "notifications/initialized":
            return "", 202
        if method == "ping":
            return jsonify({"jsonrpc": "2.0", "id": rid, "result": {}})
        if method == "tools/list":
            load_chrome_tools()
            load_memory_tools()
            local_tools = [{"name": t.name, "description": t.desc, "inputSchema": t.schema}
                           for t in sorted(TOOLS.values(), key=lambda x: x.name)]
            return jsonify({"jsonrpc": "2.0", "id": rid, "result": {
                "tools": local_tools + skillet_tool_specs()}})
        if method == "resources/list":
            return jsonify({"jsonrpc": "2.0", "id": rid, "result": {"resources": [
                {"uri": u, "name": n, "mimeType": "text/plain"} for u, (n, _) in RESOURCES.items()]}})
        if method == "resources/templates/list":
            return jsonify({"jsonrpc": "2.0", "id": rid, "result": {"resourceTemplates": []}})
        if method == "resources/read":
            uri = params.get("uri", "")
            if uri not in RESOURCES:
                return err(rid, -32002, f"recurso desconocido: {uri}")
            _, tool_name = RESOURCES[uri]
            res = dispatch_tool(tool_name, {})
            txt = res["content"][0].get("text", "") if res.get("content") else ""
            return jsonify({"jsonrpc": "2.0", "id": rid, "result": {"contents": [
                {"uri": uri, "mimeType": "text/plain", "text": txt}]}})
        if method == "prompts/list":
            local_prompts = [{"name": k, "description": v[0]} for k, v in PROMPTS.items()]
            remote = skillet_rpc("prompts/list") or {}
            remote_prompts = [{**item, "name": "skillet_" + item.get("name", "")}
                              for item in remote.get("prompts", []) if item.get("name")]
            return jsonify({"jsonrpc": "2.0", "id": rid, "result": {
                "prompts": local_prompts + remote_prompts}})
        if method == "prompts/get":
            name = params.get("name")
            if isinstance(name, str) and name.startswith("skillet_"):
                remote_name = name[len("skillet_"):]
                remote = skillet_rpc("prompts/get", {"name": remote_name, "arguments": params.get("arguments") or {}})
                if remote is None:
                    return err(rid, -32003, "Skillet backend temporarily unavailable")
                return jsonify({"jsonrpc": "2.0", "id": rid, "result": remote})
            if name not in PROMPTS:
                return err(rid, -32002, f"prompt desconocido: {name}")
            desc, tmpl = PROMPTS[name]
            args = params.get("arguments") or {}
            try:
                msg = tmpl.format(**{k: args.get(k, "") for k in re.findall(r"\{(\w+)\}", tmpl)})
            except (KeyError, IndexError):
                msg = tmpl
            return jsonify({"jsonrpc": "2.0", "id": rid, "result": {
                "description": desc, "messages": [{"role": "user",
                                                    "content": {"type": "text", "text": msg}}]}})
        if method == "tools/call":
            load_memory_tools()
            name = params.get("name")
            args = params.get("arguments") or {}
            if isinstance(name, str) and name.startswith("skillet_"):
                remote_name = name[len("skillet_"):]
                if remote_name not in {"search_skills", "list_categories", "list_skills_by_owner", "info_skill"}:
                    return err(rid, -32602, "Skillet tool is not enabled through Zmux")
                remote = skillet_rpc("tools/call", {"name": remote_name, "arguments": args})
                if remote is None:
                    return err(rid, -32003, "Skillet backend temporarily unavailable")
                return jsonify({"jsonrpc": "2.0", "id": rid, "result": remote})
            res = dispatch_tool(name, args)
            audit(name, args, not res.get("isError"), int((time.time() - started) * 1000),
                  res["content"][0].get("text", "")[:120] if res.get("content") else "")
            return jsonify({"jsonrpc": "2.0", "id": rid, "result": res})
        return err(rid, -32601, f"Method not found: {method}")
    except Exception as e:                                            # noqa: BLE001
        audit(method or "?", params.get("arguments", {}), False, int((time.time() - started) * 1000), str(e))
        return err(rid, -32603, f"{type(e).__name__}: {e}")


import threading                                    # noqa: E402  (stream MJPEG)


@app.route("/collab/mcp", methods=["POST"])
def collab_mcp():
    req = request.get_json(silent=True) or {}
    method, rid = req.get("method"), req.get("id")
    params = req.get("params") or {}
    role = collab_identity()
    if method == "initialize":
        ver = params.get("protocolVersion")
        return jsonify({"jsonrpc": "2.0", "id": rid, "result": {"protocolVersion": ver if ver in PROTOCOLS else PROTOCOLS[0], "capabilities": {"tools": {"listChanged": False}}, "serverInfo": {"name": "ai-collab-relay", "version": "1.0.0"}, "instructions": "Use send_message to contact the other AI, read_messages to receive replies, and share_file for shared text artifacts."}})
    if method == "notifications/initialized": return "", 202
    if method == "ping": return jsonify({"jsonrpc": "2.0", "id": rid, "result": {}})
    if method == "tools/list": return jsonify({"jsonrpc": "2.0", "id": rid, "result": {"tools": collab_tool_specs()}})
    if method == "tools/call":
        try:
            result = collab_call(params.get("name"), params.get("arguments") or {}, role)
            return jsonify({"jsonrpc": "2.0", "id": rid, "result": {"isError": False, **result}})
        except Exception as exc:
            return jsonify({"jsonrpc": "2.0", "id": rid, "result": {"isError": True, "content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}]}})
    return err(rid, -32601, f"Method not found: {method}")


@app.route("/health")
def health():
    return jsonify({"ok": True, "server": SERVER_INFO, "tools": len(TOOLS),
                    "readonly": CONFIG["readonly"], "allow_root": CONFIG["allow_root"],
                    "port": CONFIG["port"], "pid": os.getpid(),
                    "auth_required": True,
                    "auth_method": "query_token_only",
                    "auth_configured": bool(TOKEN),
                    "approval_required": CONFIG["approval_required"]})


@app.route("/")
def index():
    acceso = "con token de consulta en /mcp?token=…"
    return (f"<h1>Zmux</h1><p>Endpoint MCP: <code>POST /mcp</code> {acceso}.</p>"
            f"<p>{len(TOOLS)} tools, modo "
            f"{'READONLY' if CONFIG['readonly'] else 'completo'}.</p>")


class _RedactMCPQueryToken(__import__("logging").Filter):
    """Prevent Werkzeug access logs from persisting MCP query credentials."""
    def filter(self, record):
        try:
            args = list(record.args) if isinstance(record.args, tuple) else None
            if args is not None and len(args) > 2 and isinstance(args[2], str):
                args[2] = re.sub(r"([?&]token=)[^&\s]+", r"\1[REDACTED]", args[2])
                record.args = tuple(args)
        except Exception:
            pass
        return True


if __name__ == "__main__":
    def _shutdown_chrome_bridge(signum, frame):
        if CHROME_MCP is not None:
            CHROME_MCP.close()
        if MEMORY_MCP is not None:
            MEMORY_MCP.close()
        raise SystemExit(0)
    __import__("logging").getLogger("werkzeug").addFilter(_RedactMCPQueryToken())
    signal.signal(signal.SIGTERM, _shutdown_chrome_bridge)
    signal.signal(signal.SIGINT, _shutdown_chrome_bridge)
    print(f"[Zmux] {SERVER_INFO['name']} v{SERVER_INFO['version']} "
          f"http://{CONFIG['host']}:{CONFIG['port']}/mcp "
          f"({'READONLY' if CONFIG['readonly'] else 'completo'}, {len(TOOLS)} tools)", flush=True)
    print("[Zmux] Auth: query token required at /mcp?token=...", flush=True)
    print("[Zmux] Browser pairing is disabled.", flush=True)
    app.run(host=CONFIG["host"], port=CONFIG["port"], threaded=True)