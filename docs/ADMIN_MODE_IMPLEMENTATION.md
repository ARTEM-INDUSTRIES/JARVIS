# Admin Mode implementation status

## Server-verified identity

- Google Desktop OAuth uses Authorization Code + PKCE, a loopback callback, state and nonce validation.
- The desktop verifies the Google ID token locally, then sends the short-lived token over HTTPS to the Supabase `jarvis-auth` Edge Function.
- The Edge Function verifies Google's signature, issuer, audience, algorithm and expiry. It compares the verified OIDC `sub` with the server-side `JARVIS_OWNER_GOOGLE_SUB` secret.
- Only an exact server-side match receives OWNER. Every other valid Google account receives USER. There is no first-user owner bootstrap and no client-controlled role.
- OAuth authorization codes and ID tokens are never persisted. JARVIS does not request or store a Google refresh token and does not access OS Keyring/Secret Service.
- Google sign-in is interactive each time the user starts a sign-in. The ID token is held only in memory long enough to verify identity with Supabase.
- The Google subject is not shown in Settings. It is not accepted from QML as proof of identity.
- Privileged server operations must continue to authorize each request server-side. No arbitrary SQL, shell, or general remote execution is exposed.

## Local configuration

1. Create a Google Cloud OAuth client of type Desktop app.
2. Put its client ID in the local, untracked `.env` file as `JARVIS_GOOGLE_CLIENT_ID=...`.
3. Install dependencies with `pip install -r requirements.txt`. No OS Keyring backend is required.
4. Configure the Supabase Edge Function secrets as described in `SERVER_SECURITY_ARCHITECTURE.md`. In particular, `JARVIS_OWNER_GOOGLE_SUB` belongs only in Supabase server-side secrets, not the desktop `.env`.
5. Launch JARVIS and sign in through Google when needed. JARVIS uses an interactive browser sign-in and does not save credentials between launches.

## Session behavior

- No Google refresh token or ID token is stored on the device.
- The short-lived ID token is checked by Supabase before OWNER/USER is assigned and remains only in memory.
- The server-verified session expires with the ID token. The user must sign in through Google again after expiry or on the next app launch.
- Logging out clears the in-memory identity and role.
- JARVIS does not import, call, or require Python Keyring or GNOME Keyring/Secret Service.

## Verification

Run the test suite:

```bash
python -m unittest discover -s tests -p 'test_*.py'
```

QML checks are run by the repository CI workflow for both Desktop and Mobile.
