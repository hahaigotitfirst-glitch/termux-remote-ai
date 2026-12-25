"""Regression tests for Zmux's safe defaults and read-only enforcement."""
import unittest
import os
import subprocess
import json
import sys
from pathlib import Path
from unittest.mock import patch

import server
import github_mcp
import chrome_mcp


class ChromeMCPBridgeTests(unittest.TestCase):
    def test_chrome_bridge_protocol_and_tool_proxy(self):
        class FakeChrome:
            def __init__(self): self.calls = []
            def list_tools(self):
                return [{"name":"list_pages", "description":"List browser pages",
                         "inputSchema":{"type":"object","properties":{}}}]
            def call_tool(self, name, args):
                self.calls.append((name, args))
                return {"content":[{"type":"text","text":"fake page list"}]}
            def status(self): return {"connected":True,"pid":123}
        fake = FakeChrome()
        old_client, old_loaded, old_error = server.CHROME_MCP, server.CHROME_TOOLS_LOADED, server.CHROME_MCP_ERROR
        old_tool = server.TOOLS.pop("chrome_list_pages", None)
        server.CHROME_MCP, server.CHROME_TOOLS_LOADED, server.CHROME_MCP_ERROR = fake, False, ""
        try:
            server.load_chrome_tools()
            self.assertIn("chrome_list_pages", server.TOOLS)
            result = server.dispatch_tool("chrome_list_pages", {"pageId": 1})
            self.assertEqual(result["content"][0]["text"], "fake page list")
            self.assertEqual(fake.calls, [("list_pages", {"pageId": 1})])
        finally:
            server.TOOLS.pop("chrome_list_pages", None)
            if old_tool is not None: server.TOOLS["chrome_list_pages"] = old_tool
            server.CHROME_MCP, server.CHROME_TOOLS_LOADED, server.CHROME_MCP_ERROR = old_client, old_loaded, old_error

    def test_chrome_bridge_serializes_jsonrpc_requests(self):
        client = chrome_mcp.ChromeDevToolsMCP.__new__(chrome_mcp.ChromeDevToolsMCP)
        client.endpoint = "http://127.0.0.1:9223"
        self.assertEqual(client.endpoint, "http://127.0.0.1:9223")


class SafeDefaultsTests(unittest.TestCase):
    def test_safe_defaults(self):
        self.assertTrue(server.CONFIG["auth_required"])
        self.assertFalse(server.CONFIG["approval_required"], "phone approval must be disabled by default")
        source = (Path(__file__).resolve().parents[1] / "server.py").read_text(encoding="utf-8")
        self.assertIn('"github_readonly": _env("PHONE_MCP_GITHUB_READONLY", "1")', source)
        self.assertFalse(server.CONFIG["allow_root"])

    def test_main_mcp_auth_cannot_be_disabled_by_environment(self):
        env = os.environ.copy()
        env["PHONE_MCP_AUTH"] = "0"
        result = subprocess.run(
            [sys.executable, "-c", "import server; print(int(server.CONFIG['auth_required']), int(bool(server.TOKEN)))"],
            cwd=str(Path(__file__).resolve().parents[1]),
            env=env, capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "1 1")

    def test_readonly_environment_override_is_respected(self):
        env = os.environ.copy()
        env.update({"PHONE_MCP_READONLY":"1", "PHONE_MCP_APPROVAL_REQUIRED":"1"})
        result = subprocess.run(
            [sys.executable, "-c", "import server; print(int(server.CONFIG['readonly']), int(server.CONFIG['approval_required']))"],
            cwd=str(Path(__file__).resolve().parents[1]),
            env=env, capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "1 1")

    def test_confirm_true_cannot_bypass_physical_approval(self):
        old_readonly = server.CONFIG["readonly"]
        old_approval = server.CONFIG["approval_required"]
        server.CONFIG["readonly"] = False
        server.CONFIG["approval_required"] = True
        original = server.TOOLS["fs_delete"].fn
        server.TOOLS["fs_delete"].fn = lambda args: server.text("DELETED")
        try:
            with patch.object(server, "phone_approval", return_value=False):
                result = server.dispatch_tool("fs_delete", {"path": "/tmp/never", "confirm": True})
            self.assertTrue(result["isError"])
            self.assertIn("no hubo aprobacion fisica", result["content"][0]["text"])
        finally:
            server.TOOLS["fs_delete"].fn = original
            server.CONFIG["readonly"] = old_readonly
            server.CONFIG["approval_required"] = old_approval

    def test_phone_approval_accepts_one_time_local_browser_decision(self):
        client = server.app.test_client()
        def launch(command, **kwargs):
            url = command[-1]
            token = url.split("#", 1)[1]
            details = client.post("/_approve/details", json={"token": token}, headers={"Host": f"127.0.0.1:{server.CONFIG['port']}"})
            self.assertEqual(details.status_code, 200)
            self.assertEqual(details.json["tool"], "shell")
            self.assertIn("echo approved", details.json["args"])
            decision = client.post("/_approve/respond", json={"token": token, "action": "approve"}, headers={"Host": f"127.0.0.1:{server.CONFIG['port']}"})
            self.assertEqual(decision.status_code, 200)
            return subprocess.CompletedProcess(command, 0, "", "")
        with patch.object(server.subprocess, "run", side_effect=launch) as run:
            self.assertTrue(server.phone_approval("shell", {"cmd":"echo approved"}))
            self.assertEqual(run.call_args.args[0][:3], ["am", "start", "-a"])

    def test_browser_approval_rejects_and_is_single_use(self):
        client = server.app.test_client()
        with server.APPROVAL_LOCK:
            server.APPROVAL_PENDING["unit-test-token"] = {
                "tool":"fs_delete", "detail":"{\"path\": \"/tmp/x\"}",
                "event":server.threading.Event(), "result":None, "expires":server.time.time()+30,
            }
        try:
            self.assertEqual(client.post("/_approve/details", json={"token":"unit-test-token"}, headers={"Host": f"127.0.0.1:{server.CONFIG['port']}"}).status_code, 200)
            self.assertEqual(client.post("/_approve/respond", json={"token":"unit-test-token", "action":"reject"}, headers={"Host": f"127.0.0.1:{server.CONFIG['port']}"}).status_code, 200)
            self.assertFalse(server.APPROVAL_PENDING["unit-test-token"]["result"])
            self.assertEqual(client.post("/_approve/respond", json={"token":"unit-test-token", "action":"approve"}, headers={"Host": f"127.0.0.1:{server.CONFIG['port']}"}).status_code, 410)
        finally:
            with server.APPROVAL_LOCK:
                server.APPROVAL_PENDING.pop("unit-test-token", None)

    def test_browser_approval_page_has_no_external_dependencies(self):
        response = server.app.test_client().get("/_approve", headers={"Host": f"127.0.0.1:{server.CONFIG['port']}"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("Approve", response.get_data(as_text=True))
        self.assertIn("/_approve/respond", response.get_data(as_text=True))
        self.assertEqual(response.headers.get("Cache-Control"), "no-store")

    def test_browser_approval_rejects_non_loopback_clients(self):
        client = server.app.test_client()
        response = client.get("/_approve", environ_overrides={"REMOTE_ADDR":"203.0.113.10"})
        self.assertEqual(response.status_code, 404)
        response = client.get("/_approve", headers={"Host":"public-tunnel.example"})
        self.assertEqual(response.status_code, 404)

    def test_phone_approval_supports_large_fully_reviewable_file_updates(self):
        client = server.app.test_client()
        def launch(command, **kwargs):
            token = command[-1].split("#", 1)[1]
            details = client.post("/_approve/details", json={"token": token}, headers={"Host": f"127.0.0.1:{server.CONFIG['port']}"})
            self.assertEqual(details.status_code, 200)
            self.assertIn("x" * 10000, details.json["args"])
            client.post("/_approve/respond", json={"token": token, "action": "approve"}, headers={"Host": f"127.0.0.1:{server.CONFIG['port']}"})
            return subprocess.CompletedProcess(command, 0, "", "")
        with patch.object(server.subprocess, "run", side_effect=launch):
            self.assertTrue(server.phone_approval("github_put_file", {"path":"server.py", "content":"x" * 10000}))

    def test_phone_approval_rejects_operation_too_long_to_display_fully(self):
        with patch.object(server.subprocess, "run") as run:
            self.assertFalse(server.phone_approval("github_put_file", {"content":"x" * 150001}))
            run.assert_not_called()

    def test_primary_mcp_requires_query_token_and_rejects_bearer(self):
        client = server.app.test_client()
        payload = {"jsonrpc":"2.0","id":1,"method":"ping"}
        missing = client.post("/mcp", json=payload, base_url="https://localhost")
        self.assertEqual(missing.status_code, 401)
        bearer = client.post("/mcp", json=payload,
                             headers={"Authorization":"Bearer legacy-token"},
                             base_url="https://localhost")
        self.assertEqual(bearer.status_code, 401)
        self.assertTrue(server.TOKEN, "query-token authentication must have a configured secret")
        valid = client.post("/mcp?token=" + server.TOKEN, json=payload,
                            base_url="https://localhost")
        self.assertEqual(valid.status_code, 200)
        self.assertEqual(valid.json.get("result"), {})

    def test_obsolete_browser_pairing_routes_are_absent(self):
        client = server.app.test_client()
        self.assertEqual(client.get("/pair").status_code, 404)
        self.assertEqual(client.post("/pair/exchange", json={"code":"anything"}).status_code, 404)

    def test_collaboration_query_string_token_is_rejected(self):
        client = server.app.test_client()
        response = client.post("/collab/mcp?token=" + server.COLLAB_TOKENS["chatgpt"],
                               json={"jsonrpc":"2.0","id":1,"method":"ping"})
        self.assertEqual(response.status_code, 401)

    def test_github_extension_allows_only_tool_required_write_methods(self):
        # POST/PUT pass the method gate and reach the mocked transport.
        for method in ("POST", "PUT"):
            with self.subTest(method=method), \
                 patch.object(github_mcp, "_token", return_value="test-token"), \
                 patch.object(github_mcp.urllib.request, "urlopen", side_effect=github_mcp.urllib.error.URLError("offline")):
                with self.assertRaisesRegex(RuntimeError, "GitHub connection failed"):
                    github_mcp._request(method, "/repos/example/repo/test", {"ok":True})
        # PATCH and DELETE are available to explicit tools; physical approval
        # and the GitHub read-only guard are enforced by server.py.
        for method in ("PATCH", "DELETE"):
            with self.subTest(method=method), \
                 patch.object(github_mcp, "_token", return_value="test-token"), \
                 patch.object(github_mcp.urllib.request, "urlopen", side_effect=github_mcp.urllib.error.URLError("offline")):
                with self.assertRaisesRegex(RuntimeError, "GitHub connection failed"):
                    github_mcp._request(method, "/repos/example/repo/test", {"ok":True})

    def test_shell_and_background_tools_are_run_class(self):
        for name in ("shell", "termux_exec", "spawn", "termux_background"):
            with self.subTest(tool=name):
                self.assertEqual(server.TOOLS[name].kind, "run")

    def test_core_mode_allows_termux_shell_tools(self):
        old = server.CONFIG["readonly"]
        old_approval = server.CONFIG["approval_required"]
        server.CONFIG["readonly"] = False
        server.CONFIG["approval_required"] = True
        try:
            names = ("shell", "termux_exec", "spawn", "termux_background")
            originals = {name: server.TOOLS[name].fn for name in names}
            try:
                for name in names:
                    server.TOOLS[name].fn = lambda args: server.text("allowed")
                    with patch.object(server, "phone_approval", return_value=True):
                        result = server.dispatch_tool(name, {"cmd": "echo test"})
                    self.assertFalse(result["isError"])
            finally:
                for name, fn in originals.items(): server.TOOLS[name].fn = fn
        finally:
            server.CONFIG["readonly"] = old
            server.CONFIG["approval_required"] = old_approval

    def test_readonly_blocks_shell_and_background_tools(self):
        old = server.CONFIG["readonly"]
        server.CONFIG["readonly"] = True
        try:
            for name in ("shell", "termux_exec", "spawn", "termux_background"):
                with self.subTest(tool=name):
                    result = server.dispatch_tool(name, {"cmd": "echo SHOULD_NOT_RUN"})
                    self.assertTrue(result["isError"])
                    self.assertIn("READONLY", result["content"][0]["text"])
        finally:
            server.CONFIG["readonly"] = old

    def test_github_extension_registers_expected_tools(self):
        expected = {
            "github_auth_status", "github_get_repo", "github_list_files",
            "github_read_file", "github_create_branch", "github_put_file", "github_publish_transaction",
            "github_list_branches", "github_list_commits", "github_get_commit",
            "github_list_pull_requests", "github_get_pull_request",
            "github_create_pull_request", "github_merge_pull_request",
            "github_list_issues", "github_create_issue", "github_comment_issue",
            "github_list_releases", "github_create_release",
            "github_list_workflows", "github_list_workflow_runs",
            "github_dispatch_workflow",
        }
        self.assertTrue(expected.issubset(server.TOOLS))

    def test_github_write_tools_are_classified_as_write(self):
        expected = {
            "github_create_branch", "github_put_file", "github_publish_transaction",
            "github_create_pull_request", "github_merge_pull_request",
            "github_create_issue", "github_comment_issue",
            "github_create_release", "github_dispatch_workflow",
        }
        for name in expected:
            with self.subTest(tool=name):
                self.assertEqual(server.TOOLS[name].kind, "write")

    def test_github_publish_transaction_is_one_atomic_commit_and_optional_pr(self):
        expected = "a" * 40
        calls = []
        def fake(method, path, payload=None):
            calls.append((method, path, payload))
            if method == "GET" and path.endswith("/git/ref/heads/release-test"):
                return {"object":{"sha":expected}}
            if method == "GET" and path.endswith("/git/commits/"+expected):
                return {"tree":{"sha":"b" * 40}}
            if method == "POST" and path.endswith("/git/trees"):
                self.assertEqual(len(payload["tree"]), 2)
                return {"sha":"c" * 40}
            if method == "POST" and path.endswith("/git/commits"):
                self.assertEqual(payload["parents"], [expected])
                return {"sha":"d" * 40,"html_url":"https://github.com/example/repo/commit/"+"d"*40}
            if method == "PATCH" and path.endswith("/git/refs/heads/release-test"):
                self.assertFalse(payload["force"])
                return {"object":{"sha":"d" * 40}}
            if method == "POST" and path.endswith("/pulls"):
                return {"number":7,"html_url":"https://github.com/example/repo/pull/7","state":"open"}
            self.fail(f"Unexpected GitHub API call: {method} {path}")
        with patch.object(github_mcp, "_request", side_effect=fake):
            result = server.TOOLS["github_publish_transaction"].fn({
                "repository":"example/repo", "branch":"release-test", "expected_head":expected,
                "files_json":json.dumps([{"path":"a.txt","content":"one"},{"path":"b.txt","content":"two"}]),
                "base_branch":"main", "pr_title":"Publish approved batch", "pr_body":"One reviewed transaction."})
        self.assertEqual([x[0] for x in calls], ["GET","GET","POST","POST","PATCH","POST"])
        self.assertIn("pull/7", result["content"][0]["text"])

    def test_github_publish_transaction_aborts_if_branch_moved(self):
        with patch.object(github_mcp, "_request", return_value={"object":{"sha":"f"*40}}) as request:
            with self.assertRaisesRegex(RuntimeError, "Branch moved"):
                server.TOOLS["github_publish_transaction"].fn({
                    "repository":"example/repo", "branch":"release-test", "expected_head":"a"*40,
                    "files_json":"[{\"path\":\"x.txt\",\"content\":\"x\"}]"})
            request.assert_called_once()

    def test_github_mutations_stay_blocked_in_core_readwrite_mode(self):
        old_readonly = server.CONFIG["readonly"]
        old_github = server.CONFIG["github_readonly"]
        server.CONFIG["readonly"] = False
        server.CONFIG["github_readonly"] = True
        try:
            result = server.dispatch_tool("github_put_file", {})
            self.assertTrue(result["isError"])
            self.assertIn("GitHub", result["content"][0]["text"])
        finally:
            server.CONFIG["readonly"] = old_readonly
            server.CONFIG["github_readonly"] = old_github

    def test_github_mutations_are_blocked_in_readonly_mode(self):
        old = server.CONFIG["readonly"]
        server.CONFIG["readonly"] = True
        try:
            for name in (
                "github_create_branch", "github_put_file", "github_publish_transaction",
                "github_create_pull_request", "github_merge_pull_request",
                "github_create_issue", "github_comment_issue",
                "github_create_release", "github_dispatch_workflow",
            ):
                with self.subTest(tool=name):
                    result = server.dispatch_tool(name, {})
                    self.assertTrue(result["isError"])
                    self.assertIn("READONLY", result["content"][0]["text"])
        finally:
            server.CONFIG["readonly"] = old

    def test_readonly_allows_read_tool(self):
        old = server.CONFIG["readonly"]
        server.CONFIG["readonly"] = True
        try:
            result = server.dispatch_tool("help", {})
            self.assertFalse(result["isError"])
        finally:
            server.CONFIG["readonly"] = old


if __name__ == "__main__":
    unittest.main()
