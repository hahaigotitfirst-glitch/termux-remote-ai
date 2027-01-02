#!/data/data/com.termux/files/usr/bin/bash
# Zmux installer for Termux / Android. Installs into a separate runtime directory.
# Usage: curl -fsSL https://raw.githubusercontent.com/hahaigotitfirst-glitch/termux-remote-ai/main/setup.sh | bash

set -Eeuo pipefail
umask 077

REPO="${ZMUX_REPO:-hahaigotitfirst-glitch/termux-remote-ai}"
BRANCH="${ZMUX_BRANCH:-main}"
RAW="${ZMUX_RAW_BASE:-https://raw.githubusercontent.com/${REPO}/${BRANCH}}"
RUNTIME="${ZMUX_HOME:-$HOME/.local/share/zmux}"
BIN_DIR="$HOME"
SERVER="$RUNTIME/server.py"
GITHUB_MODULE="$RUNTIME/github_mcp.py"
COMPOSIO_MODULE="$RUNTIME/composio_mcp.py"
CHROME_MODULE="$RUNTIME/chrome_mcp.py"
MEMORY_MODULE="$RUNTIME/memory_mcp.py"
INTELLIGENCE_MODULE="$RUNTIME/intelligence/intelligence_mcp.py"
CONFIG="$RUNTIME/config.env"
LOG="$RUNTIME/server.log"
PIDFILE="$RUNTIME/server.pid"
STARTER="$BIN_DIR/zmux-start.sh"
STOPPER="$BIN_DIR/zmux-stop.sh"
PORT="${ZMUX_PORT:-8002}"
PORT_WAS_SET=0
[[ -n "${ZMUX_PORT:-}" ]] && PORT_WAS_SET=1
READONLY=""
GITHUB_READONLY=""
ZROK_ENABLED="${ZMUX_ZROK_ENABLED:-}"
ZROK_NAME="${ZMUX_ZROK_NAME:-}"
START=1
TUNNEL_STARTER="$BIN_DIR/zmux-tunnel-start.sh"
TUNNEL_STOPPER="$BIN_DIR/zmux-tunnel-stop.sh"

say() { printf '\n==> %s\n' "$*"; }
warn() { printf 'WARNING: %s\n' "$*" >&2; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

show_banner() {
  cat <<'ZMUX_BANNER'
 ______  __ _   ___  __
|_  /  \/  | | | \ \/ /
 / /| |\/| | |_| |>  <
/___|_|  |_|\___//_/\_\
ZMUX_BANNER
  printf '%s\n\n' '  Android Control Server | Termux + MCP'
}

while (($#)); do
  case "$1" in
    --enable-control) READONLY=0 ;;
    --readonly) READONLY=1 ;;
    --enable-github-writes) GITHUB_READONLY=0 ;;
    --github-readonly) GITHUB_READONLY=1 ;;
    --enable-zrok) ZROK_ENABLED=1 ;;
    --disable-zrok) ZROK_ENABLED=0 ;;
    --zrok-name)
      shift
      (($#)) || die "--zrok-name requires an existing public zrok name"
      ZROK_NAME="$1"
      ZROK_ENABLED=1
      ;;
    --no-start) START=0 ;;
    --port)
      shift
      (($#)) || die "--port requires a number"
      PORT="$1"
      PORT_WAS_SET=1
      ;;
    -h|--help)
      cat <<'HELP'
Zmux Termux installer

  bash setup.sh [options]

Options:
  --readonly        Keep shell/run and write tools disabled (the default).
  --enable-control  Explicitly enable Termux shell/run and write tools.
  --enable-github-writes  Enable GitHub mutation tools (phone approval is disabled by default).
  --github-readonly Keep GitHub mutation tools disabled (the default).
  --enable-zrok     Enable optional zrok2 public tunnel (requires an existing public name).
  --disable-zrok    Disable automatic zrok tunnel startup.
  --zrok-name NAME  Use an existing public zrok2 name; also enables the tunnel.
  --no-start        Install/update files without starting the server or tunnel.
  --port PORT       Local HTTP port (default: 8002).
  -h, --help        Show this help.

Defaults: read-only ON, phone approval OFF, GitHub writes OFF, query-token authentication ON,
root execution OFF, and listener bound to 127.0.0.1. A public tunnel is opt-in.
Installs under ~/.local/share/zmux and does not modify ~/phone-mcp.
HELP
      exit 0
      ;;
    *) die "Unknown option: $1 (use --help)" ;;
  esac
  shift
done

show_banner

case "${PREFIX:-}" in
  */com.termux/files/usr) ;;
  *) die "Run this installer inside the Termux app." ;;
esac

[[ "$PORT" =~ ^[0-9]{1,5}$ ]] && ((PORT >= 1 && PORT <= 65535)) || die "Invalid port: $PORT"
# Install mandatory Termux packages when absent; optional integrations stay opt-in.
missing_packages=()
command -v python3 >/dev/null 2>&1 || missing_packages+=(python)
command -v curl >/dev/null 2>&1 || missing_packages+=(curl)
if (("${#missing_packages[@]}")); then
  command -v pkg >/dev/null 2>&1 || die "Missing required tools (${missing_packages[*]}) and Termux pkg is unavailable."
  say "Installing required Termux packages: ${missing_packages[*]}"
  pkg install -y "${missing_packages[@]}" || die "Could not install required packages: ${missing_packages[*]}"
fi
command -v python3 >/dev/null 2>&1 || die "Python 3 is still unavailable after package installation."
command -v curl >/dev/null 2>&1 || die "curl is still unavailable after package installation."
read_config_value() { [[ -f "$CONFIG" ]] && sed -n "s/^$1=//p" "$CONFIG" | tail -n 1 || true; }
ZROK_ENABLED="${ZROK_ENABLED:-$(read_config_value ZMUX_ZROK_ENABLED)}"
ZROK_ENABLED="${ZROK_ENABLED:-0}"
ZROK_NAME="${ZROK_NAME:-$(read_config_value ZMUX_ZROK_NAME)}"
[[ "$ZROK_ENABLED" == 0 || "$ZROK_ENABLED" == 1 ]] || die "ZMUX_ZROK_ENABLED must be 0 or 1"
if [[ "$ZROK_ENABLED" == 1 ]]; then
  [[ "$ZROK_NAME" =~ ^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$ ]] || die "zrok is enabled but no valid --zrok-name was supplied."
  command -v zrok2 >/dev/null 2>&1 || die "zrok2 is enabled but not installed. Install and enable zrok2 first, or use --disable-zrok."
  zrok2 share public --help 2>&1 | grep -q -- '--name-selection' || die "Installed zrok2 lacks --name-selection; update zrok2 or disable zrok integration."
fi
if ! python3 -c 'import flask' >/dev/null 2>&1; then
  say "Installing the lightweight Flask dependency"
  python3 -m pip --version >/dev/null 2>&1 || pkg install -y python-pip
  python3 -m pip install flask || die "Could not install Flask; install it with: python3 -m pip install flask"
fi

mkdir -p "$RUNTIME" "$RUNTIME/logs" "$RUNTIME/state" "$RUNTIME/spill" "$RUNTIME/tmp"
chmod 700 "$RUNTIME" "$RUNTIME/logs" "$RUNTIME/state" "$RUNTIME/spill" "$RUNTIME/tmp"

STAGE="$(mktemp -d "${TMPDIR:-$PREFIX/tmp}/zmux-install.XXXXXX")"
trap 'rm -rf "$STAGE"' EXIT

say "Downloading Zmux from $REPO@$BRANCH"
python3 - "$REPO" "$BRANCH" "$RAW" "$STAGE" <<'PYDOWNLOAD' || die "Could not download Zmux sources; check repository access and ~/.config/zmux/github.token"
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
import os, stat, sys

repo, branch, raw_base, stage = sys.argv[1:]
stage = Path(stage)
token_path = Path.home() / ".config/zmux/github.token"
token = os.environ.get("ZMUX_GITHUB_TOKEN", "").strip()
if not token and token_path.is_file():
    mode = stat.S_IMODE(token_path.stat().st_mode)
    if mode & 0o077:
        raise SystemExit("GitHub token file permissions are too open; run chmod 600 ~/.config/zmux/github.token")
    token = token_path.read_text().strip()

for filename in ("server.py", "github_mcp.py", "composio_mcp.py", "chrome_mcp.py", "memory_mcp.py", "intelligence/intelligence_mcp.py"):
    if token:
        url = f"https://api.github.com/repos/{repo}/contents/{filename}?ref={branch}"
        headers = {"Accept": "application/vnd.github.raw", "X-GitHub-Api-Version": "2022-11-28", "Authorization": f"Bearer {token}"}
    else:
        url = f"{raw_base.rstrip('/')}/{filename}"
        headers = {"User-Agent": "Zmux-Termux-Installer"}
    request = Request(url, headers=headers)
    try:
        with urlopen(request, timeout=30) as response:
            data = response.read(2 * 1024 * 1024 + 1)
        if len(data) > 2 * 1024 * 1024:
            raise SystemExit(f"{filename} exceeds the 2 MiB installer limit")
        if not data:
            raise SystemExit(f"{filename} downloaded empty")
        target = stage / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        print(f"Downloaded {filename} ({len(data)} bytes)")
    except HTTPError as exc:
        if exc.code == 404 and not token:
            raise SystemExit(f"{filename}: repository is private or file does not exist; save a fine-grained token to ~/.config/zmux/github.token")
        raise SystemExit(f"{filename}: GitHub returned HTTP {exc.code}")
    except (URLError, TimeoutError) as exc:
        raise SystemExit(f"{filename}: network error ({type(exc).__name__})")
PYDOWNLOAD
python3 -m py_compile "$STAGE/server.py" "$STAGE/github_mcp.py" "$STAGE/composio_mcp.py" "$STAGE/chrome_mcp.py" "$STAGE/memory_mcp.py" "$STAGE/intelligence/intelligence_mcp.py" || die "Downloaded Python files failed compilation"

# Termux-MCP patch integration gate. The repository server.py is the patched
# implementation; do not silently install an upstream/unpatched server if a
# required capability disappears from the release. This check runs before any
# installed runtime file is replaced.
say "Installing and verifying the integrated Termux-MCP patch set"
python3 - "$STAGE/server.py" "$STAGE/github_mcp.py" "$STAGE/composio_mcp.py" <<'PYPATCH' || die "Termux-MCP patch verification failed; installed runtime was not replaced"
import ast
import sys
from pathlib import Path

server_path, github_path, composio_path = map(Path, sys.argv[1:])
source = server_path.read_text(encoding="utf-8")
github_source = github_path.read_text(encoding="utf-8")
tree = ast.parse(source, filename=str(server_path))
github_tree = ast.parse(github_source, filename=str(github_path))
composio_tree = ast.parse(composio_path.read_text(encoding="utf-8"), filename=str(composio_path))

tools = {}
functions = set()
assignments = {}
for node in ast.walk(tree):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        functions.add(node.name)
        for dec in node.decorator_list:
            if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Name) and dec.func.id == "tool":
                if dec.args and isinstance(dec.args[0], ast.Constant) and isinstance(dec.args[0].value, str):
                    name = dec.args[0].value
                    kind = "read"
                    for kw in dec.keywords:
                        if kw.arg == "kind" and isinstance(kw.value, ast.Constant):
                            kind = kw.value.value
                    tools[name] = kind
    elif isinstance(node, ast.Assign):
        for target in node.targets:
            if isinstance(target, ast.Name):
                assignments[target.id] = node.value

# Exact 57-tool inventory captured from the verified live Termux-MCP runtime.
expected_tools = {
    "app_clear_data", "app_current", "app_info", "app_installed", "app_kill",
    "app_launch", "app_permission", "battery", "call_log", "camera_shot",
    "clipboard", "device_info", "dialog", "dmesg", "dumpsys", "fs_delete",
    "fs_find", "fs_grep", "fs_list", "fs_move", "fs_pull", "fs_push",
    "fs_read", "fs_stat", "fs_write", "help", "job_kill", "job_list",
    "job_out", "location", "logcat", "network", "notify", "power",
    "processes", "prop", "screenshot", "selftest", "sensors", "settings_put",
    "shell", "sms_list", "spawn", "storage", "svc", "termux_background",
    "termux_exec", "thermal", "tts", "ui_key", "ui_scroll", "ui_swipe",
    "ui_tap", "ui_tap_text", "ui_tree", "ui_type", "vibrate",
}
missing = sorted(expected_tools - set(tools))
optional_tools = {"shizuku_shell"}
extra = sorted(set(tools) - expected_tools - optional_tools)
wrong = []
if extra:
    wrong.append("unexpected tool names: " + ", ".join(extra))
required_kinds = {
    "shell": "run", "termux_exec": "run", "spawn": "run", "shizuku_shell": "run",
    "termux_background": "run", "job_list": "read", "job_out": "read",
    "job_kill": "write", "fs_read": "read", "fs_write": "write",
    "fs_delete": "danger", "screenshot": "read", "ui_tree": "read",
    "ui_tap": "write", "ui_tap_text": "write", "ui_swipe": "write",
    "ui_scroll": "write", "ui_type": "write", "ui_key": "write",
    "logcat": "read", "prop": "read", "power": "write",
}
wrong.extend([f"{name}: expected {kind}, got {tools.get(name)}"
              for name, kind in required_kinds.items()
              if name in tools and tools[name] != kind])
required_functions = {
    "adb_run", "dispatch_tool", "phone_approval", "t_shell", "t_spawn", "t_termux_exec",
    "t_termux_background", "t_fs_write", "t_fs_delete", "t_screenshot",
    "t_ui_tree", "t_ui_tap", "t_ui_tap_text", "t_ui_swipe", "t_ui_scroll",
    "t_ui_type", "t_ui_key", "t_power", "t_selftest", "collab_identity",
    "collab_tool_specs", "collab_call", "collab_mcp",
}
missing_functions = sorted(required_functions - functions)
blocked = assignments.get("BLOCKED_BY_READONLY")
blocked_values = {n.value for n in ast.walk(blocked) if isinstance(n, ast.Constant) and isinstance(n.value, str)} if blocked else set()
if not {"write", "danger", "run"}.issubset(blocked_values):
    wrong.append("BLOCKED_BY_READONLY must include write, danger, and run")
# Behavioral fingerprints for important historical patches, not just tool names.
required_markers = {
    "exactly-one-authorized-ADB-device selection": ["adb", "devices", '== "device"', "len(devices) != 1"],
    "binary ADB screenshot capture": ['"exec-out", "screencap", "-p"', 'binary=True', '"type": "image"', '"mimeType"'],
    "ADB UI hierarchy with retry handling": ['"uiautomator", "dump"', "for attempt in range(3)", "ensure_awake"],
    "ADB app/device controls": ['"am", "start"', '"dumpsys", "package"', '"getprop", "ro.product.model"'],
    "read-only system diagnostics": ['@tool("logcat"', '@tool("prop"', '"logcat", "-d"'],
    "screen-only power control": ['keycodes = {"screen_on": "224", "screen_off": "223"}', '"Accion bloqueada. Solo screen_on y screen_off."'],
    "phone-side browser approval gate": ["phone_approval", "android.intent.action.VIEW", "APPROVAL_PENDING", "approval_required", "/_approve/respond"],
    "isolated authenticated AI collaboration": ["collab_identity", '"/collab/mcp"', 'for _role in ("chatgpt", "claude")', 'f"{_role}.token"'],
    "bounded UI repeat controls": ['min(int(args.get("repeat") or 1), 10)', 'min(int(args.get("times") or 1), 30)'],
    "safe root default": ['_env("PHONE_MCP_ALLOW_ROOT", "0")'],
    "safe read-only default": ['_env("PHONE_MCP_READONLY", "1")'],
    "disabled legacy pairing URL": ['if request.path.startswith("/pair"):', 'return jsonify({"error": "not found"}), 404'],
    "mandatory query-token-only MCP authentication": ['"auth_required": True','request.args.get("token", "") if request.path == "/mcp" else ""', "hmac.compare_digest(supplied, TOKEN)", '"auth_method": "query_token_only"', "Provide the Zmux query token"],
}
for label, markers in required_markers.items():
    if not all(marker in source for marker in markers):
        wrong.append("missing behavior fingerprint: " + label)
if 'get("confirm")' in source or "confirm=true" in source:
    wrong.append("AI-controlled confirmation remains")
if any(marker in source for marker in ("generate_pair_code", "zmux_session", '@app.route("/pair"', '@app.route("/pair/exchange"')):
    wrong.append("obsolete one-time-code/session-cookie pairing remains")
if 'request.headers.get("Authorization"' in source[source.find("def authorized()") : source.find("# ----------------------------------------------------------------------- utilidades")]:
    wrong.append("main MCP authentication must not accept Authorization headers")
if "MEMORY_MCP" not in source or "load_memory_tools" not in source:
    wrong.append("optional Memory MCP integration is missing")
if "_register_intelligence_tools" not in source:
    wrong.append("native Intelligence Layer registration is missing")
if "_register_github_tools" not in source or "github_mcp" not in source:
    missing_functions.append("server GitHub extension registration")
if "_register_composio_tools" not in source or "composio_mcp" not in source:
    missing_functions.append("server Composio extension registration")
composio_functions = {n.name for n in ast.walk(composio_tree) if isinstance(n, ast.FunctionDef)}
if "register" not in composio_functions:
    missing_functions.append("composio_mcp.register")
if 'method.upper() not in ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE")' not in github_source:
    wrong.append("GitHub extension must allow GET/HEAD/POST/PUT/PATCH/DELETE methods")
github_functions = {n.name for n in ast.walk(github_tree) if isinstance(n, ast.FunctionDef)}
if "register" not in github_functions:
    missing_functions.append("github_mcp.register")
if missing or wrong or missing_functions:
    print("Missing patched tools:", ", ".join(missing) or "none")
    print("Incorrect patch classifications / behavior:", "; ".join(wrong) or "none")
    print("Missing patch functions:", ", ".join(missing_functions) or "none")
    raise SystemExit(1)
print(f"Verified exact {len(expected_tools)}-tool Termux-MCP inventory plus optional Shizuku shell, and {len(required_functions)} required implementation functions.")
print("Verified ADB device selection, binary screenshots, UI hierarchy/retries, app/device controls, read-only diagnostics, bounded UI actions, phone-side approval, collaboration authentication, root-disabled defaults, read-only enforcement, GitHub and Composio extension registration.")
PYPATCH

if [[ -f "$SERVER" ]]; then
  cp -p "$SERVER" "$SERVER.backup.$(date +%Y%m%d-%H%M%S)"
fi
if [[ -f "$GITHUB_MODULE" ]]; then
  cp -p "$GITHUB_MODULE" "$GITHUB_MODULE.backup.$(date +%Y%m%d-%H%M%S)"
fi
if [[ -f "$COMPOSIO_MODULE" ]]; then
  cp -p "$COMPOSIO_MODULE" "$COMPOSIO_MODULE.backup.$(date +%Y%m%d-%H%M%S)"
fi
if [[ -f "$CHROME_MODULE" ]]; then
  cp -p "$CHROME_MODULE" "$CHROME_MODULE.backup.$(date +%Y%m%d-%H%M%S)"
fi
if [[ -f "$MEMORY_MODULE" ]]; then
  cp -p "$MEMORY_MODULE" "$MEMORY_MODULE.backup.$(date +%Y%m%d-%H%M%S)"
fi
mkdir -p "$(dirname "$INTELLIGENCE_MODULE")"
if [[ -f "$INTELLIGENCE_MODULE" ]]; then
  cp -p "$INTELLIGENCE_MODULE" "$INTELLIGENCE_MODULE.backup.$(date +%Y%m%d-%H%M%S)"
fi
install -m 600 "$STAGE/server.py" "$SERVER"
install -m 600 "$STAGE/github_mcp.py" "$GITHUB_MODULE"
install -m 600 "$STAGE/composio_mcp.py" "$COMPOSIO_MODULE"
install -m 600 "$STAGE/chrome_mcp.py" "$CHROME_MODULE"
install -m 600 "$STAGE/memory_mcp.py" "$MEMORY_MODULE"
install -m 600 "$STAGE/intelligence/intelligence_mcp.py" "$INTELLIGENCE_MODULE"

say "Writing secure configuration"
python3 - "$CONFIG" "$PORT" "$PORT_WAS_SET" "$READONLY" "$GITHUB_READONLY" "$ZROK_ENABLED" "$ZROK_NAME" <<'PY'
from pathlib import Path
import sys

path = Path(sys.argv[1])
port = sys.argv[2]
port_was_set = sys.argv[3] == "1"
readonly = sys.argv[4]
github_readonly = sys.argv[5]
zrok_enabled = sys.argv[6]
zrok_name = sys.argv[7]
existing_lines = path.read_text().splitlines() if path.exists() else []
existing = {}
for line in existing_lines:
    stripped = line.strip()
    if stripped and not stripped.startswith("#") and "=" in stripped:
        key, value = stripped.split("=", 1)
        existing[key.strip()] = value.strip().strip('"').strip("'")

# Keep local choices on routine updates; explicit installer flags take precedence.
settings = {
    "PHONE_MCP_HOST": "127.0.0.1",
    "PHONE_MCP_PORT": port if port_was_set or "PHONE_MCP_PORT" not in existing else existing["PHONE_MCP_PORT"],
    "PHONE_MCP_AUTH": "1",
    "PHONE_MCP_READONLY": readonly or existing.get("PHONE_MCP_READONLY", "1"),
    "PHONE_MCP_APPROVAL_REQUIRED": "0",
    "PHONE_MCP_GITHUB_READONLY": github_readonly or existing.get("PHONE_MCP_GITHUB_READONLY", "1"),
    "PHONE_MCP_ALLOW_ROOT": "0",
    "ZMUX_ZROK_ENABLED": zrok_enabled if zrok_enabled else existing.get("ZMUX_ZROK_ENABLED", "0"),
    "ZMUX_ZROK_NAME": zrok_name if zrok_name else existing.get("ZMUX_ZROK_NAME", ""),
}
seen = set()
out = []
for line in existing_lines:
    stripped = line.strip()
    if stripped and not stripped.startswith("#") and "=" in stripped:
        key = stripped.split("=", 1)[0].strip()
        if key in settings:
            if key not in seen:
                out.append(f"{key}={settings[key]}")
                seen.add(key)
            continue
    out.append(line)
for key, value in settings.items():
    if key not in seen:
        out.append(f"{key}={value}")
path.write_text("\n".join(out) + "\n")
path.chmod(0o600)
PY

# Report and use the effective preserved port, not merely the CLI default.
PORT="$(read_config_value PHONE_MCP_PORT)"
PORT="${PORT:-8002}"

cat > "$STARTER" <<'START'
#!/data/data/com.termux/files/usr/bin/bash
set -Eeuo pipefail
RUNTIME="$HOME/.local/share/zmux"
SERVER="$RUNTIME/server.py"
LOG="$RUNTIME/server.log"
PIDFILE="$RUNTIME/server.pid"
CONFIG="$RUNTIME/config.env"
[[ -f "$SERVER" && -f "$CONFIG" ]] || { echo "Zmux is not installed; run setup.sh first."; exit 1; }
# The config file is the source of truth for this managed service.
unset PHONE_MCP_HOST PHONE_MCP_PORT PHONE_MCP_AUTH PHONE_MCP_READONLY PHONE_MCP_APPROVAL_REQUIRED PHONE_MCP_APPROVAL_TIMEOUT PHONE_MCP_GITHUB_READONLY PHONE_MCP_ALLOW_ROOT PHONE_MCP_TOKEN
config_value() { sed -n "s/^$1=//p" "$CONFIG" | tail -n 1; }
PORT="$(config_value PHONE_MCP_PORT)"
READONLY="$(config_value PHONE_MCP_READONLY)"
GITHUB_READONLY="$(config_value PHONE_MCP_GITHUB_READONLY)"
PORT="${PORT:-8002}"
READONLY="${READONLY:-1}"
GITHUB_READONLY="${GITHUB_READONLY:-1}"
[[ "$PORT" =~ ^[0-9]{1,5}$ ]] && ((PORT >= 1 && PORT <= 65535)) || { echo "Invalid port in $CONFIG"; exit 1; }
[[ "$READONLY" == 0 || "$READONLY" == 1 ]] || { echo "Invalid PHONE_MCP_READONLY in $CONFIG"; exit 1; }
[[ "$GITHUB_READONLY" == 0 || "$GITHUB_READONLY" == 1 ]] || { echo "Invalid PHONE_MCP_GITHUB_READONLY in $CONFIG"; exit 1; }
if [[ -f "$PIDFILE" ]]; then
  oldpid="$(cat "$PIDFILE" 2>/dev/null || true)"
  if [[ "$oldpid" =~ ^[0-9]+$ ]] && kill -0 "$oldpid" 2>/dev/null; then
    args="$(ps -p "$oldpid" -o args= 2>/dev/null || true)"
    if [[ "$args" == *"$SERVER"* ]]; then
      kill "$oldpid" 2>/dev/null || true
      for _ in {1..10}; do kill -0 "$oldpid" 2>/dev/null || break; sleep 0.3; done
    fi
  fi
  rm -f "$PIDFILE"
fi
nohup python3 "$SERVER" >> "$LOG" 2>&1 </dev/null &
pid=$!
printf '%s\n' "$pid" > "$PIDFILE"
chmod 600 "$PIDFILE"
for _ in {1..25}; do
  if curl -fsS "http://127.0.0.1:$PORT/health" -o "$RUNTIME/health.json"; then
    if kill -0 "$pid" 2>/dev/null && [[ "$(ps -p "$pid" -o args= 2>/dev/null || true)" == *"$SERVER"* ]] && python3 - "$RUNTIME/health.json" <<'PY'
import json,sys
try:
    data=json.load(open(sys.argv[1]))
    raise SystemExit(0 if data.get("server",{}).get("name")=="zmux" else 1)
except Exception:
    raise SystemExit(1)
PY
    then
      echo "Zmux is running at http://127.0.0.1:$PORT/mcp (pid $pid)."
      echo "Termux read/write mode: $READONLY (0=enabled). GitHub read-only: $GITHUB_READONLY (0=writes enabled). Phone approval is disabled by default; root is disabled; authentication is required."
      exit 0
    fi
  fi
  sleep 1
done
echo "Zmux did not become healthy. Recent log:"
tail -n 50 "$LOG" 2>/dev/null || true
exit 1
START
# Keep the generated launcher aligned with the selected runtime path.
sed -i "s|\$HOME/.local/share/zmux|$RUNTIME|g" "$STARTER"

cat > "$STOPPER" <<'STOP'
#!/data/data/com.termux/files/usr/bin/bash
set -u
RUNTIME="$HOME/.local/share/zmux"
SERVER="$RUNTIME/server.py"
PIDFILE="$RUNTIME/server.pid"
if [[ -f "$PIDFILE" ]]; then
  pid="$(cat "$PIDFILE" 2>/dev/null || true)"
  if [[ "$pid" =~ ^[0-9]+$ ]] && kill -0 "$pid" 2>/dev/null; then
    args="$(ps -p "$pid" -o args= 2>/dev/null || true)"
    if [[ "$args" == *"$SERVER"* ]]; then
      kill "$pid" 2>/dev/null && echo "Stopped Zmux (pid $pid)."
    else
      echo "PID file did not match the Zmux server; leaving process untouched."
    fi
  fi
  rm -f "$PIDFILE"
else
  echo "No Zmux PID file found."
fi
STOP
sed -i "s|\$HOME/.local/share/zmux|$RUNTIME|g" "$STOPPER"
chmod 700 "$STARTER" "$STOPPER"

cat > "$TUNNEL_STARTER" <<'ZROKSTART'
#!/data/data/com.termux/files/usr/bin/bash
set -Eeuo pipefail
RUNTIME="$HOME/.local/share/zmux"
CONFIG="$RUNTIME/config.env"
PIDFILE="$RUNTIME/zrok-share.pid"
LOG="$RUNTIME/zrok-share.log"
[[ -f "$CONFIG" ]] || { echo "Zmux config not found: $CONFIG"; exit 1; }
config_value() { sed -n "s/^$1=//p" "$CONFIG" | tail -n 1; }
ENABLED="$(config_value ZMUX_ZROK_ENABLED)"
NAME="$(config_value ZMUX_ZROK_NAME)"
PORT="$(config_value PHONE_MCP_PORT)"
ENABLED="${ENABLED:-0}"
PORT="${PORT:-8002}"
[[ "$ENABLED" == 1 ]] || { echo "zrok integration is disabled; configure it with setup.sh --enable-zrok --zrok-name NAME."; exit 1; }
[[ "$NAME" =~ ^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$ ]] || { echo "Invalid or missing ZMUX_ZROK_NAME."; exit 1; }
command -v zrok2 >/dev/null 2>&1 || { echo "zrok2 is not installed."; exit 1; }
curl -fsS --max-time 4 "http://127.0.0.1:$PORT/health" -o /dev/null || { echo "Zmux is not healthy on 127.0.0.1:$PORT; start Zmux first."; exit 1; }
if [[ -f "$PIDFILE" ]]; then
  oldpid="$(cat "$PIDFILE" 2>/dev/null || true)"
  if [[ "$oldpid" =~ ^[0-9]+$ ]] && kill -0 "$oldpid" 2>/dev/null; then
    args="$(ps -p "$oldpid" -o args= 2>/dev/null || true)"
    if [[ "$args" == *"zrok2 share public"* && "$args" == *"127.0.0.1:$PORT"* ]]; then echo "Managed zrok share already running (pid $oldpid)."; exit 0; fi
  fi
  rm -f "$PIDFILE"
fi
TARGET="http://127.0.0.1:$PORT"
URL="https://$NAME.shares.zrok.io"
nohup zrok2 share public "$TARGET" --headless --force-local --name-selection "public:$NAME" >> "$LOG" 2>&1 </dev/null &
pid=$!
printf '%s\n' "$pid" > "$PIDFILE"
chmod 600 "$PIDFILE"
for _ in {1..30}; do
  if ! kill -0 "$pid" 2>/dev/null; then
    rm -f "$PIDFILE"
    echo "zrok2 share exited unexpectedly. Recent log:"
    tail -n 40 "$LOG" 2>/dev/null || true
    exit 1
  fi
  if curl -fsS --max-time 3 "$URL/health" -o "$RUNTIME/zrok-health.json" 2>/dev/null &&
     python3 - "$RUNTIME/zrok-health.json" <<'PYHEALTH'
import json,sys
try:
    d=json.load(open(sys.argv[1], encoding="utf-8"))
    raise SystemExit(0 if d.get("server",{}).get("name") == "zmux" and d.get("ok") else 1)
except Exception:
    raise SystemExit(1)
PYHEALTH
  then
    echo "zrok tunnel verified: $URL"
    echo "MCP endpoint: $URL/mcp?token=<your-private-token>"
    echo "Keep the complete tokenized URL secret."
    exit 0
  fi
  sleep 1
done
echo "zrok2 process is running (pid $pid), but public /health verification timed out."
echo "Expected URL: $URL"
echo "Check logs: $LOG"
exit 1
ZROKSTART
sed -i "s|\$HOME/.local/share/zmux|$RUNTIME|g" "$TUNNEL_STARTER"

cat > "$TUNNEL_STOPPER" <<'ZROKSTOP'
#!/data/data/com.termux/files/usr/bin/bash
set -u
RUNTIME="$HOME/.local/share/zmux"
PIDFILE="$RUNTIME/zrok-share.pid"
if [[ ! -f "$PIDFILE" ]]; then echo "No managed zrok share PID file."; exit 0; fi
pid="$(cat "$PIDFILE" 2>/dev/null || true)"
if [[ "$pid" =~ ^[0-9]+$ ]] && kill -0 "$pid" 2>/dev/null; then
  args="$(ps -p "$pid" -o args= 2>/dev/null || true)"
  if [[ "$args" == *"zrok2 share public"* ]]; then
    kill "$pid" 2>/dev/null || true
    for _ in {1..10}; do kill -0 "$pid" 2>/dev/null || break; sleep 0.5; done
    if kill -0 "$pid" 2>/dev/null; then echo "zrok2 is still stopping (pid $pid)."; exit 1; fi
    echo "Stopped managed zrok share (pid $pid)."
  else
    echo "PID does not match a zrok2 public share; leaving process untouched."
    exit 1
  fi
fi
rm -f "$PIDFILE"
ZROKSTOP
sed -i "s|\$HOME/.local/share/zmux|$RUNTIME|g" "$TUNNEL_STOPPER"
chmod 700 "$TUNNEL_STARTER" "$TUNNEL_STOPPER"

if [[ "$START" == 1 ]]; then
  say "Starting Zmux (local-only, query-token authenticated, Termux-readonly=$READONLY, GitHub-readonly=$GITHUB_READONLY)"
  "$STARTER"
  if [[ "$ZROK_ENABLED" == 1 ]]; then
    say "Starting the configured zrok2 public share"
    "$TUNNEL_STARTER"
  fi
else
  say "Installed without starting (--no-start)"
fi

cat <<INFO

Zmux installation complete.
Runtime : $RUNTIME
Config  : $CONFIG
Token   : $RUNTIME/token (private; never share)
Logs    : $LOG
Start   : $STARTER
Stop    : $STOPPER
Tunnel  : $TUNNEL_STARTER (optional; requires zrok2 and an existing public name)
Stop tunnel: $TUNNEL_STOPPER
Endpoint: http://127.0.0.1:$PORT/mcp?token=<token>

Core stage: Termux shell and filesystem read/write are ready. Android ADB setup is optional and can wait until later. GitHub writes remain separately blocked.
The installer does not modify ~/phone-mcp or enable root. A public zrok2 tunnel is created only when ZMUX_ZROK_ENABLED=1 (or --enable-zrok/--zrok-name is supplied).
INFO
