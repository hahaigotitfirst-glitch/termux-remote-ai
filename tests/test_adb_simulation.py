"""Offline ADB pairing/discovery simulations. Never invokes a real adb pair command."""
import subprocess
import unittest
from unittest.mock import patch
from types import SimpleNamespace

import server


def completed(stdout="", returncode=0):
    return SimpleNamespace(stdout=stdout, stderr="", returncode=returncode)


class AdbPairingSimulationTests(unittest.TestCase):
    def simulate_devices(self, listing, expected_count, expected_status):
        """Simulate `adb devices` after a pairing attempt, then exercise adb_run."""
        responses = [completed(listing)]
        if expected_count == 1:
            responses.append(completed("Pixel_Emulator\n"))
        with patch.object(server.subprocess, "run", side_effect=responses) as run:
            output, rc = server.adb_run(["shell", "getprop", "ro.product.model"])
        self.assertEqual(rc == 0, expected_count == 1)
        self.assertEqual(run.call_count, 2 if expected_count == 1 else 1)
        if expected_count == 1:
            self.assertEqual(output, "Pixel_Emulator\n")
            self.assertEqual(run.call_args.args[0][-3:], ["shell", "getprop", "ro.product.model"])
        else:
            self.assertIn(expected_status, output)

    def test_successful_pair_then_authorized_device(self):
        self.simulate_devices("List of devices attached\nemulator-5554\tdevice\n", 1, "")

    def test_wrong_pairing_code_leaves_no_device(self):
        # Pair command would fail; subsequent device list remains empty.
        self.simulate_devices("List of devices attached\n", 0, "encontrados: 0")

    def test_pair_timeout_leaves_no_device(self):
        with patch.object(server.subprocess, "run", side_effect=subprocess.TimeoutExpired(["adb", "pair"], 30)):
            out, rc = server.adb_run(["shell", "getprop"])
        self.assertEqual(rc, 124)
        self.assertIn("timeout", out)

    def test_paired_but_unauthorized_device_is_not_used(self):
        self.simulate_devices("List of devices attached\n192.0.2.10:37123\tunauthorized\n", 0, "encontrados: 0")

    def test_offline_device_is_not_used(self):
        self.simulate_devices("List of devices attached\nemulator-5554\toffline\n", 0, "encontrados: 0")

    def test_multiple_authorized_devices_are_rejected(self):
        self.simulate_devices(
            "List of devices attached\nemulator-5554\tdevice\nemulator-5556\tdevice\n",
            0, "encontrados: 2"
        )

    def test_device_disconnected_between_pair_and_operation(self):
        # The first and only probe sees no connected target; no shell command is issued.
        with patch.object(server.subprocess, "run", return_value=completed("List of devices attached\n")) as run:
            out, rc = server.adb_run(["shell", "wm", "size"])
        self.assertEqual(rc, 1)
        self.assertIn("encontrados: 0", out)
        self.assertEqual(run.call_count, 1)


if __name__ == "__main__":
    unittest.main()
