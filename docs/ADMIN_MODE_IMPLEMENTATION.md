# Admin Mode implementation status

## Server-verified identity

- Google Desktop OAuth uses Authorization Code + PKCE, a loopback callback, state and nonce validation.
- The desktop verifies the Google ID token locally, then sends the short-lived token over HTTPS to the Supabase `jarvis-auth` Edge Function.
- The Edge Function verifies Google's signature, issuer, audience, algorithm and expiry. It compares the verified OIDC `sub` with the server-side `JARVIS_OWNER_GOOGLE_SUB` secret.
- Only an exact server-side match receives OWNER. Every other valid Google account receives USER. There is no first-user owner bootstrap and no client-controlled role.
- ID tokens and OAuth authorization codes are never persisted. The long-lived Google refresh token is stored only in the operating system credential store (Keyring), never in `.env`, the repository, or app logs.
- At startup JARVIS silently refreshes the Google identity, then repeats the Supabase role check. A browser is needed for the initial sign-in or if the refresh token is revoked/invalidated.
- The Google subject is not shown in Settings. It is not accepted from QML as proof of identity.
- Privileged server operations must continue to authorize each request server-side. No arbitrary SQL, shell, or general remote execution is exposed.

## Local configuration

1. Create a Google Cloud OAuth client of type Desktop app.
2. Put its client ID in the local, untracked `.env` file as `JARVIS_GOOGLE_CLIENT_ID=...`.
3. Install dependencies with `pip install -r requirements.txt`; the OS Keyring backend must be available.
4. Configure the Supabase Edge Function secrets as described in `SERVER_SECURITY_ARCHITECTURE.md`. In particular, `JARVIS_OWNER_GOOGLE_SUB` belongs only in Supabase server-side secrets, not the desktop `.env`.
5. Launch JARVIS and sign in through Google once. Confirm offline access. Later launches restore the session from Keyring without opening the browser.

## Session behavior

- The refresh token is a device-local credential stored via Python Keyring.
- ID tokens are short-lived and are refreshed when JARVIS starts; the fresh token is checked by Supabase before OWNER/USER is assigned.
- Logging out removes the locally stored refresh token and clears the in-memory role/session.
- If Keyring is unavailable, JARVIS fails closed and does not store a refresh token in a plain-text file.
- If Google revokes the refresh token, JARVIS asks the user to sign in again.

## Verification

Run the test suite:

```bash
python -m unittest discover -s tests -p 'test_*.py'
```

QML checks are run by the repository CI workflow for both Desktop and Mobile.
