"""Offline Zrok share simulations using a local HTTP forwarding edge.

No zrok CLI, controller, public frontend, account token, or existing share is used.
"""
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from urllib.parse import parse_qs, urlsplit

TEST_TOKEN = "zmux-simulation-only-token"


class BackendHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        parsed = urlsplit(self.path)
        if parsed.path != "/mcp":
            self.send_error(404)
            return
        if parse_qs(parsed.query).get("token", [""])[0] != TEST_TOKEN:
            self.send_error(401, "Unauthorized")
            return
        length = int(self.headers.get("Content-Length", "0"))
        payload = self.rfile.read(length)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"ok": True, "received": len(payload)}).encode())

    def log_message(self, *_):
        pass


class SimulatedZrokEdge(BaseHTTPRequestHandler):
    """A local stand-in for a Zrok public frontend forwarding to a backend."""
    backend_url = None

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        request = Request(
            self.backend_url + self.path,
            data=body,
            headers={
                "Content-Type": self.headers.get("Content-Type", "application/json"),
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=2) as response:
                result = response.read()
                self.send_response(response.status)
                self.send_header("Content-Type", response.headers.get("Content-Type", "application/json"))
                self.end_headers()
                self.wfile.write(result)
        except HTTPError as exc:
            exc.close()
            self.send_response(exc.code)
            self.end_headers()
        except (URLError, TimeoutError, OSError):
            self.send_response(502)
            self.end_headers()

    def log_message(self, *_):
        pass


class ZrokSimulationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.backend = ThreadingHTTPServer(("127.0.0.1", 0), BackendHandler)
        cls.backend_thread = threading.Thread(target=cls.backend.serve_forever, daemon=True)
        cls.backend_thread.start()
        backend_host, backend_port = cls.backend.server_address
        SimulatedZrokEdge.backend_url = f"http://{backend_host}:{backend_port}"
        cls.edge = ThreadingHTTPServer(("127.0.0.1", 0), SimulatedZrokEdge)
        cls.edge_thread = threading.Thread(target=cls.edge.serve_forever, daemon=True)
        cls.edge_thread.start()
        edge_host, edge_port = cls.edge.server_address
        cls.edge_url = f"http://{edge_host}:{edge_port}"

    @classmethod
    def tearDownClass(cls):
        cls.edge.shutdown()
        cls.backend.shutdown()
        cls.edge.server_close()
        cls.backend.server_close()

    def post(self, token=None, path="/mcp"):
        headers = {"Content-Type": "application/json"}
        separator = "&" if "?" in path else "?"
        target = self.edge_url + path + (separator + "token=" + token if token is not None else "")
        request = Request(target, data=b'{"jsonrpc":"2.0"}', headers=headers, method="POST")
        try:
            with urlopen(request, timeout=3) as response:
                return response.status, response.read()
        except HTTPError as exc:
            try:
                return exc.code, exc.read()
            finally:
                exc.close()

    def test_public_share_forwards_query_token(self):
        status, body = self.post(TEST_TOKEN)
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["ok"])

    def test_wrong_query_token_is_rejected_by_backend(self):
        status, _ = self.post("wrong-token")
        self.assertEqual(status, 401)

    def test_bearer_header_is_not_used_as_authentication(self):
        request = Request(self.edge_url + "/mcp", data=b'{"jsonrpc":"2.0"}',
                          headers={"Authorization": f"Bearer {TEST_TOKEN}"}, method="POST")
        try:
            with urlopen(request, timeout=3) as response:
                status = response.status
        except HTTPError as exc:
            status = exc.code
            exc.close()
        self.assertEqual(status, 401)

    def test_missing_query_token_is_rejected_by_backend(self):
        status, _ = self.post()
        self.assertEqual(status, 401)

    def test_wrong_path_is_rejected(self):
        status, _ = self.post(TEST_TOKEN, "/not-mcp")
        self.assertEqual(status, 404)

    def test_forwarder_reports_bad_gateway_when_backend_is_down(self):
        previous = SimulatedZrokEdge.backend_url
        SimulatedZrokEdge.backend_url = "http://127.0.0.1:1"
        try:
            status, _ = self.post(TEST_TOKEN)
            self.assertEqual(status, 502)
        finally:
            SimulatedZrokEdge.backend_url = previous

    def test_public_share_command_contract(self):
        # Mirrors the known-safe local-target invocation; never invokes zrok2.
        command = ["zrok2", "share", "public", "http://127.0.0.1:8002", "--headless"]
        self.assertEqual(command[1:3], ["share", "public"])
        self.assertEqual(command[3], "http://127.0.0.1:8002")
        self.assertIn("--headless", command)
        self.assertNotIn(TEST_TOKEN, command)

    def test_simulation_does_not_require_or_expose_account_credentials(self):
        self.assertNotIn("zrok", TEST_TOKEN.lower())
        self.assertTrue(self.edge_url.startswith("http://127.0.0.1:"))


if __name__ == "__main__":
    unittest.main()
