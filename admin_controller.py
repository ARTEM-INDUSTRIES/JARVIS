"""Qt-facing Admin Mode controller with fail-closed Google authentication."""
from pathlib import Path
import os
import threading

from PySide6.QtCore import QObject, Property, Signal, Slot

from admin_core import AdminAccessDenied, AdminAuditLog, AdminRole, AdminSessionManager
from google_oauth_flow import authenticate_google


KEYRING_SERVICE = "JARVIS.AdminMode"
KEYRING_ACCOUNT = "owner-google-sub"


def _secure_keyring():
    import keyring
    backend = keyring.get_keyring()
    module = type(backend).__module__
    if not module.startswith("keyring.backends.") or any(
        blocked in module.lower() for blocked in ("fail", "keyrings.alt")
    ):
        raise RuntimeError("Не найдено системное защищённое хранилище учётных данных.")
    if getattr(backend, "priority", 0) <= 0:
        raise RuntimeError("Системное хранилище учётных данных недоступно.")
    return keyring


class AdminController(QObject):
    roleChanged = Signal()
    statusChanged = Signal()
    authFinished = Signal(bool, str, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._audit = AdminAuditLog(
            Path.home() / ".local" / "state" / "jarvis" / "admin-audit.jsonl"
        )
        self._google_client_id = os.environ.get("JARVIS_GOOGLE_CLIENT_ID", "").strip()
        self._google_client_secret = os.environ.get("JARVIS_GOOGLE_CLIENT_SECRET", "").strip()
        self._auth_running = False
        self._auth_thread = None
        self._owner_store_error = ""
        self._keyring = None
        owner_subject = None
        try:
            self._keyring = _secure_keyring()
            owner_subject = self._keyring.get_password(KEYRING_SERVICE, KEYRING_ACCOUNT)
        except Exception as exc:
            self._owner_store_error = str(exc)
        self._sessions = AdminSessionManager(owner_subject=owner_subject)
        if self._owner_store_error:
            self._status = "Защищённое хранилище недоступно: " + self._owner_store_error
        elif not self._google_client_id:
            self._status = "Добавь JARVIS_GOOGLE_CLIENT_ID в окружение JARVIS."
        elif owner_subject:
            self._status = "Google OAuth настроен. Войди в аккаунт владельца."
        else:
            self._status = (
                "Первичная настройка: первый успешно подтверждённый Google-аккаунт "
                "будет закреплён как владелец этого компьютера."
            )
        self.authFinished.connect(self._on_auth_finished)

    @Property(str, notify=roleChanged)
    def role(self):
        return self._sessions.role.value

    @Property(bool, notify=roleChanged)
    def isOwner(self):
        return self._sessions.is_owner_session_valid()

    @Property(bool, notify=statusChanged)
    def googleConfigured(self):
        return bool(self._google_client_id)

    @Property(bool, notify=statusChanged)
    def authInProgress(self):
        return self._auth_running

    @Property(str, notify=statusChanged)
    def status(self):
        return self._status

    @Slot()
    def beginGoogleSignIn(self):
        if self._auth_running:
            self._set_status("Вход Google уже выполняется.")
            return
        if not self._google_client_id:
            self._set_status("Не задан JARVIS_GOOGLE_CLIENT_ID.")
            return
        if self._keyring is None:
            self._set_status(
                "Вход заблокирован: системное защищённое хранилище недоступно. "
                + self._owner_store_error
            )
            return
        self._auth_running = True
        self.statusChanged.emit()
        self._set_status("Открываю Google в браузере. Ожидаю подтверждения…")
        self._auth_thread = threading.Thread(
            target=self._run_google_auth, name="JarvisGoogleOAuth", daemon=True
        )
        self._auth_thread.start()

    def _run_google_auth(self):
        try:
            identity = authenticate_google(
                self._google_client_id, client_secret=self._google_client_secret or None
            )
            self.authFinished.emit(True, identity.subject, "Google identity verified.")
        except Exception as exc:
            self.authFinished.emit(False, "", str(exc))

    @Slot(bool, str, str)
    def _on_auth_finished(self, success, subject, details):
        self._auth_running = False
        self.statusChanged.emit()
        if not success:
            self._audit.record("google_sign_in", "denied", role=AdminRole.USER)
            self._set_status("Вход не выполнен: " + str(details))
            return
        try:
            enrolled_subject = self._keyring.get_password(KEYRING_SERVICE, KEYRING_ACCOUNT)
            if not enrolled_subject:
                # Persist the first verified subject before granting the session.
                self._keyring.set_password(KEYRING_SERVICE, KEYRING_ACCOUNT, subject)
                self._sessions.enroll_owner(subject)
                self._audit.record("owner_enrolled", "success", role=AdminRole.USER)
            self._sessions.start_owner_session(subject)
        except AdminAccessDenied:
            self._audit.record("google_sign_in", "identity_mismatch", role=AdminRole.USER)
            self._set_status("Этот Google-аккаунт не является закреплённым владельцем.")
            self.roleChanged.emit()
            return
        except Exception as exc:
            self._set_status("Не удалось сохранить владельца безопасно: " + str(exc))
            self.roleChanged.emit()
            return
        self._audit.record("google_sign_in", "success", role=AdminRole.OWNER)
        self.roleChanged.emit()
        self._set_status("Владелец подтверждён через Google. Admin Mode активен.")

    def is_owner_session_valid(self) -> bool:
        """Trusted Python-side check; never exposed as a QML or LLM privilege grant."""
        return self._sessions.is_owner_session_valid()

    @Slot()
    def logout(self):
        self._sessions.logout()
        self._audit.record("admin_logout", "success", role=AdminRole.USER)
        self.roleChanged.emit()
        self._set_status("Административная сессия завершена.")

    def _set_status(self, value):
        self._status = str(value)
        self.statusChanged.emit()
