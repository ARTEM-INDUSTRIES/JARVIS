import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from jarvis_mcp import ensure_user_mcp_config, user_mcp_config_path


class PerUserMCPConfigTests(unittest.TestCase):
    def test_linux_uses_xdg_config_home(self):
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": "/tmp/jarvis-test-config"}, clear=True):
            with patch("jarvis_mcp.sys.platform", "linux"):
                self.assertEqual(user_mcp_config_path(), Path("/tmp/jarvis-test-config/jarvis/mcp.yaml"))

    def test_windows_uses_appdata(self):
        with patch.dict(os.environ, {"APPDATA": "C:/Users/test/AppData/Roaming"}, clear=True):
            with patch("jarvis_mcp.sys.platform", "win32"):
                self.assertEqual(user_mcp_config_path(), Path("C:/Users/test/AppData/Roaming/Jarvis/mcp.yaml"))

    def test_first_run_copies_template_and_preserves_edits(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "mcp.yaml"
            template = Path(__file__).resolve().parents[1] / "config" / "mcp.example.yaml"
            with patch("jarvis_mcp.user_mcp_config_path", return_value=target):
                result = ensure_user_mcp_config()
                self.assertEqual(result, target)
                self.assertEqual(target.read_text(encoding="utf-8"), template.read_text(encoding="utf-8"))
                target.write_text("mcp:\n  servers: {custom: {enabled: false}}\n", encoding="utf-8")
                ensure_user_mcp_config()
                self.assertIn("custom", target.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
