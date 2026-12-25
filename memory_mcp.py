"""Persistent stdio bridge for the local Termux memory-mcp server."""
import json
import os
import queue
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path


class MemoryMCP:
    def __init__(self, db_path=None, log_path=None, timeout=30):
        root = Path.home() / ".local/share/memory-mcp"
        root.mkdir(parents=True, exist_ok=True)
        self.db_path = str(db_path or root / "memory.db")
        self.log_path = Path(log_path or (Path.home() / ".local/share/zmux/logs/memory-mcp.log"))
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.timeout = timeout
        self.proc = None
        self.responses = queue.Queue()
        self.lock = threading.RLock()
        self.next_id = 1
        self.tools = []
        self.initialized = False
        self._log = None

    def _reader(self, proc):
        try:
            for line in iter(proc.stdout.readline, ""):
                try:
                    item = json.loads(line)
                except Exception:
                    continue
                if isinstance(item, dict) and "id" in item:
                    self.responses.put(item)
        finally:
            self.responses.put({"_eof": True})

    def _start(self):
        if self.proc is not None and self.proc.poll() is None:
            return
        command = shutil.which("memory-mcp")
        if not command:
            raise RuntimeError("memory-mcp CLI is not installed in Termux")
        env = os.environ.copy()
        env["MEMORY_DB_PATH"] = self.db_path
        self._log = self.log_path.open("a", encoding="utf-8")
        self.proc = subprocess.Popen(
            [command], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=self._log, text=True, bufsize=1, env=env,
            start_new_session=True,
        )
        self.responses = queue.Queue()
        threading.Thread(target=self._reader, args=(self.proc,), daemon=True,
                         name="zmux-memory-mcp-reader").start()
        self.initialized = False

    def _discard(self):
        proc, self.proc = self.proc, None
        self.initialized = False
        if proc is not None and proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except (ProcessLookupError, PermissionError, OSError):
                proc.terminate()
        if self._log is not None:
            try:
                self._log.close()
            except OSError:
                pass
            self._log = None

    def _request(self, method, params=None):
        self._start()
        rid = self.next_id
        self.next_id += 1
        payload = {"jsonrpc": "2.0", "id": rid, "method": method,
                   "params": params or {}}
        try:
            self.proc.stdin.write(json.dumps(payload, separators=(",", ":")) + "\n")
            self.proc.stdin.flush()
        except (BrokenPipeError, OSError) as exc:
            self._discard()
            raise RuntimeError("memory-mcp process disconnected") from exc
        deadline = time.monotonic() + self.timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self._discard()
                raise RuntimeError(f"memory-mcp timed out during {method}")
            try:
                item = self.responses.get(timeout=remaining)
            except queue.Empty as exc:
                self._discard()
                raise RuntimeError(f"memory-mcp timed out during {method}") from exc
            if item.get("_eof"):
                self._discard()
                raise RuntimeError("memory-mcp exited unexpectedly; inspect its log")
            if item.get("id") == rid:
                if "error" in item:
                    err = item["error"]
                    raise RuntimeError(err.get("message", str(err)))
                return item.get("result", {})

    def _initialize(self):
        if self.initialized:
            return
        self._request("initialize", {
            "protocolVersion": "2025-11-25", "capabilities": {},
            "clientInfo": {"name": "zmux-memory-bridge", "version": "1.0"},
        })
        self.proc.stdin.write(json.dumps({
            "jsonrpc": "2.0", "method": "notifications/initialized"
        }) + "\n")
        self.proc.stdin.flush()
        self.initialized = True

    def list_tools(self):
        with self.lock:
            self._initialize()
            result = self._request("tools/list")
            self.tools = result.get("tools", [])
            return self.tools

    def call_tool(self, name, arguments):
        with self.lock:
            self._initialize()
            return self._request("tools/call", {
                "name": name, "arguments": arguments or {},
            })

    def status(self):
        proc = self.proc
        return {"connected": bool(proc is not None and proc.poll() is None),
                "pid": proc.pid if proc is not None and proc.poll() is None else None,
                "database": self.db_path, "discovered_tools": len(self.tools),
                "log": str(self.log_path)}

    def close(self):
        with self.lock:
            self._discard()
