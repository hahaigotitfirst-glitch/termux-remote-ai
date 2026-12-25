import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from intelligence_mcp import search_tools, recovery_plan, register


class IntelligenceTests(unittest.TestCase):
    def setUp(self):
        self.tools = {
            "screenshot": SimpleNamespace(desc="Capture current phone screen as PNG", schema={"type":"object"}, kind="read", destructive=False),
            "ui_tap": SimpleNamespace(desc="Tap a screen coordinate", schema={"type":"object"}, kind="write", destructive=True),
            "battery": SimpleNamespace(desc="Read battery status", schema={"type":"object"}, kind="read", destructive=False),
            "zmux_search": SimpleNamespace(desc="meta", schema={}, kind="read", destructive=False),
        }

    def test_search_ranks_screen_capture(self):
        rows = search_tools(self.tools, "take a picture of the screen", 5)
        self.assertEqual(rows[0]["name"], "screenshot")

    def test_search_excludes_meta_tools(self):
        self.assertNotIn("zmux_search", [x["name"] for x in search_tools(self.tools, "meta", 10)])

    def test_recovery_timeout_prevents_blind_retry(self):
        plan = recovery_plan("operation timed out", "ui_tap")
        self.assertEqual(plan["category"], "timeout_or_unknown_completion")
        self.assertFalse(plan["automatic_retry"])

    def test_recovery_connection_preserves_auth(self):
        plan = recovery_plan("connection refused")
        self.assertIn("Preserve the current pairing/auth configuration", " ".join(plan["steps"]))

    def test_registered_runner_uses_original_dispatch(self):
        calls = []
        registered = {}
        def decorator(name, desc, params=None, kind="read", destructive=False):
            def wrap(fn):
                registered[name] = fn
                return fn
            return wrap
        def dispatch(name, args):
            calls.append((name, args))
            return {"content":[{"type":"text","text":"ok"}],"isError":False}
        with tempfile.TemporaryDirectory() as td:
            register(decorator, lambda s: {"content":[{"type":"text","text":s}]},
                     self.tools, dispatch, td, {"readonly":False, "approval_required":False})
            result = registered["zmux_run"]({"name":"ui_tap","arguments_json":'{"x":12}'})
            self.assertFalse(result["isError"])
            self.assertEqual(calls, [("ui_tap", {"x":12})])
            self.assertTrue((Path(td)/"state"/"intelligence.jsonl").exists())

    def test_runner_blocks_meta_recursion(self):
        registered = {}
        def decorator(name, desc, params=None, kind="read", destructive=False):
            def wrap(fn):
                registered[name] = fn
                return fn
            return wrap
        with tempfile.TemporaryDirectory() as td:
            register(decorator, lambda s: {"content":[{"type":"text","text":s}]},
                     self.tools, lambda n,a: {}, td, {"readonly":False})
            result = registered["zmux_run"]({"name":"zmux_run","arguments_json":"{}"})
            self.assertTrue(result["isError"])


if __name__ == "__main__":
    unittest.main()
