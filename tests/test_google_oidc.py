import unittest
from unittest.mock import patch

from admin_core import AdminAccessDenied, AdminSessionManager
from google_oidc import GoogleOIDCError, verify_google_id_token


class GoogleOIDCTests(unittest.TestCase):
    @patch("google_oidc.id_token.verify_oauth2_token")
    @patch("google_oidc.Request")
    def test_verified_subject_is_returned(self, _request, verify):
        verify.return_value = {
            "iss": "https://accounts.google.com",
            "sub": "google-sub-123",
            "email": "owner@example.com",
            "email_verified": True,
            "name": "Owner",
        }
        identity = verify_google_id_token("signed.jwt", "desktop-client-id")
        self.assertEqual(identity.subject, "google-sub-123")
        self.assertTrue(identity.email_verified)
        verify.assert_called_once()

    @patch("google_oidc.id_token.verify_oauth2_token")
    @patch("google_oidc.Request")
    def test_unexpected_issuer_is_rejected(self, _request, verify):
        verify.return_value = {"iss": "https://attacker.invalid", "sub": "x"}
        with self.assertRaises(GoogleOIDCError):
            verify_google_id_token("signed.jwt", "desktop-client-id")

    def test_missing_client_id_is_rejected(self):
        with self.assertRaises(GoogleOIDCError):
            verify_google_id_token("signed.jwt", "")

    def test_unverified_subject_cannot_start_owner_session(self):
        sessions = AdminSessionManager()
        with self.assertRaises(AdminAccessDenied):
            sessions.start_owner_session("any-subject")


    @patch("google_oidc.id_token.verify_oauth2_token")
    @patch("google_oidc.Request")
    def test_nonce_must_match(self, _request, verify):
        verify.return_value = {
            "iss": "https://accounts.google.com",
            "sub": "google-sub-123",
            "nonce": "expected-random-nonce",
        }
        identity = verify_google_id_token(
            "signed.jwt", "desktop-client-id",
            expected_nonce="expected-random-nonce",
        )
        self.assertEqual(identity.subject, "google-sub-123")

    @patch("google_oidc.id_token.verify_oauth2_token")
    @patch("google_oidc.Request")
    def test_nonce_mismatch_is_rejected(self, _request, verify):
        verify.return_value = {
            "iss": "https://accounts.google.com",
            "sub": "google-sub-123",
            "nonce": "different-nonce",
        }
        with self.assertRaises(GoogleOIDCError):
            verify_google_id_token(
                "signed.jwt", "desktop-client-id",
                expected_nonce="expected-random-nonce",
            )


if __name__ == "__main__":
    unittest.main()
