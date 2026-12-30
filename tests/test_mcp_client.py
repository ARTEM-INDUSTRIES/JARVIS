import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from jarvis_mcp.config import MCPConfigError, load_server_configs
from jarvis_mcp.client import MCPManager


class MCPConfigTests(unittest.TestCase):
    def _load(self, text):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "config.yaml"
        path.write_text(text, encoding="utf-8")
        return load_server_configs(path)

    def test_empty_config_has_no_servers(self):
        self.assertEqual(self._load("mcp:\n  servers: {}\n"), {})

    def test_standalone_mcp_yaml_is_supported(self):
        configs = self._load(
            "servers:\\n  github:\\n    transport: streamable_http\\n"
            "    enabled: false\\n    url: https://example.com/mcp\\n"
        )
        self.assertIn("github", configs)
        self.assertFalse(configs["github"].enabled)

    def test_stdio_is_disabled_by_default(self):
        configs = self._load(
            "mcp:\n  servers:\n    local:\n      transport: stdio\n      command: npx\n"
        )
        self.assertFalse(configs["local"].enabled)

    def test_stdio_args_and_env_are_parsed(self):
        with patch.dict(os.environ, {"MCP_TEST_TOKEN": "secret-value"}):
            configs = self._load(
                "mcp:\n  servers:\n    local:\n      transport: stdio\n"
                "      command: npx\n      args: [server-package]\n"
                "      env:\n        TOKEN: \"$" + "{MCP_TEST_TOKEN}\"\n"
            )
        self.assertEqual(configs["local"].args, ("server-package",))
        self.assertEqual(configs["local"].env["TOKEN"], "secret-value")

    def test_missing_env_variable_is_rejected(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(MCPConfigError):
                self._load(
                    "mcp:\n  servers:\n    local:\n      transport: stdio\n"
                    "      command: npx\n      env:\n        TOKEN: \"$" + "{MCP_MISSING_TOKEN}\"\n"
                )

    def test_remote_plain_http_requires_explicit_opt_in(self):
        with self.assertRaises(MCPConfigError):
            self._load(
                "mcp:\n  servers:\n    remote:\n      transport: streamable_http\n"
                "      url: http://example.com/mcp\n"
            )

    def test_local_http_is_allowed(self):
        configs = self._load(
            "mcp:\n  servers:\n    local:\n      transport: streamable_http\n"
            "      url: http://127.0.0.1:8000/mcp\n"
        )
        self.assertEqual(configs["local"].url, "http://127.0.0.1:8000/mcp")

    def test_remote_https_is_allowed(self):
        configs = self._load(
            "mcp:\n  servers:\n    remote:\n      transport: streamable_http\n"
            "      url: https://example.com/mcp\n"
        )
        self.assertEqual(configs["remote"].transport, "streamable_http")

    def test_tool_alias_is_stable_and_bounded(self):
        first = MCPManager.tool_alias("my-server", "read file")
        self.assertEqual(first, MCPManager.tool_alias("my-server", "read file"))
        self.assertLessEqual(len(first), 64)
        self.assertTrue(first.startswith("mcp__"))


if __name__ == "__main__":
    unittest.main()
