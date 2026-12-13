"""Qt-facing Admin Mode status controller.

Authentication is deliberately not inferred from UI state. Only a trusted
Google OIDC adapter may pass a verified subject to AdminSessionManager.
"""
from pathlib import Path
import os

from PySide6.QtCore import QObject, Property, Signal, Slot

from admin_core import AdminAuditLog, AdminRole, AdminSessionManager


class AdminController(QObject):
    roleChanged = Signal()
    statusChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._sessions = AdminSessionManager()
        self._audit = AdminAuditLog(
            Path.home() / ".local" / "state" / "jarvis" / "admin-audit.jsonl"
        )
        self._google_client_id = os.environ.get("JARVIS_GOOGLE_CLIENT_ID", "").strip()
        self._status = (
            "Google OAuth Client ID найден. Подключение провайдера ещё не завершено."
            if self._google_client_id
            else "Google OAuth не настроен: добавь JARVIS_GOOGLE_CLIENT_ID."
        )

    @Property(str, notify=roleChanged)
    def role(self):
        return self._sessions.role.value

    @Property(bool, notify=roleChanged)
    def isOwner(self):
        return self._sessions.is_owner_session_valid()

    @Property(bool, notify=statusChanged)
    def googleConfigured(self):
        return bool(self._google_client_id)

    @Property(str, notify=statusChanged)
    def status(self):
        return self._status

    @Slot()
    def logout(self):
        self._sessions.logout()
        self._audit.record("admin_logout", "success", role=AdminRole.USER)
        self.roleChanged.emit()
        self._set_status("Административная сессия завершена.")

    def _set_status(self, value):
        self._status = str(value)
        self.statusChanged.emit()

    @Slot()
    def beginGoogleSignIn(self):
        # Fail closed until the complete PKCE + state + nonce + ID-token
        # validation flow is wired. Never grant OWNER from a UI click.
        self._set_status(
            "Вход пока недоступен: Google OIDC/PKCE flow ещё не подключён. "
            "Права OWNER не выданы."
        )
