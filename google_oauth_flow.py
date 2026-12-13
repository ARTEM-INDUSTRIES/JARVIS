"""Google desktop OAuth 2.0 Authorization Code + PKCE flow."""
import base64
import hashlib
import json
import secrets
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

import requests
from google_oidc import GoogleOIDCError, verify_google_id_token


def authenticate_google(client_id, timeout=180):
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
        data={
            "code": result["code"], "client_id": client_id,
            "redirect_uri": redirect_uri, "grant_type": "authorization_code",
            "code_verifier": verifier,
        },
        timeout=20,
    )
    response.raise_for_status()
    token = response.json().get("id_token")
    if not token:
        raise GoogleOIDCError("Google не вернул ID token.")

    identity = verify_google_id_token(token, client_id)
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload))
    except Exception as exc:
        raise GoogleOIDCError("Некорректный ID token.") from exc
    if not secrets.compare_digest(str(claims.get("nonce", "")), nonce):
        raise GoogleOIDCError("OIDC nonce не совпадает.")
    return identity
