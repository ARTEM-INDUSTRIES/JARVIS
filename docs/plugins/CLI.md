# JARVIS Plugin CLI

The Go executable exposes plugin and runtime commands and forwards them to the shared Python plugin manager. The adapters live in `cmd/jarvis/cli_commands/`; the implementation remains in `jarvis_plugins/cli.py`.

## Build and install

From the repository root, install the Python backend into a virtual environment:

```bash
python -m venv .venv
# Linux/macOS
source .venv/bin/activate
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e .
```

Build the Go executable:

```bash
go build -o jarvis ./cmd/jarvis
```

On Windows, use `go build -o jarvis.exe ./cmd/jarvis`.

The Go adapter automatically looks for Python in `JARVIS_PYTHON`, the repository `.venv`, then `python3`/`python` on PATH. If Python is installed in a custom location, set `JARVIS_PYTHON` to its executable path. The Python package must be installed with `python -m pip install -e .`.

## Commands

```bash
jarvis plugin --help
jarvis plugin init ./hello-plugin --name "Hello Plugin" --type custom --runtime lua
jarvis plugin validate ./hello-plugin
jarvis plugin build ./hello-plugin
jarvis plugin install ./hello-plugin.jarvis
jarvis plugin permissions local.hello-plugin
jarvis plugin grant local.hello-plugin voice.speak
jarvis plugin list
jarvis plugin run ./hello-plugin
jarvis runtime list
jarvis runtime info lua
```

Use `jarvis plugin COMMAND --help` for command-specific options. The CLI returns the Python command's exit code and forwards standard input, output, and error streams, so interactive dependency/permission confirmations continue to work in the terminal.

## Permission safety

Installation does not implicitly grant plugin permissions. Review requested permissions with `jarvis plugin permissions ID`, then grant selected capabilities using `jarvis plugin grant ID PERMISSION...`. Running a plugin with missing permissions prompts for confirmation in an interactive terminal; non-interactive execution stops and explains how to grant permissions explicitly. `--grant-permissions` is an explicit opt-in to grant every permission declared by that plugin.

## Direct Python fallback

For development or troubleshooting, run the same backend directly:

```bash
python -m jarvis_plugins plugin --help
python -m jarvis_plugins runtime list
```

The Go command adapter is intentionally thin: plugin lifecycle, package validation, dependency handling, permissions, and runtime management remain implemented once in `jarvis_plugins/`.
