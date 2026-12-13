"""Qt-facing controller; OWNER is assigned only by Supabase Edge Function."""
import hashlib
import os
from pathlib import Path
import threading
import time

import keyring
import requests
from PySide6.QtCore import QObject, Property, Signal, Slot, QTimer
from PySide6.QtGui import QGuiApplication

from admin_core import AdminAuditLog, AdminRole
from google_oauth_flow import (
    GoogleOAuthError,
    authenticate_google,
    refresh_google_id_token,
)


KEYRING_SERVICE = "jarvis.desktop.google.oauth"
KEYRING_ACCOUNT_PREFIX = "refresh-token:"


class AdminController(QObject):
    roleChanged = Signal()
    statusChanged = Signal()
    # success, verified subject, server role, safe status text, expiry
    authFinished = Signal(bool, str, str, str, int)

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
        self._renewal_timer = QTimer(self)
        self._renewal_timer.setSingleShot(True)
        self._renewal_timer.timeout.connect(self.beginGoogleSignIn)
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
            self._status = "Google готов к защищённой серверной проверке."
        self.authFinished.connect(self._on_auth_finished)

    @Property(str, notify=roleChanged)
    def role(self):
        if self._identity_expires_at <= int(time.time()):
            return AdminRole.USER.value
        return self._server_role.value

    @Property(bool, notify=roleChanged)
    def isOwner(self):
        return self.role == AdminRole.OWNER.value

    @Property(bool, notify=roleChanged)
    def isAuthenticated(self):
        return self._identity_expires_at > int(time.time())

    @Property(bool, notify=statusChanged)
    def googleConfigured(self):
        return bool(
            self._google_client_id
            and self._supabase_url.startswith("https://")
            and self._supabase_anon_key
        )

    @Property(bool, notify=statusChanged)
    def authInProgress(self):
        return self._auth_running

    @Property(str, notify=statusChanged)
    def status(self):
        return self._status

    @Property(str, notify=statusChanged)
    def googleSubject(self):
        """Locally verified Google OIDC subject for owner-secret setup."""
        return self._google_subject

    @Slot()
    def copyGoogleSubject(self):
        """Copy the verified Google subject; never expose or copy OAuth tokens."""
        if self._google_subject:
            QGuiApplication.clipboard().setText(self._google_subject)

    def _keyring_account(self):
        digest = hashlib.sha256(self._google_client_id.encode("utf-8")).hexdigest()
        return KEYRING_ACCOUNT_PREFIX + digest

    def _load_refresh_token(self):
        try:
            return keyring.get_password(KEYRING_SERVICE, self._keyring_account())
        except Exception as exc:
            raise RuntimeError(
                "Системное хранилище паролей недоступно. Проверь Keyring/Secret Service."
            ) from exc

    def _save_refresh_token(self, token):
        if not isinstance(token, str) or not token.strip():
            raise RuntimeError("Google не выдал refresh token для сохранения сеанса.")
        try:
            account = self._keyring_account()
            keyring.set_password(KEYRING_SERVICE, account, token.strip())
            stored = keyring.get_password(KEYRING_SERVICE, account)
            if stored != token.strip():
                raise RuntimeError("Системное хранилище не подтвердило сохранение токена.")
        except Exception as exc:
            raise RuntimeError(
                "Не удалось безопасно сохранить Google-сеанс в системном Keyring."
            ) from exc

    def _delete_refresh_token(self):
        try:
            account = self._keyring_account()
            if keyring.get_password(KEYRING_SERVICE, account):
                keyring.delete_password(KEYRING_SERVICE, account)
        except Exception as exc:
            raise RuntimeError(
                "Не удалось удалить сохранённый Google-сеанс из системного Keyring."
            ) from exc

    @Slot()
    def beginGoogleSignIn(self):
        """Restore the saved session silently, or perform the one-time browser sign-in."""
        if self._auth_running:
            self._set_status("Проверка Google уже выполняется.")
            return
        if not self.googleConfigured:
            self._set_status(
                "Вход заблокирован: проверь Google Client ID, HTTPS SUPABASE_URL и публичный SUPABASE_ANON_KEY."
            )
            return
        self._auth_running = True
        self.statusChanged.emit()
        self._set_status("Проверяю сохранённую Google-сессию…")
        self._auth_thread = threading.Thread(
            target=self._run_google_auth,
            name="JarvisServerIdentity",
            daemon=True,
        )
        self._auth_thread.start()

    def _run_google_auth(self):
        verified_subject = ""
        try:
            refresh_token = self._load_refresh_token()
            if refresh_token:
                identity, id_token = refresh_google_id_token(
                    self._google_client_id,
                    refresh_token,
                    client_secret=self._google_client_secret or None,
                )
            else:
                identity, id_token, refresh_token = authenticate_google(
                    self._google_client_id,
                    client_secret=self._google_client_secret or None,
                    return_credentials=True,
                )
                # Only the long-lived refresh token is persisted, and only in OS Keyring.
                # ID tokens remain transient and are sent directly to the trusted server.
                self._save_refresh_token(refresh_token)

            verified_subject = identity.subject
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

            display_name = payload.get("name") if isinstance(payload.get("name"), str) else ""
            self.authFinished.emit(True, identity.subject, role, display_name, expires_at)
        except GoogleOAuthError as exc:
            if exc.error_code in ("invalid_grant", "invalid_rapt"):
                try:
                    self._delete_refresh_token()
                except Exception:
                    pass
                message = "Сохранённая Google-сессия истекла или отозвана. Нажми «Войти через Google» для повторного входа."
            else:
                message = str(exc)
            self.authFinished.emit(False, verified_subject, AdminRole.USER.value, message, 0)
        except Exception as exc:
            self.authFinished.emit(False, verified_subject, AdminRole.USER.value, str(exc), 0)

    @Slot(bool, str, str, str, int)
    def _on_auth_finished(self, success, subject, role, details, expires_at):
        self._auth_running = False
        self._google_subject = str(subject or "")
        self.statusChanged.emit()
        if not success:
            self._server_role = AdminRole.USER
            self._subject = ""
            self._identity_expires_at = 0
            self._audit.record("server_identity_check", "denied", role=AdminRole.USER)
            self.roleChanged.emit()
            self._set_status("Вход не выполнен: " + str(details))
            # Retry a transient server/network error silently while a refresh
            # credential remains available. Invalid/revoked tokens are removed.
            try:
                has_refresh_token = bool(self._load_refresh_token())
            except RuntimeError:
                has_refresh_token = False
            if has_refresh_token and self.googleConfigured:
                self._renewal_timer.start(5 * 60 * 1000)
            return

        self._server_role = AdminRole(role)
        self._subject = str(subject)
        self._identity_name = str(details or "")
        self._identity_expires_at = int(expires_at)
        # Renew five minutes before the Google ID token expires; this remains
        # fully silent because the refresh token is stored in the OS Keyring.
        renew_in_ms = max(1000, (self._identity_expires_at - int(time.time()) - 300) * 1000)
        self._renewal_timer.start(renew_in_ms)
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

    @Slot()
    def logout(self):
        self._renewal_timer.stop()
        deletion_error = None
        try:
            self._delete_refresh_token()
        except RuntimeError as exc:
            deletion_error = str(exc)

        # Always clear the in-memory OWNER session, even if the OS credential
        # store is temporarily unavailable. Warn that the saved credential
        # could not be removed so the user can retry logout after Keyring recovers.
        self._server_role = AdminRole.USER
        self._subject = ""
        self._google_subject = ""
        self._identity_name = ""
        self._identity_expires_at = 0
        self._audit.record("logout", "success", role=AdminRole.USER)
        self.roleChanged.emit()
        if deletion_error:
            self._set_status(
                "Локальный сеанс завершён, но сохранённый Google-токен не удалось удалить: "
                + deletion_error
            )
        else:
            self._set_status("Сеанс Google завершён. Для следующего входа потребуется авторизация.")

    def _set_status(self, value):
        self._status = str(value)
        self.statusChanged.emit()
