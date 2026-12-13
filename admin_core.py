"""Admin Core primitives for JARVIS.

Authentication providers must pass a subject only after validating an OIDC
response (signature, issuer, audience, expiry, nonce and state). This module
does not pretend to implement Google OAuth; it provides the fail-closed
session and authorization boundary used by the future provider.
"""
from __future__ import annotations

import json
import os
import secrets
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Callable


class AdminAccessDenied(PermissionError):
    """Raised when an administrative operation is not authorized."""


class AdminRole(str, Enum):
    USER = "USER"
    OWNER = "OWNER"


class AdminPermission(str, Enum):
    VIEW_ADMIN = "VIEW_ADMIN"
    MANAGE_FILES = "MANAGE_FILES"
    USE_SECURE_VAULT = "USE_SECURE_VAULT"
    VIEW_AUDIT_LOG = "VIEW_AUDIT_LOG"
    MANAGE_SECURITY = "MANAGE_SECURITY"


@dataclass(frozen=True)
class OwnerSession:
    """An in-memory owner session; the bearer token is never written to disk."""

    subject: str
    session_id: str
    expires_at_monotonic: float


class AdminSessionManager:
    """Owns the current local session and fails closed on every validation."""

    def __init__(
        self,
        owner_subject: str | None = None,
        *,
        ttl_seconds: int = 15 * 60,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive")
        self._owner_subject = self._clean_subject(owner_subject)
        self._ttl_seconds = ttl_seconds
        self._clock = clock
        self._session: OwnerSession | None = None
        self._lock = threading.RLock()

    @staticmethod
    def _clean_subject(subject: str | None) -> str | None:
        if subject is None:
            return None
        value = str(subject).strip()
        return value or None

    @property
    def role(self) -> AdminRole:
        return AdminRole.OWNER if self.is_owner_session_valid() else AdminRole.USER

    def enroll_owner(self, verified_subject: str) -> None:
        """Pin the first verified OIDC subject; never silently replace it."""
        subject = self._clean_subject(verified_subject)
        if not subject:
            raise ValueError("A verified, non-empty identity subject is required.")
        with self._lock:
            if self._owner_subject is not None:
                raise AdminAccessDenied("Owner identity is already enrolled.")
            self._owner_subject = subject

    def start_owner_session(self, verified_subject: str) -> OwnerSession:
        """Start a session for a subject already verified by a trusted auth adapter."""
        subject = self._clean_subject(verified_subject)
        with self._lock:
            if not self._owner_subject:
                raise AdminAccessDenied("Owner identity has not been enrolled.")
            if not subject or not secrets.compare_digest(subject, self._owner_subject):
                self._session = None
                raise AdminAccessDenied("Authenticated identity is not the enrolled owner.")
            session = OwnerSession(
                subject=subject,
                session_id=secrets.token_urlsafe(18),
                expires_at_monotonic=self._clock() + self._ttl_seconds,
            )
            self._session = session
            return session

    def logout(self) -> None:
        with self._lock:
            self._session = None

    def is_owner_session_valid(self) -> bool:
        with self._lock:
            session = self._session
            if session is None:
                return False
            if self._clock() >= session.expires_at_monotonic:
                self._session = None
                return False
            if not self._owner_subject or not secrets.compare_digest(
                session.subject, self._owner_subject
            ):
                self._session = None
                return False
            return True

    def require_owner(self) -> OwnerSession:
        with self._lock:
            if not self.is_owner_session_valid() or self._session is None:
                raise AdminAccessDenied("This action requires an active OWNER session.")
            return self._session


class AdminPolicy:
    """Central permission map. Unknown permissions are denied."""

    _OWNER_PERMISSIONS = frozenset(AdminPermission)

    def __init__(self, sessions: AdminSessionManager) -> None:
        self._sessions = sessions

    def is_allowed(self, permission: AdminPermission) -> bool:
        if not isinstance(permission, AdminPermission):
            return False
        return (
            self._sessions.is_owner_session_valid()
            and permission in self._OWNER_PERMISSIONS
        )

    def require(self, permission: AdminPermission) -> OwnerSession:
        if not self.is_allowed(permission):
            raise AdminAccessDenied(f"Permission denied: {permission!s}")
        return self._sessions.require_owner()


class AdminAuditLog:
    """Append-only JSONL audit log. Never accepts arbitrary secret payloads."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def record(self, action: str, outcome: str, *, role: AdminRole) -> None:
        safe_action = self._safe_label(action)
        safe_outcome = self._safe_label(outcome)
        event = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "action": safe_action,
            "outcome": safe_outcome,
            "role": AdminRole(role).value,
        }
        line = (json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        with self._lock:
            descriptor = os.open(
                self.path,
                os.O_WRONLY | os.O_CREAT | os.O_APPEND,
                0o600,
            )
            try:
                os.write(descriptor, line)
            finally:
                os.close(descriptor)
            try:
                self.path.chmod(0o600)
            except OSError:
                # The restrictive creation mode remains the best-effort fallback.
                pass

    @staticmethod
    def _safe_label(value: str) -> str:
        # Keep audit fields short and prevent multiline/log-injection content.
        label = " ".join(str(value).split())
        if not label or len(label) > 80:
            raise ValueError("Audit labels must contain 1..80 characters.")
        return label
