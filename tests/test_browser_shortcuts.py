import unittest
from unittest.mock import patch

import agent_tools
from platform_adapter import PlatformAdapter, UnsupportedPlatformError


class BrowserShortcutTests(unittest.TestCase):
    def test_resolves_russian_music_alias(self):
        self.assertEqual(
            agent_tools.resolve_website_shortcut("Музыка"),
            ("YouTube Music", "https://music.youtube.com/"),
        )

    def test_resolves_youtube_alias(self):
        self.assertEqual(
            agent_tools.resolve_website_shortcut("ютуб"),
            ("YouTube", "https://www.youtube.com/"),
        )

    def test_rejects_arbitrary_urls(self):
        with self.assertRaises(ValueError):
            agent_tools.resolve_website_shortcut("https://example.com")

    def test_direct_voice_command_is_recognized(self):
        self.assertEqual(agent_tools._explicit_website_request("Эй, Джарвис, открой музыку"), "музыка")

    def test_direct_voice_command_ignores_unknown_site(self):
        self.assertIsNone(agent_tools._explicit_website_request("Эй, Джарвис, открой неизвестный сайт"))

    @patch.object(agent_tools.PLATFORM, "open_browser_tab", return_value=True)
    def test_open_website_uses_allowlisted_url(self, open_tab):
        result = agent_tools.open_website({"site": "youtube"}, None)
        self.assertIn("YouTube", result)
        open_tab.assert_called_once_with("https://www.youtube.com/")

    def test_android_is_not_allowed_to_open_desktop_browser(self):
        adapter = PlatformAdapter("android")
        with self.assertRaises(UnsupportedPlatformError):
            adapter.open_browser_tab("https://www.youtube.com/")


if __name__ == "__main__":
    unittest.main()
