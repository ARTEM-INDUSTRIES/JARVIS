# Jarvis Lua Plugin SDK (Go)

The SDK is a **developer toolchain**, not the Jarvis application and not a Lua runtime. Jarvis itself remains Python; the Python host owns the Lua VM and injects the global `J` API.

## Requirements

- Go 1.23+
- Network access on first build to download `gopkg.in/yaml.v3`
- Python 3.11+ with the dependencies in `desktop-build-requirements.txt` for the desktop host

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
the application's user data directory. The desktop voice host loads API v1 Lua
plugins on startup and discovers newly imported packages before the next voice command.

## Commands

- `init [directory] --name NAME --id REVERSE.DOMAIN.ID [--version 1.0.0] [--author NAME]` creates `manifest.yaml`, `script/entry.lua`, `assets/`, and `README.md`. It declares the `commands`, `events`, `voice`, and `storage` capabilities used by the template. It never overwrites existing files.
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

`id`, `name`, `version`, `api_version`, and `entry` are required. IDs use lowercase reverse-domain segments; versions currently use three numeric components. API version `1` is the only version accepted by this SDK. The host enforces these permissions by exposing only the matching `J` API tables. For backward compatibility, manifests created by early SDK versions that omit `permissions` receive all four API v1 capabilities with a warning; new manifests should declare only the capabilities they need.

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

The host API currently includes only the methods listed in the Host API v1 section below. Additional capabilities will be introduced through versioned API extensions.

## Host API v1

- `J.log.info(message)` and `J.log.error(message)` are always available.
- `J.events.on("startup" | "shutdown", callback)` requires `events`.
- `J.commands.register(name, callback)` requires `commands`; registered names may contain Unicode letters/digits (including Russian), spaces, `.`, `_` or `-`, and are matched case-insensitively against recognized speech. The callback receives `{ text = original_utterance }`.
- `J.voice.say(text)` requires `voice`.
- `J.storage.get(key)` and `J.storage.set(key, scalar)` require `storage`; values are stored per plugin in the app data directory.

## Security and runtime boundary

- Archive extraction rejects absolute paths, parent traversal and symlinks.
- The host validates API version, entry path, permission names and script size.
- Lua's OS, IO, package, debug and dynamic-code-loading libraries are removed; an instruction-count hook limits runaway scripts.
- This is an in-process capability restriction, **not an OS security sandbox**. Do not install plugins from untrusted sources; a malicious native extension or runtime exploit is outside this boundary.
- Unsupported formats and API versions are not executed. They require a dedicated adapter.

## Current limitations

The desktop voice host currently executes the documented `.jarvis` Lua API v1 format. It does not claim compatibility with arbitrary Python packages, native binaries, browser extensions, or other plugin ecosystems. Those require separately reviewed adapters.
