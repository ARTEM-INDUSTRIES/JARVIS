# JARVIS release build matrix

| Target | GitHub Actions runner | Artifact | Build tool |
|---|---|---|---|
| Linux x86_64 | `ubuntu-22.04` | `Jarvis-Linux-x86_64.AppImage` | PyInstaller onedir + AppImageTool |
| Windows x64 | `windows-2022` | `Jarvis-Windows-x64.zip` | PyInstaller onedir |
| Android ARM64 | `ubuntu-22.04` | `Jarvis-Android-arm64-debug.apk` | PySide6 Android deploy + Buildozer |

A release tag `v*` builds all three targets. GitHub Release publication only runs when all three platform builds succeed.

## Desktop build notes

- Linux and Windows desktop releases use the same `JARVIS.spec` PyInstaller configuration and Python 3.11.
- PyInstaller uses `onedir` mode. This is intentional: Qt/QML plugins and native audio/ML libraries are more reliable as a directory bundle than as a self-extracting one-file executable.
- The Windows ZIP contains `Jarvis.exe` and its complete `_internal` runtime directory. Extract the entire archive before launching.
- The Linux AppImage wraps the PyInstaller onedir directory. The first launch copies the bundled default `config.yaml` to the user's `~/.config/jarvis/config.yaml`; existing user settings are preserved.
- PySide6 is still the application's GUI runtime and is bundled by PyInstaller. End users do not need to install Python, PySide6, or Qt separately.
- Linux builds still require compatible system libraries (audio/desktop integration) on the target distribution.

## Android notes

- Android remains a separate build and is not packaged with desktop PyInstaller.
- Build uses Linux host, JDK 17+, Android NDK r28c and `pyside6-android-deploy`.
- ARM64 only in this pipeline; debug-signed APK is for testing/sideloading, not Play Store publication.
