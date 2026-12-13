# JARVIS server-side identity and access boundary

## Security model

- Google OAuth Authorization Code + PKCE runs in the desktop app.
- The desktop verifies the Google ID token and sends it as a short-lived Bearer token to the `jarvis-auth` Supabase Edge Function over HTTPS.
- The Edge Function verifies the token signature against Google's rotating public JWKS, issuer, audience, expiry and RS256 algorithm. It does not trust a Google subject supplied in JSON or a role supplied by the desktop.
- The verified OIDC `sub` is compared server-side with the secret `JARVIS_OWNER_GOOGLE_SUB`. A match is OWNER; every other valid Google identity is USER.
- The short-lived ID token is never persisted. JARVIS does not request or store a Google refresh token and does not access the operating system credential store/Keyring. Each sign-in is interactive; the ID token exists only in memory for the server identity check.
- The service-role key must exist only in Supabase server-side secrets. It must never be placed in the desktop app, repository, prompts, or local `.env` file.
- The desktop does not decide its own role. Supabase authorization remains the authority for privileged operations.

## Required Supabase secrets

Set these with the Supabase CLI or dashboard's Edge Function secrets:

- `JARVIS_GOOGLE_CLIENT_ID`: exact Google OAuth Desktop client ID used by JARVIS.
- `JARVIS_OWNER_GOOGLE_SUB`: the owner's stable Google OIDC subject (sub), not an email address. This is server-side only; do not place it in the desktop `.env`.
- `SUPABASE_SERVICE_ROLE_KEY`: service-role secret, server-side only.
- `JARVIS_STORAGE_BUCKET`: private Storage bucket name (default `jarvis-files`).

Do not put the owner's subject in a public table or client configuration. Do not bootstrap the owner from the first account to sign in.

## Deploy

From the repository root, after linking the intended Supabase project:

```sh
supabase secrets set JARVIS_GOOGLE_CLIENT_ID=YOUR_GOOGLE_CLIENT_ID
supabase secrets set JARVIS_OWNER_GOOGLE_SUB=YOUR_GOOGLE_SUB
supabase secrets set SUPABASE_SERVICE_ROLE_KEY=YOUR_SERVICE_ROLE_KEY
supabase secrets set JARVIS_STORAGE_BUCKET=jarvis-files
supabase functions deploy jarvis-auth --no-verify-jwt
supabase functions deploy jarvis-storage --no-verify-jwt
```

Create the `jarvis-files` Storage bucket as private before using the storage function.

## Future privileged operations

The current Edge Function surface does not provide arbitrary SQL, shell, or server execution. Any future database/server feature must expose narrow allowlisted operations, check the Google token and owner subject server-side on every request, require confirmation for destructive actions, and write an audit record. Never expose the Supabase service-role key to the desktop client.
