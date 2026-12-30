# JARVIS Plugin CLI

The plugin CLI is distributed as a Python console application. Installing the project creates a real `jarvis` command (Windows: `jarvis.exe`) and reuses the same plugin manager as the JARVIS application.

## Requirements

- Python 3.11 or newer
- Lua 5.4 or newer to execute Lua plugins

## Install from a repository checkout

Run from the repository root.

### Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .
```

### Windows PowerShell

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e .
```

The editable install is intended for development: changes in the checkout are immediately available to the installed command. Reinstall after changing package metadata or dependencies.

For `jarvis plugin search --github`, install the optional GitHub dependency:

```bash
python -m pip install -e ".[github]"
```

Verify the installation:

```bash
jarvis --help
jarvis plugin --help
jarvis runtime --help
python -m jarvis_plugins --help
```

## Quick start

```bash
jarvis plugin init ./hello-plugin --name "Hello Plugin" --type custom --runtime lua
jarvis plugin validate ./hello-plugin
jarvis plugin build ./hello-plugin
jarvis plugin run ./hello-plugin
```

The build command prints the path to the generated `.jarvis` archive. Install it later with `jarvis plugin install ./hello-plugin.jarvis`.

## Command reference

| Command | Purpose |
|---|---|
| `jarvis plugin init PATH` | Create a plugin project and starter files |
| `jarvis plugin build PATH` | Build a `.jarvis` archive |
| `jarvis plugin validate PATH` | Validate a project directory or archive |
| `jarvis plugin run PATH_OR_ID` | Run a local project, archive, or installed plugin |
| `jarvis plugin install SOURCE` | Install from a local path or supported remote source |
| `jarvis plugin uninstall ID` | Uninstall a plugin |
| `jarvis plugin list` | List installed plugins |
| `jarvis plugin info ID_OR_PATH` | Show plugin details |
| `jarvis plugin permissions ID` | Show requested and granted permissions |
| `jarvis plugin grant ID PERMISSION...` | Grant selected permissions requested by the plugin |
| `jarvis plugin enable ID` / `disable ID` | Enable or disable a plugin |
| `jarvis plugin start ID` / `stop ID` / `restart ID` | Manage a persistent plugin process |
| `jarvis plugin logs ID` | Show plugin logs |
| `jarvis plugin search [QUERY]` | Search installed plugins and bundled examples |
| `jarvis plugin update [ID]` | Update a plugin from its saved source |
| `jarvis plugin publish PATH` | Prepare package and release metadata |
| `jarvis runtime list` | List detected runtimes |
| `jarvis runtime info NAME` | Show runtime details |
| `jarvis runtime detect [NAME]` | Refresh runtime detection |
| `jarvis runtime install NAME` | Install a managed runtime |
| `jarvis runtime uninstall NAME` | Remove a managed runtime |
| `jarvis runtime select NAME` | Select a runtime version or executable |

Use `--help` on any command to see its options. Commands that support machine-readable output accept `--json`.

## Safety

- Installation does not grant plugin permissions by default. Review them with `jarvis plugin permissions ID`, then grant only selected permissions with `jarvis plugin grant ID PERMISSION...`.
- `jarvis plugin install SOURCE --grant-permissions` and `jarvis plugin run PATH --grant-permissions` explicitly grant every permission declared by that plugin. Avoid these flags for plugins you have not reviewed.
- Installing dependencies requires explicit confirmation. Use `--yes-deps` only after reviewing dependency sources.
- Running a local project through `plugin run` may temporarily install it and remove that temporary installation when the command exits. Use `--keep-installed` to retain it.
- Android intentionally does not support launching external plugin runtimes or arbitrary shell commands.
- The Lua runtime is not a complete operating-system sandbox. Do not run untrusted plugins.

## Troubleshooting

### `jarvis` is not recognized

Activate the virtual environment. If using a system installation, make sure the Python scripts directory is on PATH. Re-run `python -m pip install -e .` from the repository root.

### Lua runtime is unavailable

Run `jarvis runtime list` and follow the reported installation hint. The plugin runtime currently requires Lua 5.4 or newer.

### Import or dependency errors

Use the Python interpreter from the same environment where JARVIS was installed:

```bash
python -m pip install -e .
python -m jarvis_plugins --help
```
