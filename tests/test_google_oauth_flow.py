import unittest

from google_oauth_flow import (
    _build_refresh_token_data,
    _build_token_exchange_data,
)


class GoogleOAuthTokenRequestTests(unittest.TestCase):
    def test_desktop_client_secret_is_optional(self):
        data = _build_token_exchange_data(
            "client-id", "http://127.0.0.1:1234/oauth2callback", "auth-code", "verifier"
        )
        self.assertNotIn("client_secret", data)
        self.assertEqual(data["code_verifier"], "verifier")

    def test_configured_client_secret_is_included(self):
        data = _build_token_exchange_data(
            "client-id", "http://127.0.0.1:1234/oauth2callback",
            "auth-code", "verifier", "  local-secret  "
        )
        self.assertEqual(data["client_secret"], "local-secret")
        self.assertEqual(data["client_id"], "client-id")

    def test_refresh_request_uses_saved_refresh_token(self):
        data = _build_refresh_token_data("client-id", " refresh-value ")
        self.assertEqual(data["grant_type"], "refresh_token")
        self.assertEqual(data["refresh_token"], "refresh-value")
        self.assertNotIn("client_secret", data)

    def test_refresh_request_includes_optional_desktop_secret(self):
        data = _build_refresh_token_data("client-id", "refresh-value", "  local-secret ")
        self.assertEqual(data["client_secret"], "local-secret")


if __name__ == "__main__":
    unittest.main()
