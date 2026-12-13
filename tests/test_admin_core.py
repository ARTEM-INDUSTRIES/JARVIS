import json
import tempfile
import unittest
from pathlib import Path

from admin_core import (
    AdminAccessDenied,
    AdminAuditLog,
    AdminPermission,
    AdminPolicy,
    AdminRole,
    AdminSessionManager,
)


class AdminSessionTests(unittest.TestCase):
    def test_new_install_starts_as_user(self):
        sessions = AdminSessionManager()
        self.assertEqual(sessions.role, AdminRole.USER)
        self.assertFalse(sessions.is_owner_session_valid())

    def test_first_owner_enrollment_is_pinned(self):
        sessions = AdminSessionManager()
        sessions.enroll_owner("google-sub-123")
        with self.assertRaises(AdminAccessDenied):
            sessions.enroll_owner("attacker-sub")
        with self.assertRaises(AdminAccessDenied):
            sessions.start_owner_session("attacker-sub")

    def test_matching_verified_subject_starts_owner_session(self):
        sessions = AdminSessionManager("google-sub-123")
        sessions.start_owner_session("google-sub-123")
        self.assertEqual(sessions.role, AdminRole.OWNER)
        self.assertTrue(sessions.is_owner_session_valid())

    def test_mismatched_subject_does_not_get_owner_session(self):
        sessions = AdminSessionManager("google-sub-123")
        with self.assertRaises(AdminAccessDenied):
            sessions.start_owner_session("different-sub")
        self.assertEqual(sessions.role, AdminRole.USER)

    def test_session_expires_closed(self):
        now = [100.0]
        sessions = AdminSessionManager(
            "google-sub-123", ttl_seconds=30, clock=lambda: now[0]
        )
        sessions.start_owner_session("google-sub-123")
        now[0] = 130.0
        self.assertFalse(sessions.is_owner_session_valid())
        self.assertEqual(sessions.role, AdminRole.USER)

    def test_logout_revokes_session(self):
        sessions = AdminSessionManager("google-sub-123")
        sessions.start_owner_session("google-sub-123")
        sessions.logout()
        self.assertFalse(sessions.is_owner_session_valid())

    def test_invalid_ttl_rejected(self):
        with self.assertRaises(ValueError):
            AdminSessionManager("google-sub-123", ttl_seconds=0)


class AdminPolicyTests(unittest.TestCase):
    def test_user_cannot_access_admin_permission(self):
        policy = AdminPolicy(AdminSessionManager("google-sub-123"))
        self.assertFalse(policy.is_allowed(AdminPermission.MANAGE_FILES))
        with self.assertRaises(AdminAccessDenied):
            policy.require(AdminPermission.MANAGE_FILES)

    def test_owner_can_access_explicit_permission(self):
        sessions = AdminSessionManager("google-sub-123")
        sessions.start_owner_session("google-sub-123")
        policy = AdminPolicy(sessions)
        self.assertTrue(policy.is_allowed(AdminPermission.MANAGE_FILES))
        self.assertEqual(
            policy.require(AdminPermission.MANAGE_FILES).subject,
            "google-sub-123",
        )

    def test_unknown_permission_fails_closed(self):
        sessions = AdminSessionManager("google-sub-123")
        sessions.start_owner_session("google-sub-123")
        self.assertFalse(AdminPolicy(sessions).is_allowed("ROOT"))


class AdminAuditTests(unittest.TestCase):
    def test_audit_log_appends_structured_events_without_session_tokens(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "admin" / "audit.jsonl"
            log = AdminAuditLog(path)
            log.record("vault.encrypt", "success", role=AdminRole.OWNER)
            log.record("files.delete", "denied", role=AdminRole.USER)

            events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(events), 2)
            self.assertEqual(events[0]["action"], "vault.encrypt")
            self.assertEqual(events[1]["outcome"], "denied")
            self.assertNotIn("session_id", events[0])
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_audit_sanitizes_multiline_and_rejects_oversized_labels(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "audit.jsonl"
            log = AdminAuditLog(path)
            log.record("action\nforged", "success", role=AdminRole.USER)
            event = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(event["action"], "action forged")
            self.assertNotIn("\n", event["action"])
            with self.assertRaises(ValueError):
                log.record("x" * 81, "success", role=AdminRole.USER)


if __name__ == "__main__":
    unittest.main()
