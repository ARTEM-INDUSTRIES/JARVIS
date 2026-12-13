# Admin Mode implementation status

## Phase 1 — Admin Core and initial UI integration

Branch: `feat/admin-mode`

Implemented:
- `admin_core.py`: explicit USER/OWNER roles, in-memory owner sessions, expiry and logout.
- First-owner enrollment is one-time within the lifetime of the session manager; an existing owner subject cannot be silently replaced.
- Owner identity is compared by immutable identity subject, not display name or email.
- `AdminPolicy` denies unknown permissions and checks the active owner session at the point of use.
- `AdminAuditLog` writes structured JSONL events with restrictive file permissions and without session tokens.
- `tests/test_admin_core.py`: tests for default USER role, enrollment, identity mismatch, expiry, logout, policy enforcement and audit log behavior.\n- `admin_controller.py`: narrow Qt-facing status/controller boundary; it never grants OWNER from a UI event.\n- `google_oidc.py`: Google ID-token verification using `google-auth` (signature, issuer, audience and expiry); returns the stable OIDC `sub`.\n- `tests/test_google_oidc.py`: verifies accepted identity claims and rejection paths.\n- `jarvis_ui.py` exposes the controller to QML; `ui/qml/Desktop.qml` includes the first Admin Center screen.\n- `google-auth` is declared in runtime and CI dependencies.

## Security boundary and known gaps

This is a foundation, not a complete authentication feature:
- The Google ID-token verification helper exists, but the browser Authorization Code + PKCE flow, callback listener, state/nonce binding and token lifecycle are not implemented yet. The Admin Center therefore keeps OWNER disabled and does not claim that sign-in works.
- Owner enrollment is currently in memory and is not persistent across application restarts. A protected OS-backed owner-identity store and an explicit safe first-owner bootstrap must be implemented before release.
- The initial status UI is wired into the desktop QML. Privileged services, `JarvisStorage`, and voice commands are not yet wired to policy checks.
- Face verification is intentionally excluded from the first version. Two-step account recovery is deferred to a later phase.
- Audit-log append-only behavior is application-level; it is not tamper-proof against a local OS administrator.

Do not expose `start_owner_session` to QML, the LLM, ordinary agent tools, or arbitrary IPC. The next integration step must provide a narrow trusted auth adapter and invoke policy checks inside each privileged Python service method.

## Verification

Automated tests have been added but have not yet been executed in the target application environment. CI now installs `google-auth` and compiles the new modules. Run locally:

```bash
python -m unittest discover -s tests -p 'test_*.py'
```
