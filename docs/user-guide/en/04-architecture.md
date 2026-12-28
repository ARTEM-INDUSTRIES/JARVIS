# JARVIS Architecture

This document provides a high-level overview of the main parts of the repository.

## Overview

~~~text
User
    |
    v
PySide6 / QML interface
    |
    v
Application logic and Brain
    |
    +-- Speech recognition and wake-word detection
    +-- Ollama / language model
    +-- Piper text-to-speech
    +-- Agent tools
             |
             +-- Web search
             +-- Permitted file operations
             +-- Supported system operations
                       |
                       v
                platform_adapter.py
~~~

This is a conceptual overview, not an exhaustive diagram of every call or execution path.

## Main Files and Directories

| Path | Purpose |
|---|---|
| \`jarvis_ui.py\` | Main entry point for the desktop GUI |
| \`buddy.py\` | Compatibility/legacy entry point |
| \`brain.py\` | Conversation logic and voice interaction handling |
| \`agent_tools.py\` | Agent tools for files, web access, and supported system operations |
| \`platform_adapter.py\` | Adapts capabilities to the operating system |
| \`jarvis_remote_api.py\` | API for a remote or primary instance |
| \`ui/qml/\` | QML interfaces |
| \`android_app/\` | Android client and build files |
| \`commands/\` | YAML assistant commands |
| \`scripts/\` | Build and verification scripts |
| \`.github/workflows/\` | CI and automated builds |
| \`tests/\` | Automated tests |

## Component Responsibilities

### User Interface

PySide6 provides Qt integration, while QML defines visual components. Keep business logic in Python rather than moving it into QML.

### Conversation Logic

\`brain.py\` coordinates conversations and voice interaction. Long-running operations must not block the GUI thread.

### Tools

\`agent_tools.py\` exposes actions available to the model. Do not broaden file permissions or access to system commands without approval.

### Platform Adaptation

Place operating-system-specific code in \`platform_adapter.py\`. Shared modules must not assume that Linux commands, Windows APIs, or desktop services are available on Android.

## Security and Compatibility

- Keep release code compatible with Python 3.11.
- Do not add unrestricted shell, system-service, or package-manager access to Android.
- Do not broaden file-tool permissions without explicit approval.
- Never commit keys, tokens, passwords, personal data, or local file paths.
- Do not modify \`backups/\` or \`.backups/\`.
- Treat web pages, downloaded files, and model output as untrusted data.

Continue with [Contributing to JARVIS](05-development.md) and the repository's [contribution rules](../../../CONTRIBUTING.md).
