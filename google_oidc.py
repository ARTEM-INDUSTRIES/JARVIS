"""Strict Google OIDC ID-token verification helper.

Call only after receiving an ID token through an Authorization Code + PKCE
flow. This helper validates the signature, issuer, audience and expiry via
Google's maintained auth library. The caller must additionally bind and check
the request's state and nonce before accepting the identity.
"""
from __future__ import annotations

from dataclasses import dataclass
import secrets

from google.auth.transport.requests import Request
from google.oauth2 import id_token


GOOGLE_ISSUERS = frozenset({
    "https://accounts.google.com",
    "accounts.google.com",
})


class GoogleOIDCError(ValueError):
    """Raised when a Google ID token cannot be trusted."""


@dataclass(frozen=True)
class GoogleIdentity:
    subject: str
    email: str | None
    email_verified: bool
    name: str | None


def verify_google_id_token(token: str, client_id: str, *, expected_nonce: str | None = None) -> GoogleIdentity:
    """Verify a Google ID token and return its stable OIDC subject."""
    if not isinstance(token, str) or not token.strip():
        raise GoogleOIDCError("Missing Google ID token.")
    if not isinstance(client_id, str) or not client_id.strip():
        raise GoogleOIDCError("Google OAuth client ID is not configured.")
    try:
        claims = id_token.verify_oauth2_token(
            token.strip(), Request(), audience=client_id.strip()
        )
    except Exception as exc:
        raise GoogleOIDCError("Google ID token verification failed.") from exc

    if claims.get("iss") not in GOOGLE_ISSUERS:
        raise GoogleOIDCError("Unexpected Google token issuer.")
    if expected_nonce is not None and not secrets.compare_digest(
        str(claims.get("nonce", "")), str(expected_nonce)
    ):
        raise GoogleOIDCError("Google ID token nonce does not match the authorization request.")
    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject.strip():
        raise GoogleOIDCError("Google token has no stable subject.")
    return GoogleIdentity(
        subject=subject,
        email=claims.get("email") if isinstance(claims.get("email"), str) else None,
        email_verified=claims.get("email_verified") is True,
        name=claims.get("name") if isinstance(claims.get("name"), str) else None,
    )
