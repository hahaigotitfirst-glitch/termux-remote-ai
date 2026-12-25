import os
import unittest
from unittest.mock import patch
import composio_mcp

class ComposioGatewayTests(unittest.TestCase):
    def test_slug_validation(self):
        self.assertEqual(composio_mcp._slug("roblox_get_user"), "ROBLOX_GET_USER")
        with self.assertRaises(ValueError): composio_mcp._slug("../secret")
    def test_empty_accounts_mapping(self):
        with patch.dict(os.environ, {"COMPOSIO_CONNECTED_ACCOUNTS": "{}"}, clear=False):
            self.assertEqual(composio_mcp._accounts(), {})
    def test_accounts_reject_invalid_json(self):
        with patch.dict(os.environ, {"COMPOSIO_CONNECTED_ACCOUNTS": "not-json"}, clear=False):
            with self.assertRaises(RuntimeError): composio_mcp._accounts()
    def test_readonly_hint_annotations(self):
        self.assertTrue(composio_mcp._readonly_hint({"annotations":{"readOnlyHint":True}}))
        self.assertFalse(composio_mcp._readonly_hint({"slug":"ROBLOX_DELETE_ASSET","tags":["asset"]}))
    def test_readonly_allowlist(self):
        with patch.dict(os.environ, {"COMPOSIO_READONLY_TOOLS":"ROBLOX_GET_USER"}, clear=False):
            self.assertTrue(composio_mcp._readonly_hint({"slug":"ROBLOX_GET_USER"}))
    def test_api_key_required_without_leaking(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "COMPOSIO_API_KEY"): composio_mcp._request("GET", "/tools")
    def test_write_opt_in_required(self):
        spec = {"slug":"ROBLOX_CREATE_PLACE_LUAU_TASK", "toolkit":{"slug":"roblox"}, "version":"latest"}
        with patch.object(composio_mcp, "_tool", return_value=spec), patch.dict(os.environ, {"COMPOSIO_ALLOW_WRITES":"0", "COMPOSIO_CONNECTED_ACCOUNTS":"{}"}, clear=False):
            with self.assertRaisesRegex(RuntimeError, "COMPOSIO_ALLOW_WRITES"): composio_mcp._execute(spec["slug"], {"universe_id":"1"})

if __name__ == "__main__": unittest.main()
