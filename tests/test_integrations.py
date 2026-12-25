import unittest
from unittest.mock import patch

import integrations


class IntegrationTests(unittest.TestCase):
    @patch.object(integrations.keyring, "set_password")
    def test_credentials_are_scoped_by_provider_and_account(self, save):
        integrations.save_credential("github", "work", "secret")
        save.assert_called_once_with(integrations.KEYRING_SERVICE, "github:work", "secret")

    def test_rejects_unknown_provider(self):
        with self.assertRaises(ValueError):
            integrations.save_credential("unknown", "work", "secret")

    @patch.object(integrations, "_credential", return_value="key:token")
    @patch.object(integrations, "_request", return_value=[{"id": "board-1", "name": "Work", "url": "https://trello.com/b/1", "closed": False}])
    def test_trello_board_listing_does_not_expose_token(self, request, credential):
        result = integrations.trello_boards("personal")
        self.assertEqual(result[0]["name"], "Work")
        self.assertNotIn("token", str(result))
        request.assert_called_once()

    @patch.object(integrations, "_credential", return_value="token")
    @patch.object(integrations, "_request", return_value={"items": [{"number": 7, "title": "Fix", "state": "open", "html_url": "https://github.com/o/r/issues/7"}]})
    def test_github_issue_search_shapes_results(self, request, credential):
        result = integrations.github_issues("personal", "o/r")
        self.assertEqual(result[0]["number"], 7)
        self.assertEqual(result[0]["title"], "Fix")

    def test_email_search_criteria_is_allowlisted(self):
        # The IMAP client is mocked to ensure no network access is made.
        with patch.object(integrations, "_credential", return_value="password"), \
             patch.object(integrations.imaplib, "IMAP4_SSL") as client_class:
            client = client_class.return_value
            client.select.return_value = ("OK", [])
            client.search.return_value = ("OK", [b""])
            self.assertEqual(integrations.email_search("mail", "imap.example", "u", search_criteria="ALL"), [])
            client.search.assert_called_once_with(None, "ALL")


if __name__ == "__main__":
    unittest.main()
