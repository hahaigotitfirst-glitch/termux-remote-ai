"""Tests for the Termux-MCP patch gate embedded in setup.sh."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SETUP = ROOT / "setup.sh"


def patch_gate_source():
    source = SETUP.read_text(encoding="utf-8")
    command = source.find("python3 - ")
    marker = source.find("<<'PYPATCH'", command)
    if command < 0 or marker < 0:
        raise AssertionError("setup.sh is missing its embedded Termux-MCP patch gate")
    start = source.find("\n", marker) + 1
    end = source.find("\nPYPATCH", start)
    if start <= 0 or end < 0:
        raise AssertionError("setup.sh has an incomplete Termux-MCP patch gate")
    return source[start:end]


class InstallerPatchGateTests(unittest.TestCase):
    def _run_gate(self, server_path):
        return subprocess.run(
            [sys.executable, "-c", patch_gate_source(), str(server_path),
             str(ROOT / "github_mcp.py"), str(ROOT / "composio_mcp.py")],
            capture_output=True, text=True, timeout=20,
        )

    def test_current_patched_sources_pass_gate(self):
        result = self._run_gate(ROOT / "server.py")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("exact 57-tool Termux-MCP inventory", result.stdout)

    def test_installer_deploys_composio_gateway_module(self):
        source = SETUP.read_text(encoding="utf-8")
        self.assertIn('"composio_mcp.py"', source)
        self.assertIn('"$STAGE/composio_mcp.py"', source)
        self.assertIn('"$COMPOSIO_MODULE"', source)

    def test_installer_deploys_chrome_mcp_bridge_module(self):
        source = SETUP.read_text(encoding="utf-8")
        self.assertIn('"chrome_mcp.py"', source)
        self.assertIn('"$STAGE/chrome_mcp.py"', source)
        self.assertIn('"$CHROME_MODULE"', source)

    def test_installer_deploys_memory_and_intelligence_integrations(self):
        source = SETUP.read_text(encoding="utf-8")
        self.assertIn('"memory_mcp.py"', source)
        self.assertIn('"intelligence/intelligence_mcp.py"', source)
        self.assertIn('"$STAGE/memory_mcp.py"', source)
        self.assertIn('"$INTELLIGENCE_MODULE"', source)

    def test_gate_rejects_server_missing_a_required_patch(self):
        source = (ROOT / "server.py").read_text(encoding="utf-8")
        broken = source.replace('@tool("termux_exec",', '@tool("termux_exec_REMOVED",', 1)
        self.assertNotEqual(source, broken)
        with tempfile.TemporaryDirectory() as directory:
            bad_server = Path(directory) / "server.py"
            bad_server.write_text(broken, encoding="utf-8")
            result = self._run_gate(bad_server)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("termux_exec", result.stdout)

    def test_gate_rejects_missing_historical_behavior_marker(self):
        source = (ROOT / "server.py").read_text(encoding="utf-8")
        broken = source.replace('["exec-out", "screencap", "-p"]', '["shell", "screencap", "-p"]')
        self.assertNotEqual(source, broken)
        with tempfile.TemporaryDirectory() as directory:
            bad_server = Path(directory) / "server.py"
            bad_server.write_text(broken, encoding="utf-8")
            result = self._run_gate(bad_server)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("binary ADB screenshot capture", result.stdout)


if __name__ == "__main__":
    unittest.main()
