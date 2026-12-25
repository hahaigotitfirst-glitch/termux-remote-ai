"""Persistent stdio client for the official Chrome DevTools MCP server."""
import json
import os
import queue
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path


class ChromeDevToolsMCP:
    def __init__(self, endpoint="http://127.0.0.1:9223", log_path=None,
                 package="chrome-devtools-mcp@1.17.0", timeout=45):
        self.endpoint = endpoint
        self.package = package
        self.timeout = timeout
        self.log_path = Path(log_path or (Path.home() / ".local/share/zmux/logs/chrome-devtools-mcp.log"))
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.proc = None
        self.responses = queue.Queue()
        self.lock = threading.RLock()
        self.next_id = 1
        self.tools = []
        self.initialized = False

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
        npm = shutil.which("npx")
        if not npm:
            raise RuntimeError("npx is unavailable; install Node.js/npm in Termux")
        env = os.environ.copy()
        env["CHROME_DEVTOOLS_MCP_NO_USAGE_STATISTICS"] = "1"
        env["CI"] = "1"
        log = self.log_path.open("a", encoding="utf-8")
        self.proc = subprocess.Popen(
            [npm, "--yes", self.package, "--browserUrl", self.endpoint,
             "--no-usage-statistics", "--screenshotFormat=jpeg",
             "--screenshotQuality=65", "--screenshotMaxWidth=1280",
             "--screenshotMaxHeight=1600"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log,
            text=True, bufsize=1, env=env, start_new_session=True,
        )
        self.responses = queue.Queue()
        threading.Thread(target=self._reader, args=(self.proc,), daemon=True,
                         name="zmux-chrome-mcp-reader").start()
        self.initialized = False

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
            raise RuntimeError("Chrome DevTools MCP process disconnected") from exc
        deadline = time.monotonic() + self.timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise RuntimeError(f"Chrome DevTools MCP timed out during {method}")
            try:
                item = self.responses.get(timeout=remaining)
            except queue.Empty as exc:
                raise RuntimeError(f"Chrome DevTools MCP timed out during {method}") from exc
            if item.get("_eof"):
                self._discard()
                raise RuntimeError("Chrome DevTools MCP exited unexpectedly; check its log")
            if item.get("id") == rid:
                if "error" in item:
                    err = item["error"]
                    raise RuntimeError(err.get("message", str(err)))
                return item.get("result", {})

    def _discard(self):
        proc, self.proc = self.proc, None
        self.initialized = False
        if proc is not None and proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except (ProcessLookupError, PermissionError, OSError):
                proc.terminate()

    def _initialize(self):
        if self.initialized:
            return
        self._request("initialize", {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "zmux", "version": "1.0"},
        })
        # Notifications do not receive a response.
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0",
            "method": "notifications/initialized"}) + "\n")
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
                "endpoint": self.endpoint,
                "pid": proc.pid if proc is not None and proc.poll() is None else None,
                "discovered_tools": len(self.tools), "log": str(self.log_path)}

    def close(self):
        with self.lock:
            self._discard()
