# JARVIS Lua SDK

## Entry point and lifecycle

The Lua file declared by `entry` in `manifest.yaml` is the plugin entry point. The file chunk is evaluated first so that it can declare its functions. The runtime then calls:

1. `preload()` — preparation hook, called before the plugin's main initialization.
2. `onLoad()` — main initialization hook, called only after `preload()` succeeds.

Both functions are required for new SDK plugins. If `preload()` fails, `onLoad()` is not called and startup fails. A partial pair is rejected.

For backward compatibility, existing plugins that declare only the legacy `on_load(payload)` hook remain supported. New plugins should migrate to `preload()` and `onLoad()`.

Event handlers support camelCase names such as `onCommand(payload)`. Existing snake_case names such as `on_command(payload)` continue to work. A custom handler declared in `manifest.yaml` under `hooks` takes precedence. Unload supports `onUnload()` and legacy `on_unload()`.

## Minimal example

```lua
local greeting = "Hello from JARVIS"

function preload()
  j:log("info", "Preparing plugin")
end

function onLoad()
  j:voice(greeting)
end

function onCommand(input)
  local text = type(input) == "table" and (input.input or input.text or "") or tostring(input or "")
  j:show("Command received: " .. text)
  return text
end

function onUnload()
  j:log("info", "Plugin unloaded")
end
```

## SDK facade

The global `j` is a convenience facade over the existing permission-checked host bridge:

| Method | Purpose | Underlying capability |
|---|---|---|
| `j:voice(text)` | Speak text | `voice.speak` |
| `j:show(message, opts)` | Show a UI message | `ui.show` |
| `j:notify(title, message)` | Show a notification | `ui.show` |
| `j:log(level, message)` | Write a plugin log entry | Host logging |
| `j:command(name, args)` | Invoke a registered command | `command.execute` |
| `j:storage_get(key, default)` | Read plugin storage | `storage.read` |
| `j:storage_set(key, value)` | Write plugin storage | `storage.write` |
| `j:read_file(path)` | Read a plugin file | `file.read` |
| `j:write_file(path, content)` | Write a plugin file | `file.write` |
| `j:emit(name, data)` | Publish an event | `event.subscribe` / host event policy |

The facade does not bypass permission checks. Each method delegates to the same host API as the corresponding `jarvis.*` call. A method can still fail if the plugin has not been granted the required permission or the host has no configured callback.

The full `jarvis` table remains available for advanced APIs such as `jarvis.network.get`, `jarvis.job.run`, `jarvis.events.subscribe`, and `jarvis.panel`.

## Validation and security

Package validation checks the Lua entry's lifecycle declarations statically and never executes untrusted plugin code. Runtime checks the actual functions after loading the entry chunk. The SDK facade is convenience syntax, not a security boundary: permission enforcement remains in the host syscall bridge.
