"""Qt-facing controller; OWNER is assigned only by Supabase Edge Function."""
from pathlib import Path
import os
import threading
import time

import requests
from PySide6.QtCore import QObject, Property, Signal, Slot
from PySide6.QtGui import QGuiApplication

from admin_core import AdminAuditLog, AdminRole
from google_oauth_flow import authenticate_google


class AdminController(QObject):
    roleChanged = Signal()
    statusChanged = Signal()
    # success, verified subject, server role, safe status text
    authFinished = Signal(bool, str, str, str, int)
    subjectReady = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._audit = AdminAuditLog(
            Path.home() / ".local" / "state" / "jarvis" / "admin-audit.jsonl"
        )
        self._google_client_id = os.environ.get("JARVIS_GOOGLE_CLIENT_ID", "").strip()
        self._google_client_secret = os.environ.get("JARVIS_GOOGLE_CLIENT_SECRET", "").strip()
        self._supabase_url = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
        self._supabase_anon_key = (
            os.environ.get("SUPABASE_ANON_KEY", "").strip()
            or os.environ.get("SUPABASE_KEY", "").strip()
        )
        self._auth_running = False
        self._auth_thread = None
        self._server_role = AdminRole.USER
        self._subject = ""
        self._google_subject = ""
        self._identity_name = ""
        self._identity_expires_at = 0
        if not self._google_client_id:
            self._status = "Не задан JARVIS_GOOGLE_CLIENT_ID."
        elif not self._supabase_url.startswith("https://"):
            self._status = "Не задан HTTPS SUPABASE_URL. Серверная проверка отключена."
        else:
            self._status = "Готов к серверной проверке Google. Административный доступ закрыт до проверки."
        self.authFinished.connect(self._on_auth_finished)
        self.subjectReady.connect(self._on_google_subject_ready)

    @Property(str, notify=roleChanged)
    def role(self):
        if self._identity_expires_at <= int(time.time()):
            return AdminRole.USER.value
        return self._server_role.value

    @Property(bool, notify=roleChanged)
    def isOwner(self):
        return self.role == AdminRole.OWNER.value

    @Property(bool, notify=statusChanged)
    def googleConfigured(self):
        return bool(self._google_client_id and self._supabase_url.startswith("https://") and self._supabase_anon_key)

    @Property(bool, notify=statusChanged)
    def authInProgress(self):
        return self._auth_running

    @Property(str, notify=statusChanged)
    def status(self):
        return self._status

    @Property(str, notify=statusChanged)
    def googleSubject(self):
        """Locally verified Google OIDC subject for Supabase owner setup."""
        return self._google_subject

    @Slot()
    def beginGoogleSignIn(self):
        if self._auth_running:
            self._set_status("Вход Google уже выполняется.")
            return
        if not self._google_client_id or not self._supabase_url.startswith("https://") or not self._supabase_anon_key:
            self._set_status("Вход заблокирован: настрой Google Client ID, HTTPS SUPABASE_URL и публичный SUPABASE_ANON_KEY.")
            return
        self._google_subject = ""
        self._auth_running = True
        self.statusChanged.emit()
        self._set_status("Открываю Google. После входа сервер проверит личность и роль…")
        self._auth_thread = threading.Thread(
            target=self._run_google_auth, name="JarvisServerIdentity", daemon=True
        )
        self._auth_thread.start()

    def _run_google_auth(self):
        try:
            identity, id_token = authenticate_google(
                self._google_client_id,
                client_secret=self._google_client_secret or None,
                return_token=True,
            )
            # This stable subject is safe to show locally for first-time owner setup.
            # It is never accepted from the UI as proof of identity or sent as authority.
            self.subjectReady.emit(identity.subject)
            headers = {"Authorization": "Bearer " + id_token}
            if self._supabase_anon_key:
                headers["apikey"] = self._supabase_anon_key
            response = requests.post(
                self._supabase_url + "/functions/v1/jarvis-auth",
                headers=headers,
                json={},
                timeout=(5, 15),
            )
            try:
                payload = response.json()
            except ValueError:
                payload = {}
            if not response.ok or payload.get("authenticated") is not True:
                error = payload.get("error")
                raise RuntimeError(
                    "Серверная проверка личности не пройдена"
                    + (": " + str(error) if error else f" (HTTP {response.status_code})")
                )
            role = payload.get("role")
            if role not in (AdminRole.OWNER.value, AdminRole.USER.value):
                raise RuntimeError("Сервер вернул недопустимую роль.")
            if payload.get("subject") != identity.subject:
                raise RuntimeError("Ответ сервера не соответствует проверенной Google-личности.")
            expires_at = int(payload.get("expires_at") or 0)
            if expires_at <= int(time.time()):
                raise RuntimeError("Серверная сессия уже истекла.")
            # Only identity metadata and expiry cross the Qt signal. The ID token
            # remains an ephemeral local variable and is never persisted.
            display_name = payload.get("name") if isinstance(payload.get("name"), str) else ""
            self.authFinished.emit(True, identity.subject, role, display_name, expires_at)
        except Exception as exc:
            self.authFinished.emit(False, "", AdminRole.USER.value, str(exc), 0)

    @Slot(bool, str, str, str, int)
    def _on_auth_finished(self, success, subject, role, details, expires_at):
        self._auth_running = False
        self.statusChanged.emit()
        if not success:
            self._server_role = AdminRole.USER
            self._subject = ""
            self._identity_expires_at = 0
            self._audit.record("server_identity_check", "denied", role=AdminRole.USER)
            self.roleChanged.emit()
            self._set_status("Вход не выполнен: " + str(details))
            return

        self._server_role = AdminRole(role)
        self._subject = str(subject)
        self._identity_name = str(details or "")
        # ID tokens are deliberately not retained. Re-authentication is required
        # when the verified Google token expires.
        self._identity_expires_at = int(expires_at)
        self._audit.record(
            "server_identity_check",
            "owner" if self._server_role == AdminRole.OWNER else "user",
            role=self._server_role,
        )
        self.roleChanged.emit()
        if self._server_role == AdminRole.OWNER:
            self._set_status("С возвращением, сэр. Владелец подтверждён сервером.")
        else:
            self._set_status("Добро пожаловать! Личность подтверждена сервером. Роль USER.")

    @Slot(str)
    def _on_google_subject_ready(self, subject):
        self._google_subject = str(subject or "")
        self.statusChanged.emit()

    @Slot()
    def copyGoogleSubject(self):
        if not self._google_subject:
            self._set_status("Сначала войди через Google, чтобы получить свой Google subject.")
            return
        QGuiApplication.clipboard().setText(self._google_subject)
        self._set_status("Google subject скопирован. Добавь его в JARVIS_OWNER_GOOGLE_SUB в секретах Supabase.")

    @Slot()
    def logout(self):
        self._server_role = AdminRole.USER
        self._subject = ""
        self._google_subject = ""
        self._identity_name = ""
        self._identity_expires_at = 0
        self._audit.record("logout", "success", role=AdminRole.USER)
        self.roleChanged.emit()
        self._set_status("Сеанс завершён. Привилегированный доступ заблокирован.")

    def _set_status(self, value):
        self._status = str(value)
        self.statusChanged.emit()
