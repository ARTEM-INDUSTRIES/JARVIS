# Jarvis release matrix

| Target | GitHub Actions runner | Artifact | Build tool |
|---|---|---|---|
| Linux x86_64 | `ubuntu-22.04` | `Jarvis-Linux-x86_64.AppImage` | PyInstaller `--onefile` + AppImageTool |
| Windows x64 | `windows-2022` | `Jarvis-Windows-x64.zip` (contains `Jarvis.exe` and runtime files) | `pyside6-deploy` / Nuitka + MSVC 2022 |
| Android ARM64 | `ubuntu-22.04` | `Jarvis-Android-arm64-debug.apk` | `pyside6-android-deploy` 6.12.1 + Buildozer |

A release tag `v*` builds all three targets. GitHub Release publication only runs when all three platform builds succeed. Windows is explicitly included as a supported release target.

## Windows notes

- Build uses GitHub-hosted `windows-2022` and Visual Studio 2022 MSVC.
- `dumpbin` must be available in PATH; `ilammy/msvc-dev-cmd@v1` initializes the toolchain.
- Qt's `pyside6-deploy` produces a standalone `.dist` directory containing the `.exe` and runtime files. The CI compresses the complete directory into a ZIP so users do not receive a nonfunctional EXE without its DLLs/plugins.
- The build prefers `jarvis_ui.py` as the QML GUI entry point and falls back to `buddy.py` if absent.

## Android notes

- Build uses Linux host, JDK 17+, Android NDK r28c and `pyside6-android-deploy`.
- ARM64 only in this pipeline; debug-signed APK is for testing/sideloading, not Play Store publication.
- Android build is independent of the desktop Windows build.
