# Admin Mode implementation status

## Phase 1 — Admin Core and initial UI integration

Branch: `feat/google-admin-auth`

Implemented:
- `admin_core.py`: explicit USER/OWNER roles, in-memory owner sessions, expiry and logout.
- First-owner enrollment is one-time within the lifetime of the session manager; an existing owner subject cannot be silently replaced.
- Owner identity is compared by immutable identity subject, not display name or email.
- `AdminPolicy` denies unknown permissions and checks the active owner session at the point of use.
- `AdminAuditLog` writes structured JSONL events with restrictive file permissions and without session tokens.
- `tests/test_admin_core.py`: tests for default USER role, enrollment, identity mismatch, expiry, logout, policy enforcement and audit log behavior.
- `admin_controller.py`: Qt-facing controller; grants OWNER only after the trusted Google OIDC adapter verifies the identity and the subject matches the pinned owner.\n- `google_oidc.py`: Google ID-token verification using `google-auth` (signature, issuer, audience and expiry); returns the stable OIDC `sub`.\n- `tests/test_google_oidc.py`: verifies accepted identity claims and rejection paths.\n- `jarvis_ui.py` exposes the controller to QML; `ui/qml/Desktop.qml` includes the first Admin Center screen.\n- `google-auth` is declared in runtime and CI dependencies.

## Security boundary and known gaps

This is a foundation, not a complete authentication feature:
- Google desktop sign-in now uses Authorization Code + PKCE, a random loopback callback port, state validation, nonce binding, and google-auth ID-token signature/issuer/audience/expiry validation.
- Only the stable Google OIDC sub is persisted in the OS credential store via keyring. OAuth codes and tokens are not persisted. Sign-in fails closed if a supported OS keyring backend is unavailable.
- First-run bootstrap: the first successfully verified Google account that completes sign-in is pinned as the owner on that computer. Treat initial device setup as a trusted local action; later accounts cannot replace the pinned subject.
- The Google client ID is read from JARVIS_GOOGLE_CLIENT_ID, loaded from the local .env file. Create an OAuth client of type Desktop app in Google Cloud Console. No client secret is embedded in the desktop app.
- Face recognition and two-step recovery remain out of scope for this release. Owner sessions remain in-memory and expire according to AdminSessionManager TTL.
- The status and sign-in controls are wired into both Desktop and Mobile settings QML. Privileged services, `JarvisStorage`, and voice commands are not yet wired to policy checks.
- Face verification is intentionally excluded from the first version. Two-step account recovery is deferred to a later phase.
- Audit-log append-only behavior is application-level; it is not tamper-proof against a local OS administrator.

Do not expose `start_owner_session` to QML, the LLM, ordinary agent tools, or arbitrary IPC. Every privileged Python service method must independently invoke policy checks before performing its operation.

## Verification

Automated tests have been added but have not yet been executed in the target application environment. CI now installs `google-auth` and compiles the new modules. Run locally:

```bash
python -m unittest discover -s tests -p 'test_*.py'
```


## Google OAuth setup

1. Create a Google Cloud OAuth client with application type Desktop app and enable the consent screen.
2. Copy the client ID into the local, untracked `.env` file as `JARVIS_GOOGLE_CLIENT_ID=...` (see `.env.example`).
3. Install dependencies with `pip install -r requirements.txt` so the OS keyring and Google verification libraries are available.
4. Launch JARVIS and use Settings → Admin Mode → Sign in with Google. The first verified account is pinned as the owner for this device.
5. Do not copy `.env` into the repository or share OAuth tokens. The app stores only the immutable owner subject in the OS credential store.
