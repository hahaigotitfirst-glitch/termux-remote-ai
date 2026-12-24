"""Regression tests for Zmux's safe defaults and read-only enforcement."""
import unittest

import server


class SafeDefaultsTests(unittest.TestCase):
    def test_safe_defaults(self):
        self.assertTrue(server.CONFIG["auth_required"])
        self.assertTrue(server.CONFIG["readonly"])
        self.assertFalse(server.CONFIG["allow_root"])

    def test_shell_and_background_tools_are_run_class(self):
        for name in ("shell", "termux_exec", "spawn", "termux_background"):
            with self.subTest(tool=name):
                self.assertEqual(server.TOOLS[name].kind, "run")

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
            "github_read_file", "github_create_branch", "github_put_file",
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
            "github_create_branch", "github_put_file",
            "github_create_pull_request", "github_merge_pull_request",
            "github_create_issue", "github_comment_issue",
            "github_create_release", "github_dispatch_workflow",
        }
        for name in expected:
            with self.subTest(tool=name):
                self.assertEqual(server.TOOLS[name].kind, "write")

    def test_github_mutations_are_blocked_in_readonly_mode(self):
        old = server.CONFIG["readonly"]
        server.CONFIG["readonly"] = True
        try:
            for name in (
                "github_create_branch", "github_put_file",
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
