import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from jarvis_mcp import ensure_user_mcp_config, user_mcp_config_path

TEMPLATE = b"# Personal MCP config\nmcp:\n  servers: {}\n"


class PerUserMCPConfigTests(unittest.TestCase):
    def test_linux_uses_xdg_config_home(self):
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": "/tmp/jarvis-test-config"}, clear=True):
            with patch("jarvis_mcp.sys.platform", "linux"):
                self.assertEqual(user_mcp_config_path(), Path("/tmp/jarvis-test-config/jarvis/mcp.yaml"))

    def test_windows_uses_appdata(self):
        with patch.dict(os.environ, {"APPDATA": "C:/Users/test/AppData/Roaming"}, clear=True):
            with patch("jarvis_mcp.sys.platform", "win32"):
                self.assertEqual(user_mcp_config_path(), Path("C:/Users/test/AppData/Roaming/Jarvis/mcp.yaml"))

    def test_first_run_downloads_github_template(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "mcp.yaml"
            response = io.BytesIO(TEMPLATE)
            with patch("jarvis_mcp.user_mcp_config_path", return_value=target):
                with patch("jarvis_mcp.urlopen", return_value=response) as download:
                    result = ensure_user_mcp_config()
            self.assertEqual(result, target)
            self.assertEqual(target.read_bytes(), TEMPLATE)
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)
            download.assert_called_once()

    def test_existing_personal_config_is_never_overwritten_or_downloaded(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "mcp.yaml"
            target.write_text("mcp:\n  servers: {personal: {enabled: false}}\n", encoding="utf-8")
            with patch("jarvis_mcp.user_mcp_config_path", return_value=target):
                with patch("jarvis_mcp.urlopen") as download:
                    ensure_user_mcp_config()
            self.assertIn("personal", target.read_text(encoding="utf-8"))
            download.assert_not_called()

    def test_template_url_must_use_https(self):
        with patch.dict(os.environ, {"JARVIS_MCP_TEMPLATE_URL": "http://example.test/config.yaml"}):
            from jarvis_mcp import _download_template
            with self.assertRaises(ValueError):
                _download_template()


if __name__ == "__main__":
    unittest.main()
