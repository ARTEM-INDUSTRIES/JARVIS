# Jarvis Lua Plugin SDK (Go)

The SDK is a **developer toolchain**, not the Jarvis application and not a Lua runtime. Jarvis itself remains Python; the Python host owns the Lua VM and injects the global `J` API.

## Requirements

- Go 1.23+
- Network access on first build to download `gopkg.in/yaml.v3`
- A compatible Jarvis Python plugin host runner only for `run`

## Build the CLI

From this directory:

```sh
go test ./...
go build -o jarvis ./cmd/jarvis
```

The executable is invoked as `jarvis` in the examples below. If you prefer the full command spelling, add a shell alias/wrapper for `jarvis plugin`; the current CLI accepts the subcommands directly:

```sh
./jarvis plugin init --name "Weather" --id "com.example.weather" ./my-plugin
cd my-plugin
../jarvis plugin validate
../jarvis plugin build
```

## Import a built package in Jarvis

After building a `.jarvis` package, open Jarvis Desktop → **Модули** and either
drag the package onto the import area or choose it with **ВЫБРАТЬ ФАЙЛ .JARVIS**.
Jarvis validates the manifest and archive paths, then stores the module under
the application's user data directory. Importing makes the package available
in the installed-modules list; it does **not** execute Lua code. Execution
requires a compatible Lua host runtime in Jarvis Core.

## Commands

- `init [directory] --name NAME --id REVERSE.DOMAIN.ID [--version 1.0.0] [--author NAME]` creates `manifest.yaml`, `script/entry.lua`, `assets/`, and `README.md`. It never overwrites existing files.
- `validate [directory-or-file.jarvis]` validates the manifest, entry file, regular-file-only tree and archive paths.
- `build [directory] [-o output.jarvis]` creates a ZIP-compatible `.jarvis` archive and prints its SHA-256 digest. `.git` and `dist` are excluded.
- `run [directory-or-file.jarvis] [--runner PATH]` delegates to a compatible Python host executable using `PATH run PLUGIN_DIRECTORY`. Set `JARVIS_PLUGIN_RUNNER` to configure the executable. It intentionally does not launch a bare Lua interpreter: `J` exists only inside the Jarvis host.

## Package layout

```text
my-plugin/
├── manifest.yaml
├── script/
│   └── entry.lua
├── assets/
└── README.md
```

## Manifest v1

```yaml
id: com.example.weather
name: Weather
version: 1.0.0
api_version: "1"
description: Weather commands for Jarvis
author: Example Author
entry: script/entry.lua
permissions:
  - voice
  - commands
  - events
  - storage
```

`id`, `name`, `version`, `api_version`, and `entry` are required. IDs use lowercase reverse-domain segments; versions currently use three numeric components. API version `1` is the only version accepted by this SDK. Permissions are descriptive metadata for the host; the Python runtime must enforce them before exposing capabilities.

## Lua entry point

The host provides `J`; the SDK template uses the API surface discussed for Jarvis:

```lua
J.events.on("startup", function()
    J.log.info("Plugin started")
end)

J.commands.register("hello", function(ctx)
    J.voice.say("Hello from Lua!")
end)
```

Other documented host APIs may include `J.system.info()`, `J.web.open()`, `J.file.open()`, `J.commands.logout()`, and `J.storage.get/set()`. Their availability and exact signatures are determined by the Python host, not by this packaging SDK.

## Security and runtime boundary

- Archive extraction rejects absolute paths, parent traversal and symlinks.
- Package validation rejects symlinks and special files in the source tree.
- The SDK does not execute plugin code itself, grant permissions, or implement the `J` bridge.
- Do not treat manifest permissions as a security boundary until the Python host validates and enforces them.
- `run` requires a host-runner executable with the interface described above. No such runner is included because the current repository does not yet define the Python/Lua plugin host protocol.

## Current limitations

This is an initial SDK contract (manifest API v1). The actual Jarvis Python runtime must agree on the manifest fields, archive layout, permission names, and host-runner interface before third-party packages can be considered runtime-compatible. See the parent repository's plugin architecture documentation as it evolves.
