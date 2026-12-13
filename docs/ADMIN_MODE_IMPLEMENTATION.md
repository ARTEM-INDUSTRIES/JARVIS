# Admin Mode implementation status

## Phase 1 — Admin Core primitives

Branch: `feat/admin-mode`

Implemented:
- `admin_core.py`: explicit USER/OWNER roles, in-memory owner sessions, expiry and logout.
- First-owner enrollment is one-time within the lifetime of the session manager; an existing owner subject cannot be silently replaced.
- Owner identity is compared by immutable identity subject, not display name or email.
- `AdminPolicy` denies unknown permissions and checks the active owner session at the point of use.
- `AdminAuditLog` writes structured JSONL events with restrictive file permissions and without session tokens.
- `tests/test_admin_core.py`: tests for default USER role, enrollment, identity mismatch, expiry, logout, policy enforcement and audit log behavior.

## Security boundary and known gaps

This is a foundation, not a complete authentication feature:
- Google OAuth/OIDC is not implemented yet. Only a trusted authentication adapter may call `start_owner_session`, and it must validate the ID token (signature, issuer, audience, expiry, nonce and state) before passing the subject.
- Owner enrollment is currently in memory and is not persistent across application restarts. A protected, recoverable local owner-identity store must be implemented before release.
- The core is not yet wired into `jarvis_ui.py`, QML, `JarvisStorage`, or voice commands.
- Face verification has not been selected or implemented.
- Audit-log append-only behavior is application-level; it is not tamper-proof against a local OS administrator.

Do not expose `start_owner_session` to QML, the LLM, ordinary agent tools, or arbitrary IPC. The next integration step must provide a narrow trusted auth adapter and invoke policy checks inside each privileged Python service method.

## Verification

Automated tests have been added but have not yet been executed in the target application environment. Run:

```bash
python -m unittest tests.test_admin_core tests.test_jarvis_storage
```
