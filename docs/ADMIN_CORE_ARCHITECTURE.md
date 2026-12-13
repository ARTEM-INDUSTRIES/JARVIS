# JARVIS Admin Core — Architecture Proposal

**Status:** Proposed foundation (Phase 0)  
**Branch:** `feat/admin-core-foundation`  
**Scope:** Design only. No runtime behavior or existing assistant features are changed by this document.

## 1. Goals

Build an owner-only administrative area inside the existing JARVIS desktop application. Preserve the current PySide6/QML application and Python assistant core; add security boundaries before adding privileged capabilities.

Initial administrative capabilities planned:
- Owner identity and session management.
- Security status and audit log.
- File manager for explicitly selected JARVIS storage locations.
- Secure Vault for password-based file/folder encryption.
- Later: database and server management, each behind separate permissions and confirmations.

Non-goals for the first milestone:
- Publicly exposed admin website or remote administration.
- Arbitrary root/administrator shell access.
- Multiple administrators.
- Touch ID (future optional authenticator, not a dependency).

## 2. Existing project facts

The current application is a Python desktop assistant using PySide6 and QML. `jarvis_ui.py` is the current GUI entry point; `brain.py` owns the voice loop and calls `agent_tools.py`; `command_manager.py` loads YAML-defined voice/job commands; `platform_adapter.py` isolates some OS-specific behavior.

The current agent tools already expose file operations constrained to the project directory and `~/JarvisWorkspace`, as well as command, service, and package-manager tools. These tools are useful for ordinary assistant tasks but must **not** become the authorization boundary for administrator operations. A language model deciding to call a tool is not proof of owner identity.

The README currently documents Linux x86_64 and Windows x64 support. macOS is not currently listed as a supported target. Intel macOS compatibility must be validated separately; do not assume Apple Silicon is required, or that the current build already supports macOS.

## 3. Application shape

Keep the first admin interface in the existing desktop app:
- Add an Admin Center view to the QML UI.
- Expose a narrow Python service/controller to QML.
- Keep authentication, authorization, file operations, and cryptography in Python services, not in QML.
- Keep the privileged service local to the logged-in OS user. No network listener is needed for the first release.

Suggested package boundaries (names are provisional):

```text
jarvis_ui.py / QML
       |
       +---- ordinary assistant ---- brain.py ---- agent_tools.py
       |
       +---- Admin Center UI
                    |
              AdminController
                    |
          OwnerAuth / PolicyEngine
                    |
        +-----------+------------+
        |           |            |
    AuditLog    FileService   SecureVault
                                  |
                         Argon2id + AES-256-GCM
```

The admin controller must call narrowly scoped service methods. Do not route privileged operations through the LLM tool-call loop.

## 4. Owner enrollment and identity

### One-time owner claim
- On a fresh local installation, show an owner setup flow.
- The first owner is claimed only through this explicit setup flow, before the installation is considered initialized.
- Store a local `owner_initialized` marker and a stable owner subject identifier. Do not hard-code the developer's email or identity into this public repository.
- After setup, normal users cannot register themselves as owners. Re-enrollment requires a documented recovery process and local OS-user access.

### Google sign-in
- Use Google OpenID Connect / OAuth 2.0 Authorization Code flow with PKCE.
- Validate issuer, audience, signature, expiry, nonce, and verified email/subject.
- Pin the owner by immutable Google `sub` identifier, not by display name. Email can change.
- Never put a Google client secret in source control or the desktop binary. Use an appropriate public-client flow and locally configured client ID.
- Google sign-in identifies the account; it does not by itself grant owner status to any account.

### Face recognition
- Treat face recognition as a second identity check / convenience signal, not as sole proof of authorization.
- Enrollment must be explicit and consent-based. Prefer a local biometric template; do not upload face images or templates to Google.
- Require liveness / anti-spoof checks and a fallback recovery method. Ordinary webcam face matching can be fooled and can produce false accepts/rejects; it must not be described as equivalent to Apple's hardware-backed Face ID.
- Avoid retaining raw enrollment photos after template creation unless the owner explicitly opts in.
- Face matching should happen locally. A match is accepted only when the current Google identity is also the enrolled owner.

### Session policy
- Owner access requires both the pinned Google identity and successful local face verification in the same login session.
- A failed or unavailable factor leaves the app in USER mode; it must not silently downgrade to OWNER.
- Admin sessions expire after inactivity and are locked when the app is locked or the owner signs out.
- Require fresh confirmation for sensitive actions (decrypt, key changes, destructive deletes, server/database mutations).
- Provide a secure recovery path; never log passwords, OAuth tokens, face images, biometric templates, or encryption keys.

## 5. Authorization model

Use explicit permissions rather than a single unrestricted admin boolean. Initial roles:
- `USER`: ordinary assistant functionality.
- `OWNER`: owner-only Admin Center.

Future optional capabilities can be separated into permissions such as `files.read`, `files.write`, `vault.encrypt`, `vault.decrypt`, `database.manage`, and `server.manage`.

Every privileged service method checks authorization itself. Hiding a QML button is not access control. The model, prompts, YAML commands, and ordinary agent tools cannot grant permissions or create an owner session.

## 6. Secure Vault design

Initial cryptographic format:
- Password-based key derivation: Argon2id with a fresh random salt per encrypted object.
- Authenticated encryption: AES-256-GCM with a unique random nonce per encryption.
- Store a versioned header containing algorithm identifiers, KDF parameters, salt, nonce, and ciphertext/tag.
- Never store the password or derived key. Never reuse a nonce with the same key.
- Use a maintained cryptographic library; validate parameters and include test vectors and tamper tests.

For folders, use a well-defined archive/container format or encrypt each file with authenticated metadata. Preserve relative paths safely; reject traversal paths, symlinks, and special files unless deliberately supported. Do not delete the plaintext source until encryption has completed, the ciphertext has been verified, and the owner has confirmed the result. Decryption writes to a new destination by default and must not overwrite existing files silently.

Use chunked/streaming authenticated encryption for large files rather than loading entire files into memory. A format/version migration strategy is required before release.

## 7. Storage and audit

- Store local application state in the OS user's application-data directory, outside the Git checkout.
- Do not persist Google OAuth tokens on the desktop. Use short-lived in-memory ID tokens for server verification; the user signs in interactively again when the session expires.
- Store only the minimum owner metadata needed for verification.
- Keep an append-only, privacy-conscious audit log of admin actions (action, timestamp, outcome, object identifier); never include secret contents or passwords.
- Do not store encrypted files, face data, OAuth tokens, or local databases in the Git repository.

## 8. Admin Center navigation

Proposed first navigation:
1. Dashboard — JARVIS status and owner session status.
2. Owner & Security — linked Google identity, face enrollment status, session lock, recovery.
3. File Manager — allowed local folders and upload/import.
4. Secure Vault — encrypt/decrypt and encrypted-object inventory.
5. Audit Log — recent administrative events.

Database Manager and Server Manager are later phases. They must use separate least-privilege adapters and explicit confirmation; they are not part of the first implementation.

## 9. Delivery plan

### Phase 0 — Architecture (this document)
- Agree on scope, trust boundaries, platform targets, and recovery policy.

### Phase 1 — Admin shell (no privileged actions)
- Add QML Admin Center shell and owner setup state.
- Add authorization interfaces and test doubles.
- Add audit event model.
- Verify ordinary JARVIS behavior remains unchanged.

### Phase 2 — Owner authentication
- Implement Google OIDC with PKCE and immutable subject pinning.
- Add local face enrollment/verification after selecting and validating a liveness-capable implementation.
- Add session expiry, lock, and recovery tests.

### Phase 3 — Safe file operations
- Add file import/list/export within explicitly configured storage roots.
- Enforce path containment, file size limits, and safe overwrite behavior.

### Phase 4 — Secure Vault
- Implement versioned Argon2id + AES-256-GCM file format.
- Add large-file handling, integrity/tamper tests, wrong-password tests, crash-safety tests, and folder traversal tests.

### Phase 5 — Database/server modules
- Add only after the owner/authentication and audit foundations are stable.

## 10. Acceptance criteria for the first usable Admin Center

- A non-owner cannot open an owner session by changing UI state or asking the LLM.
- Google identity mismatch blocks owner access.
- Face mismatch, missing camera, or failed liveness blocks owner access without disabling ordinary USER mode.
- Admin service methods reject calls without a valid owner session.
- Owner sessions expire and lock as specified.
- No credentials or biometric data appear in logs or Git.
- Existing voice, QML, file workspace, and test functionality remains operational.
- The supported-platform matrix is updated only after actual CI/runtime validation, including Intel macOS if that target is pursued.
