"""Google desktop OAuth 2.0 Authorization Code + PKCE flow."""
import base64
import hashlib
import secrets
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

import requests
from google_oidc import GoogleOIDCError, verify_google_id_token


def _build_token_exchange_data(client_id, redirect_uri, code, verifier, client_secret=None):
    """Build the installed-app token request; client_secret is optional for Desktop clients."""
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


def authenticate_google(client_id, timeout=180, client_secret=None, return_token=False):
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
        "client_id": client_id, "redirect_uri": redirect_uri,
        "response_type": "code", "scope": "openid email",
        "state": state, "nonce": nonce,
        "code_challenge": challenge, "code_challenge_method": "S256",
        "prompt": "select_account",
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
        "https://oauth2.googleapis.com/token",
        data=_build_token_exchange_data(
            client_id, redirect_uri, result["code"], verifier, client_secret
        ),
        timeout=20,
    )
    try:
        token_response = response.json()
    except ValueError:
        token_response = {}

    if not response.ok:
        # Surface Google's OAuth diagnostic fields, never token values.
        error_code = token_response.get("error")
        error_description = token_response.get("error_description")
        if error_code:
            details = f"Google token exchange failed ({response.status_code}, {error_code})"
            if error_description:
                details += f": {error_description}"
        else:
            details = f"Google token exchange failed (HTTP {response.status_code})."
        raise GoogleOIDCError(details)

    token = token_response.get("id_token")
    if not token:
        raise GoogleOIDCError("Google не вернул ID token.")

    identity = verify_google_id_token(token, client_id, expected_nonce=nonce)\n    # The raw ID token is returned only to the caller for immediate server verification.\n    # Callers must never persist it or write it to logs.\n    return (identity, token) if return_token else identity
