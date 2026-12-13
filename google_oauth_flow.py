"""Google desktop OAuth 2.0 Authorization Code + PKCE with offline refresh."""
import base64
import hashlib
import secrets
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

import requests
from google_oidc import GoogleOIDCError, verify_google_id_token


TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"


class GoogleOAuthError(GoogleOIDCError):
    """OAuth token endpoint error with a safe machine-readable error code."""

    def __init__(self, message, error_code=None):
        super().__init__(message)
        self.error_code = error_code


def _build_token_exchange_data(client_id, redirect_uri, code, verifier, client_secret=None):
    """Build the installed-app authorization-code exchange request."""
    data = {
        "code": code,
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
        "code_verifier": verifier,
    }
    if client_secret:
        data["client_secret"] = str(client_secret).strip()
    return data


def _build_refresh_token_data(client_id, refresh_token, client_secret=None):
    """Build a refresh-token grant request without persisting an access/ID token."""
    data = {
        "client_id": str(client_id).strip(),
        "grant_type": "refresh_token",
        "refresh_token": str(refresh_token).strip(),
    }
    if client_secret:
        data["client_secret"] = str(client_secret).strip()
    return data


def _parse_token_response(response):
    try:
        payload = response.json()
    except ValueError:
        payload = {}
    if not response.ok:
        error_code = payload.get("error")
        description = payload.get("error_description")
        message = f"Google token request failed (HTTP {response.status_code}"
        if error_code:
            message += f", {error_code}"
        message += ")"
        if description:
            message += f": {description}"
        raise GoogleOAuthError(message, error_code=error_code)
    return payload


def refresh_google_id_token(client_id, refresh_token, client_secret=None):
    """Refresh Google credentials silently and return a freshly verified ID token."""
    if not isinstance(refresh_token, str) or not refresh_token.strip():
        raise GoogleOAuthError("Missing Google refresh token.")
    response = requests.post(
        TOKEN_ENDPOINT,
        data=_build_refresh_token_data(client_id, refresh_token, client_secret),
        timeout=20,
    )
    token_response = _parse_token_response(response)
    id_token_value = token_response.get("id_token")
    if not isinstance(id_token_value, str) or not id_token_value:
        raise GoogleOAuthError(
            "Google не вернул ID token при обновлении сессии. Повтори вход через Google.",
            error_code="missing_id_token",
        )
    identity = verify_google_id_token(id_token_value, client_id)
    return identity, id_token_value


def authenticate_google(
    client_id,
    timeout=180,
    client_secret=None,
    return_token=False,
    return_credentials=False,
):
    """Run one interactive OAuth login and optionally return the refresh token."""
    client_id = str(client_id).strip()
    if not client_id.endswith(".apps.googleusercontent.com"):
        raise GoogleOIDCError("Нужен Google OAuth Client ID типа Desktop app.")

    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(64)).rstrip(b"=").decode()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    result = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path != "/oauth2callback":
                self.send_error(404)
                return
            query = parse_qs(parsed.query)
            result["state"] = query.get("state", [""])[0]
            result["code"] = query.get("code", [""])[0]
            result["error"] = query.get("error", [""])[0]
            body = b"Sign-in finished. Return to JARVIS."
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt, *args):
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.timeout = timeout
    redirect_uri = "http://127.0.0.1:" + str(server.server_port) + "/oauth2callback"
    query = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email",
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        # Offline access returns a refresh token so later launches need no browser.
        "access_type": "offline",
        # This prompt is used only for the initial/manual interactive login.
        "prompt": "consent select_account",
    }
    try:
        if not webbrowser.open("https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(query)):
            raise GoogleOIDCError("Не удалось открыть браузер.")
        server.handle_request()
    finally:
        server.server_close()

    if not secrets.compare_digest(str(result.get("state", "")), state):
        raise GoogleOIDCError("OAuth state не совпадает.")
    if result.get("error") or not result.get("code"):
        raise GoogleOIDCError("Google sign-in отменён или не завершён.")

    response = requests.post(
        TOKEN_ENDPOINT,
        data=_build_token_exchange_data(
            client_id, redirect_uri, result["code"], verifier, client_secret
        ),
        timeout=20,
    )
    token_response = _parse_token_response(response)
    token = token_response.get("id_token")
    if not isinstance(token, str) or not token:
        raise GoogleOAuthError("Google не вернул ID token.")
    refresh_token = token_response.get("refresh_token")
    if return_credentials and (not isinstance(refresh_token, str) or not refresh_token):
        raise GoogleOAuthError(
            "Google не выдал refresh token. Повтори авторизацию и подтверди offline-доступ."
        )

    identity = verify_google_id_token(token, client_id, expected_nonce=nonce)
    if return_credentials:
        return identity, token, refresh_token
    if return_token:
        return identity, token
    return identity
