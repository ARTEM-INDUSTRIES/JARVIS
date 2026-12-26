import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from command_manager import CommandManager
from platform_adapter import PlatformAdapter, UnsupportedPlatformError


class WebCommandTests(unittest.TestCase):
    def make_manager(self, command_files):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        commands = Path(directory.name) / "commands"
        commands.mkdir()
        for filename, content in command_files.items():
            (commands / filename).write_text(content, encoding="utf-8")
        return CommandManager(Path(directory.name))


    def test_voice_command_uses_levenshtein_similarity(self):
        manager = self.make_manager({
            "music.yaml": (
                "name: music\\n"
                "type: voice\\n"
                "triggers:\\n  - включи музыку\\n"
                "response:\\n  - Включаю музыку.\\n"
            )
        })
        result = manager.dispatch("включи муыку")
        self.assertIsNotNone(result)
        self.assertEqual(result["response"], "Включаю музыку.")

    def test_web_command_opens_its_configured_url(self):
        manager = self.make_manager({
            "youtube.yaml": (
                "name: youtube\n"
                "type: web\n"
                "triggers:\n  - открой ютуб\n"
                "url: https://www.youtube.com/\n"
            )
        })
        with patch("command_manager._PLATFORM.open_browser_tab", return_value=True) as open_tab:
            result = manager.dispatch("Джарвис, открой ютуб")
        self.assertIn("Открываю страницу", result["response"])
        open_tab.assert_called_once_with("https://www.youtube.com/")

    def test_web_command_requires_url(self):
        manager = self.make_manager({
            "broken.yaml": (
                "name: broken\n"
                "type: web\n"
                "triggers:\n  - открой сайт\n"
            )
        })
        self.assertEqual(manager.commands, [])

    def test_web_command_rejects_non_http_url(self):
        manager = self.make_manager({
            "unsafe.yaml": (
                "name: unsafe\n"
                "type: web\n"
                "triggers:\n  - открой небезопасное\n"
                "url: javascript:alert(1)\n"
            )
        })
        self.assertEqual(manager.commands, [])

    def test_web_command_does_not_fuzzy_match(self):
        manager = self.make_manager({
            "youtube.yaml": (
                "name: youtube\n"
                "type: web\n"
                "triggers:\n  - открой ютуб\n"
                "url: https://www.youtube.com/\n"
            )
        })
        self.assertIsNone(manager.dispatch("открой ютуb"))

    def test_platform_adapter_rejects_non_http_url(self):
        adapter = PlatformAdapter("linux")
        with self.assertRaises(ValueError):
            adapter.open_browser_tab("file:///etc/passwd")

    def test_android_does_not_open_desktop_browser(self):
        adapter = PlatformAdapter("android")
        with self.assertRaises(UnsupportedPlatformError):
            adapter.open_browser_tab("https://www.youtube.com/")


if __name__ == "__main__":
    unittest.main()
