import unittest
from unittest.mock import Mock, patch

from google_oauth_flow import (
    _build_refresh_token_data,
    _build_token_exchange_data,
    refresh_google_id_token,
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

    @patch("google_oauth_flow.verify_google_id_token")
    @patch("google_oauth_flow.requests.post")
    def test_silent_refresh_verifies_the_new_id_token(self, post, verify):
        identity = object()
        response = Mock()
        response.ok = True
        response.json.return_value = {"id_token": "signed-id-token"}
        post.return_value = response
        verify.return_value = identity

        actual_identity, id_token_value = refresh_google_id_token(
            "client-id", "stored-refresh-token"
        )

        self.assertIs(actual_identity, identity)
        self.assertEqual(id_token_value, "signed-id-token")
        verify.assert_called_once_with("signed-id-token", "client-id")
        self.assertEqual(post.call_args.kwargs["data"]["grant_type"], "refresh_token")


if __name__ == "__main__":
    unittest.main()
