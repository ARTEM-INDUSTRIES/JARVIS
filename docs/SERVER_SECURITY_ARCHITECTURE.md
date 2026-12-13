# JARVIS server-side identity and access boundary

## Security model

- Google OAuth Authorization Code + PKCE runs in the desktop app.
- The desktop sends the Google ID token as a short-lived Bearer token to the
  `jarvis-auth` Supabase Edge Function over HTTPS.
- The Edge Function verifies the token signature against Google's rotating
  public JWKS, issuer, audience, expiry and RS256 algorithm. It does not trust a
  Google subject supplied in JSON or a role supplied by the desktop.
- The verified OIDC `sub` is compared server-side with the secret
  `JARVIS_OWNER_GOOGLE_SUB`. A match is OWNER; every other valid Google
  identity is USER.
- The ID token is not persisted by JARVIS. It is a short-lived credential and
  must be revalidated for every privileged API operation.
- The service-role key must exist only in Supabase server-side secrets. It must
  never be placed in the desktop app, repository, prompts, or local .env file.

## Required Supabase secrets

Set these with the Supabase CLI or dashboard's Edge Function secrets:

- `JARVIS_GOOGLE_CLIENT_ID`: exact Google OAuth Desktop client ID used by JARVIS.
- `JARVIS_OWNER_GOOGLE_SUB`: the owner's stable Google OIDC subject (sub), not
  an email address.
- `SUPABASE_SERVICE_ROLE_KEY`: service-role secret, server-side only.
- `JARVIS_STORAGE_BUCKET`: private Storage bucket name (default `jarvis-files`).

Do not put the owner's subject in a public table or client configuration.
Do not bootstrap the owner from the first account to sign in.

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

The function is intentionally configured with `verify_jwt = false` because
Supabase's normal JWT gateway validation is not the Google OIDC validation
needed here. The function itself strictly validates the Google ID token.
Only POST is accepted. It returns no session credential and sets no cookies.

## Critical restrictions

The `jarvis-auth` function verifies identity and returns USER/OWNER. The
separate `jarvis-storage` function repeats Google token validation and rejects
every identity except the configured OWNER. It performs only bounded
text-file write/read/list operations against the configured private bucket.
The Storage service-role credential is read only from server-side environment.
These functions do not expose SQL, database administration, remote shell, or
general server execution. Those APIs require separate Edge Functions that
repeat Google-token verification and enforce a narrow server-side allowlist.
Never accept raw SQL or arbitrary shell commands from the LLM or desktop.
Use dedicated database RPCs and narrowly scoped server-agent jobs. Require
explicit user confirmation for destructive operations and write audit events.

## Deployment and configuration status

Adding this code to GitHub does not deploy it or configure secrets. Until the functions are deployed, the private bucket is created, and all
secrets are set, remote authentication/storage are unavailable and
administrative access must remain disabled.
