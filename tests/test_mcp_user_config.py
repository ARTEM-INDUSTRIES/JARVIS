import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from jarvis_mcp import ensure_mcp_config, mcp_config_path


class PerUserMCPConfigTests(unittest.TestCase):
    def test_linux_uses_xdg_config_home_and_separate_filename(self):
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": "/tmp/jarvis-test-config"}, clear=True):
            with patch("jarvis_mcp.sys.platform", "linux"):
                self.assertEqual(mcp_config_path(), Path("/tmp/jarvis-test-config/jarvis/mcp.yaml"))

    def test_windows_uses_appdata_and_separate_filename(self):
        with patch.dict(os.environ, {"APPDATA": "C:/Users/test/AppData/Roaming"}, clear=True):
            with patch("jarvis_mcp.sys.platform", "win32"):
                self.assertEqual(mcp_config_path(), Path("C:/Users/test/AppData/Roaming/Jarvis/mcp.yaml"))

    def test_macos_uses_application_support(self):
        with patch.dict(os.environ, {}, clear=True):
            with patch("jarvis_mcp.sys.platform", "darwin"):
                self.assertEqual(
                    mcp_config_path(),
                    Path.home() / "Library" / "Application Support" / "Jarvis" / "mcp.yaml",
                )

    def test_legacy_app_config_variable_cannot_redirect_mcp_storage(self):
        with patch.dict(os.environ, {"JARVIS_CONFIG": "/repo/config.yaml"}, clear=True):
            with patch("jarvis_mcp.sys.platform", "linux"):
                self.assertEqual(
                    mcp_config_path(),
                    Path.home() / ".config" / "jarvis" / "mcp.yaml",
                )

    def test_only_mcp_specific_environment_variable_overrides_path(self):
        with patch.dict(os.environ, {
            "JARVIS_CONFIG": "/repo/config.yaml",
            "JARVIS_MCP_CONFIG": "/tmp/private/mcp.yaml",
        }, clear=True):
            self.assertEqual(mcp_config_path(), Path("/tmp/private/mcp.yaml"))

    def test_first_run_creates_private_empty_mcp_file(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "mcp.yaml"
            with patch("jarvis_mcp.mcp_config_path", return_value=target):
                result = ensure_mcp_config()
            self.assertEqual(result, target)
            self.assertEqual(target.read_text(encoding="utf-8"), "servers: {}\n")
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)

    def test_existing_mcp_file_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "mcp.yaml"
            target.write_text("servers:\n  personal: {enabled: false}\n", encoding="utf-8")
            with patch("jarvis_mcp.mcp_config_path", return_value=target):
                self.assertEqual(ensure_mcp_config(), target)
            self.assertIn("personal", target.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
