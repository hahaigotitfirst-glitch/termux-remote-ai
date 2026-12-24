"""Tests for the Termux-MCP patch gate embedded in setup.sh."""
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SETUP = ROOT / "setup.sh"


def patch_gate_source():
    source = SETUP.read_text(encoding="utf-8")
    match = re.search(
        r"""python3 - "\$STAGE/server\.py" "\$STAGE/github_mcp\.py" <<'PYPATCH'[^\n]*\n(.*?)\nPYPATCH""",
        source,
        re.S,
    )
    if not match:
        raise AssertionError("setup.sh is missing its embedded Termux-MCP patch gate")
    return match.group(1)


class InstallerPatchGateTests(unittest.TestCase):
    def test_current_patched_sources_pass_gate(self):
        result = subprocess.run(
            [sys.executable, "-c", patch_gate_source(), str(ROOT / "server.py"), str(ROOT / "github_mcp.py")],
            capture_output=True, text=True, timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("exact 57-tool Termux-MCP inventory", result.stdout)

    def test_gate_rejects_server_missing_a_required_patch(self):
        source = (ROOT / "server.py").read_text(encoding="utf-8")
        broken = source.replace('@tool("termux_exec",', '@tool("termux_exec_REMOVED",', 1)
        self.assertNotEqual(source, broken, "test fixture did not modify the expected tool")
        with tempfile.TemporaryDirectory() as directory:
            bad_server = Path(directory) / "server.py"
            bad_server.write_text(broken, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-c", patch_gate_source(), str(bad_server), str(ROOT / "github_mcp.py")],
                capture_output=True, text=True, timeout=20,
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("termux_exec", result.stdout)

    def test_gate_rejects_missing_historical_behavior_marker(self):
        source = (ROOT / "server.py").read_text(encoding="utf-8")
        broken = source.replace('["exec-out", "screencap", "-p"]', '["shell", "screencap", "-p"]')
        self.assertNotEqual(source, broken, "test fixture did not modify screenshot capture")
        with tempfile.TemporaryDirectory() as directory:
            bad_server = Path(directory) / "server.py"
            bad_server.write_text(broken, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-c", patch_gate_source(), str(bad_server), str(ROOT / "github_mcp.py")],
                capture_output=True, text=True, timeout=20,
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("binary ADB screenshot capture", result.stdout)


if __name__ == "__main__":
    unittest.main()
