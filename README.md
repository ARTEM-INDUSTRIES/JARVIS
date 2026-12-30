# JARVIS

**A cross-platform voice-controlled AI assistant for desktop and Android.**

JARVIS is a personal assistant project built with Python and PySide6. It combines a graphical interface, wake-word activation, speech recognition, a language model, web search, text-to-speech, and tools for working with files and the host system.

The project currently targets **Linux x86_64**, **Windows x64**, and **Android ARM64**. Platform capabilities differ: Android runs with a restricted environment and does not expose the desktop shell or service-management tools.

> **Development status:** JARVIS is under active development. Release builds may be marked as pre-releases and should be treated as experimental. Back up important data before testing tools that can modify files or system settings.

## Contents

- [Features](#features)
- [Platform support](#platform-support)
- [Download](#download)
- [How JARVIS works](#how-jarvis-works)
- [Requirements](#requirements)
- [Run from source](#run-from-source)
- [Configuration](#configuration)
- [Safety and permissions](#safety-and-permissions)
- [Build](#build)
- [Releases and CI/CD](#releases-and-cicd)
- [Project structure](#project-structure)
- [Troubleshooting](#troubleshooting)
- [Contributing](#contributing)
- [License](#license)

## Features

- **Wake-word activation** — activate the assistant by saying the configured phrase (the default is `hey jarvis`).
- **Voice interaction** — speech recognition, LLM-generated answers, and spoken responses.
- **General questions** — ask questions and receive answers from the configured language model.
- **Web search** — search the web and open public pages through the assistant's tools.
- **YAML web commands** — create `type: web` commands with a required `url` field to open any configured HTTP(S) page in a new browser tab. Example commands for YouTube and YouTube Music are included in `commands/`.
- **File operations** — list, search, read, write, and edit files in the permitted workspace/project locations.
- **Computer tools** — run supported commands and interact with services or package managers on supported desktop platforms, subject to platform capabilities and permissions.
- **Desktop controls** — manage the assistant and microphone listening from the application interface.
- **Configurable models and voice** — adjust the language model, speech-recognition model, Piper voice, and assistant personality.
- **Morning Show** — a YAML-triggered spoken briefing with OpenWeatherMap weather, clothing advice, and headlines from configured RSS/Atom feeds.
- **To-Do List** — a persistent task list with voice commands, a desktop window, and a mobile modal synchronized through the authenticated Jarvis Core API.
- **Cross-platform architecture** — platform-specific operations are isolated behind a platform adapter.

Some features depend on the operating system, installed services, model availability, and configuration. See [Platform support](#platform-support).

## Platform support

| Platform | Release artifact | Status and notes |
|---|---|---|
| Linux x86_64 | `Jarvis-Linux-x86_64.AppImage` | Desktop build. Uses the Linux platform adapter. |
| Windows x64 | `Jarvis-Windows-x64.zip` | Standalone application package. Extract the complete ZIP before launching `Jarvis.exe`; keep the accompanying runtime files together. |
| Android ARM64 | `Jarvis-Android-arm64-debug.apk` | Debug APK for testing/sideloading. Not a Play Store release. Android has restricted system-tool access. |

The Android build does not provide arbitrary shell access, desktop service control, or desktop package-manager operations. For computer-management tasks from Android, the application may need to connect to a Jarvis Core running on a desktop.

## Download and install

The installers support two source channels:

- **Stable (default):** installs the current `main` branch.
- **Latest pre-release:** pass `--pre-release` to install the newest published GitHub Pre-release. Draft releases are ignored. If no pre-release is available, the installer stops with an error instead of silently installing stable.

The scripts download the source, install Python dependencies and the Piper voices, and create a platform launcher. They do **not** install Ollama or download the language model.

**Linux / macOS (Bash)**

Stable:
```bash
curl -fsSL https://raw.githubusercontent.com/ARTEM-INDUSTRIES/JARVIS/main/install.sh | bash
```

Latest pre-release:
```bash
curl -fsSL https://raw.githubusercontent.com/ARTEM-INDUSTRIES/JARVIS/main/install.sh | bash -s -- --pre-release
```

When piping a script into Bash, use Bash's `-s` option to read the script from standard input. The `--` ends Bash's own options; everything after it is passed to the installer as arguments. The installer itself accepts `--pre-release` and `--help`.

On Linux, the installer supports automatic PortAudio installation through `pacman`, `apt-get`, or `dnf`; it may ask for `sudo`. On other distributions, install PortAudio with your package manager if it is missing. Python 3.11 or newer, `curl`, and `awk` are required. The script creates or updates `.venv`, installs Python dependencies, and downloads the wake-word and Piper voice models. Python 3 is additionally required when resolving a pre-release.

**Windows 10/11 — PowerShell**

Stable (direct execution from the pipeline):
```powershell
irm https://raw.githubusercontent.com/ARTEM-INDUSTRIES/JARVIS/main/install.ps1 | iex
```

Latest pre-release (download the script to a temporary file so PowerShell can pass it arguments):
```powershell
$Installer = Join-Path $env:TEMP 'jarvis-install.ps1'
try {
    Invoke-WebRequest 'https://raw.githubusercontent.com/ARTEM-INDUSTRIES/JARVIS/main/install.ps1' -OutFile $Installer
    & $Installer --pre-release
}
finally {
    Remove-Item $Installer -Force -ErrorAction SilentlyContinue
}
```

PowerShell's `iex` pipeline form does not provide a straightforward way to pass arguments to the script being evaluated. Invoking the downloaded `.ps1` file directly is the reliable equivalent of Bash's `bash -s -- --pre-release`.

The Windows installer requires **64-bit Python 3.11**. It first looks for an existing Python installation and can attempt a per-user installation through `winget`; otherwise, install Python 3.11 (64-bit) from [python.org](https://www.python.org/downloads/) and rerun the command. It creates a fresh virtual environment, installs dependencies, and downloads the voice and wake-word models. The Windows source installer is still being validated on different Windows configurations; if it fails, open an issue and include the full PowerShell error output.

Default installation locations:
- Linux/macOS: `~/Jarvis`
- Windows: `%LOCALAPPDATA%\\Jarvis`

Both installers preserve an existing `config.yaml`. The Windows installer creates a clean virtual environment because Windows virtual environments contain absolute paths. On Linux, the existing environment is reused when it is still valid at the installation path and recreated if it has been relocated. JARVIS workspace data and vault keys remain outside the installation directory and are not removed. You can also launch manually with `run.sh` or `run.ps1`.

After installation, install [Ollama](https://ollama.com) separately and download the recommended model:
```bash
ollama pull qwen3:8b
```

Only download installation scripts from this repository. Because releases are experimental, review release notes before upgrading.

## How JARVIS works

At a high level, the assistant connects these components:

```text
Microphone
   │
   ▼
Wake-word detection
   │
   ▼
Speech recognition
   │
   ▼
Language model ─────── Web search / assistant tools
   │                         │
   ▼                         ▼
Response generation     Files / platform operations
   │
   ▼
Text-to-speech
   │
   ▼
Speakers
```

The desktop interface is implemented with PySide6 and QML. The assistant logic and tool implementations are kept separate from platform-specific behavior. The Android client has its own entry point and backend, with a more restrictive capability set.

## Requirements

### Running a release build

- A supported 64-bit platform (Linux x86_64, Windows x64, or Android ARM64).
- A working microphone and audio output for voice interaction.
- **Ollama** installed and running (the default endpoint is `http://localhost:11434`).
- A language model with **tool-calling support** available in Ollama. **Qwen3 8B (`qwen3:8b`) is the recommended default and the model used by the default configuration.**
- Internet access for web search and any model or asset downloads that have not already been installed.

JARVIS relies on model tool calling to use its tools, including filesystem operations. A model that can only generate ordinary text is not sufficient for these features. You may choose another Ollama model, but it must support tool/function calling and its exact Ollama model name must be set in `llm.model` in `config.yaml`.

The installer downloads the Russian Piper voice model automatically. The exact resource requirements depend on the selected language model and speech models. Larger local models require more memory and storage.

### Running from source

- Python **3.11 or newer** is required by the Linux source installer. The Windows `install.ps1` installer currently requires **64-bit Python 3.11**. CI release builds are currently validated with Python **3.11**.
- Git.
- The Python dependencies listed in `desktop-build-requirements.txt` for desktop development/building.
- A supported Qt/PySide6 environment.
- Any external model runtime and model assets required by your configuration.

## Run from source

1. Clone the repository:

   ```bash
   git clone https://github.com/artemkolba321-spec/JARVIS.git
   cd JARVIS
   ```

2. Create and activate a virtual environment:

   **Linux**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

   **Windows PowerShell**
   ```powershell
   py -3.11 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

3. Install desktop dependencies:

   ```bash
   python -m pip install --upgrade pip
   python -m pip install -r desktop-build-requirements.txt
   ```

4. Review `config.yaml` and make sure the services and model assets referenced by your configuration are installed.

5. Start the application using the current desktop entry point:

   ```bash
   python jarvis_ui.py
   ```

   If you are working with the compatibility/legacy entry point, use:

   ```bash
   python buddy.py
   ```

The Android client is maintained separately under `android_app/`; see [Build](#build) for the automated Android build pipeline.

## Encrypted folders

New JARVIS vaults are encrypted with AES-256-GCM using a random, unique key per vault. The key is generated automatically and stored in JARVIS's workspace at `~/JarvisWorkspace/.jarvis_vault_keys/`. The directory and key files are created with owner-only permissions where the operating system supports POSIX permissions. Encryption and decryption in the normal JARVIS UI do not ask for a password.

Keep this hidden key directory with the matching `.jvault` files. Back it up securely and copy it when migrating the workspace to another computer. Anyone who obtains both the vault and its key file can decrypt the data; this is convenient local key management, not protection against someone who has access to the same user account or a copy of the complete workspace. If the key directory is lost, the corresponding vault cannot be recovered.

Older password-based vaults remain supported by the legacy password APIs. Intermediate builds that stored keys in the OS credential store are also supported when their credential-store entries still exist.

Encryption preserves the original source folder/file. Keep it or another backup until you have successfully restored and checked the vault.

## Configuration

JARVIS settings are managed through the application interface. The application synchronizes these settings with `config.yaml` automatically; users should not need to edit that file manually.

The main configuration file is [`config.yaml`](config.yaml). It stores the settings managed by the interface, including:

- **Wake word:** configured phrases and detection threshold.
- **Audio:** input/output devices, speech threshold, silence duration, and listening limits.
- **Speech recognition:** model, language, device, and compute type.
- **Language model:** Ollama endpoint, model name, temperature, conversation history, and related options.

### YAML Web Commands

Browser pages are configured like other voice commands in `commands/*.yaml`. A web command must include a valid `http://` or `https://` URL:

```yaml
name: youtube_music
type: web
triggers:
  - открой музыку
  - открой youtube music
url: https://music.youtube.com/
```

Add or edit a YAML file, then reload/restart JARVIS so it loads the command. The URL is taken from the YAML file; JARVIS does not guess or search for a destination. Browser launching is supported on Linux and Windows. Android reports that desktop browser launching is unavailable.

Command matching uses RapidFuzz similarity scores over nearby word windows. The initial thresholds are 88% for `voice` and `show`, and 85% for `web`. If two different commands score within 3 points of each other, JARVIS leaves the phrase unmatched instead of guessing. The `job`, `terminate`, and `shutdown` types require an exact trigger match so a transcription error cannot unexpectedly start a process or stop the assistant.
### Weather and Morning Show

Configure the OpenWeatherMap API key, city, and temperature units in the JARVIS settings interface. The API key is stored in a per-user local secrets file outside the repository; the city and units are synchronized with `config.yaml`. Add RSS/Atom feed URLs to `news.sources` in `config.yaml` to include headlines in the Morning Show. The sample command is `commands/morning_show.yaml`; say “включи утреннее шоу” to run it. Fahrenheit (`imperial`) is the default; choose Celsius (`metric`) in settings if preferred. The settings indicator confirms only that the key was saved locally; it does not verify that OpenWeatherMap has activated or accepted it. The first weather request checks the key and reports a specific safe error (for example, rejected key, city not found, rate limit, or connection timeout). A newly created key may take time to become active.

### To-Do List

The To-Do List stores tasks locally in the per-user application data directory (`tasks.json`). On desktop, the task list opens in a separate window; in the Android companion, it opens in a modal that closes when the user taps outside it. Both interfaces use the same task store on Jarvis Core. The Android companion accesses it through the authenticated `/v1/todo` API on the trusted LAN/VPN connection; do not expose that API to the public Internet.

Voice commands supported by the desktop assistant:

- “Что у меня в To-Do List?” — open and read the task list.
- “Добавь задачу: название” — add a task.
- “Убери задачу: название” — permanently delete a task.
- “Отметь задачу название выполненной” — mark it complete.
- “Отмени задачу название” — clear its completed status without deleting it.

The Android companion can open the same list from its **Задачи** button or by sending a supported To-Do phrase in chat.

### Text-to-speech

Desktop voice output uses **Piper TTS** with the configured Russian voice (`ru_RU-ruslan-medium` by default). The installer downloads the ONNX voice and its JSON configuration into `voices/`; synthesis runs locally on the CPU. An Internet connection is required during installation for the voice download, but not for subsequent speech synthesis.

### Required language model

The recommended model is **Qwen3 8B**. Install it through Ollama:

```bash
ollama pull qwen3:8b
```

If Ollama is installed and is not already responding, JARVIS attempts to start `ollama serve` in the background. Install Ollama separately and download the selected model with `ollama pull qwen3:8b` before first use. If you use another model, select it in the JARVIS application interface in the language-model settings. JARVIS will synchronize the selected model with `config.yaml` automatically; do not edit the configuration file manually for this.

Any alternative model **must support tool/function calling through Ollama**. JARVIS needs this capability to invoke its tools, including tools for interacting with the filesystem. A model that only generates ordinary text is not sufficient for full JARVIS functionality.
- **Text-to-speech:** voice model and speaking speed.
- **Assistant personality:** language, tone, and behavior instructions.

Make a backup before editing configuration. Some settings are applied only after restarting JARVIS. Do not commit personal paths, private credentials, API tokens, or other secrets.

## Safety and permissions

JARVIS can interact with files and, on supported desktop platforms, run commands and manage selected system resources. These capabilities are powerful and should be used carefully.

- File tools are restricted to the configured project directory and the user's `JarvisWorkspace` locations.
- Android intentionally does not expose a general-purpose shell, desktop service manager, or package manager.
- System-level changes, package installation/removal, and service operations may require operating-system permissions.
- Review commands and file changes before approving or relying on them.
- Test new or experimental builds with non-critical data and keep backups.
- Never run the application with elevated privileges unless a specific, understood task requires it.
- Treat model output and web content as untrusted input. Do not blindly execute commands suggested by an AI model.

## Build

Release builds are automated with GitHub Actions. The current build matrix is documented in [`BUILD_MATRIX.md`](BUILD_MATRIX.md).

### Linux AppImage

The Linux workflow uses Ubuntu 22.04, Python 3.11, PyInstaller in one-file mode, and AppImageTool. The resulting AppImage contains a single self-extracting Jarvis executable with its Python, Qt/PySide6, QML, and Piper TTS runtime. The Russian Piper voice is bundled with the AppImage and copied into the user's config directory on first launch.

The main build script is:

```bash
bash scripts/build_appimage.sh
```

### Windows standalone ZIP

The Windows workflow uses Windows Server 2022 and the Visual Studio 2022 MSVC toolchain. It runs:

```powershell
.\scripts\build_windows.ps1
```

The output is `dist/release/Jarvis-Windows-x64.zip`. The ZIP contains the executable and its runtime files; distribute the whole archive, not the EXE by itself.

### Android ARM64 APK

The Android workflow uses Ubuntu 22.04, JDK 17, PySide6 Android deployment tooling, and the Android SDK/NDK toolchain. The build script is:

```bash
bash android_app/build-apk.sh
```

The current pipeline produces a debug APK for ARM64 testing/sideloading.

## Releases and CI/CD

The GitHub Actions workflow builds the supported platform artifacts and publishes a GitHub Release for version tags matching `v*`.

The release pipeline is designed to:

1. Validate the source and build Linux, Windows, and Android targets.
2. Stop before publication if any required platform build fails.
3. Collect the artifacts produced by the successful build jobs.
4. Create or update the GitHub Release for the version tag and attach the platform files.

Use version tags such as `v0.2.0` for release builds. Release notes are generated from categorized commit subjects:

| Commit prefix | Release notes section |
|---|---|
| `feat:` | Added |
| `fix:` | Fixed |
| `improve:` | Improved |
| `perf:` | Improved |

See [CONTRIBUTING.md](CONTRIBUTING.md) for branch and commit conventions.

## Project structure

| Path | Purpose |
|---|---|
| `jarvis_ui.py` | Current desktop GUI entry point |
| `buddy.py` | Compatibility/legacy application entry point |
| `brain.py` | Assistant conversation and voice-processing logic |
| `agent_tools.py` | File, web, command, service, and package-manager tools |
| `weather.py` | OpenWeatherMap client and local API-key storage |
| `platform_adapter.py` | OS detection and platform-specific capabilities/command handling |
| `jarvis_remote_api.py` | Remote/core API functionality |
| `eyes.py` | Legacy animated-eyes interface component |
| `config.yaml` | Main assistant configuration |
| `ui/qml/` | Desktop and mobile QML interface |
| `android_app/` | Android application, backend, QML, and build configuration |
| `scripts/` | Validation and desktop packaging scripts |
| `.github/workflows/` | GitHub Actions workflows |
| `BUILD_MATRIX.md` | Supported release targets and build details |

## Troubleshooting

### Windows ZIP contains another ZIP

The expected release archive is `Jarvis-Windows-x64.zip`. Extract it once. The extracted directory should contain `Jarvis.exe` and the accompanying runtime files. If you see another ZIP instead of the application files, verify that you downloaded the asset named `Jarvis-Windows-x64.zip` from this repository's Releases page and report the release version and archive listing in an issue.

### JARVIS cannot hear the wake word

- Check that the correct microphone is selected in the operating system and JARVIS configuration.
- Check the configured wake-word name and detection threshold.
- Make sure another application is not exclusively using the microphone.
- Restart JARVIS after changing audio or wake-word settings.

### Language model is unavailable

- Confirm that Ollama is installed. JARVIS normally starts it automatically; if model startup fails, check the JARVIS logs and Ollama installation.
- Check the selected model and Ollama endpoint in JARVIS application settings. The interface synchronizes these values with `config.yaml`.
- Make sure the model has been downloaded, for example with `ollama pull qwen3:8b`.
- If you selected a model other than Qwen3 8B, verify that it supports tool/function calling through Ollama; without this capability, JARVIS tools such as filesystem operations will not work correctly.

### A tool is unavailable on the current OS

Check the platform capability information. Some tools are intentionally unavailable on Android and may depend on installed utilities or permissions on Linux and Windows.

### Build fails

- Read the first failing step in the GitHub Actions log.
- Check that the required build dependencies and toolchain versions match the workflow.
- For Windows, verify that the MSVC environment is initialized and `dumpbin` is available.
- For Android, check the JDK, SDK/NDK provisioning, and PySide6 Android deployment logs.

## Service integrations

JARVIS has an initial integration layer for GitHub, Gmail API, Trello, and generic IMAP/SMTP mail providers. See [integration setup and security notes](docs/integrations.md) for credential storage, supported operations, and current limitations. Credentials are stored in the operating-system keyring, not in `config.yaml`.

## Contributing

Contributions, bug reports, and suggestions are welcome. Before opening a pull request, read [`CONTRIBUTING.md`](CONTRIBUTING.md) and follow the project's branch, commit, and code-quality conventions.

## License

This project is distributed under the license in [`LICENSE`](LICENSE).


## MCP Client

JARVIS can connect to trusted third-party MCP servers as a client over STDIO and Streamable HTTP. It does not expose an MCP server. Each OS user gets a separate `config.yaml` downloaded directly from the repository on first use; personal edits are kept outside the repository. See [MCP Client configuration and usage](docs/mcp-client.md).
