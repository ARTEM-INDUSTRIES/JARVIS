"""In-process Lua host for JARVIS manifest API v1 plugins.

Lua plugins get only the documented J bridge. Standard Lua facilities that can
load code or access the host filesystem/process are removed before entry scripts
run. This is a capability boundary, not an OS-level sandbox: only install
plugins from sources you trust.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

import yaml
from lupa import LuaRuntime

log = logging.getLogger("buddy.plugins")
_ALLOWED_PERMISSIONS = {"commands", "events", "voice", "storage"}
_MAX_SCRIPT_BYTES = 1024 * 1024


def _normalize_command_name(value):
    """Normalize a short command name while allowing Unicode letters/digits."""
    name = str(value).strip().casefold()
    if (not name or len(name) > 64
            or any(not (char.isalnum() or char in " _.-") for char in name)):
        raise ValueError("commands.register requires a short command name (letters, digits, spaces, '.', '_' or '-')")
    return name


class _LoadedPlugin:
    def __init__(self, plugin_id, runtime, events, commands):
        self.plugin_id = plugin_id
        self.runtime = runtime
        self.events = events
        self.commands = commands


class PluginRuntimeManager:
    """Loads installed Lua v1 packages and dispatches their registered commands."""

    def __init__(self, plugin_root: Path, say):
        self.plugin_root = Path(plugin_root)
        self.say = say
        self.plugins: list[_LoadedPlugin] = []
        self._signature = None

    def _current_signature(self):
        if not self.plugin_root.is_dir():
            return ()
        result = []
        for folder in sorted(self.plugin_root.iterdir()):
            manifest = folder / "manifest.yaml"
            if folder.is_dir() and not folder.is_symlink() and manifest.is_file():
                try:
                    result.append((folder.name, manifest.stat().st_mtime_ns,
                                   manifest.stat().st_size))
                    data = yaml.safe_load(manifest.read_text(encoding="utf-8")) or {}
                    entry = folder / str(data.get("entry", ""))
                    if entry.is_file():
                        result.append((str(entry), entry.stat().st_mtime_ns,
                                       entry.stat().st_size))
                except (OSError, yaml.YAMLError, AttributeError):
                    result.append((folder.name, "invalid"))
        return tuple(result)

    def load_all(self, force=False):
        signature = self._current_signature()
        if not force and signature == self._signature:
            return
        self.shutdown()
        self._signature = signature
        if not self.plugin_root.is_dir():
            return
        for folder in sorted(self.plugin_root.iterdir()):
            if not folder.is_dir() or folder.is_symlink():
                continue
            try:
                self._load_one(folder)
            except Exception:
                log.exception("Failed to load JARVIS plugin from %s", folder)

    def _load_one(self, folder):
        manifest_path = folder / "manifest.yaml"
        manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
        if not isinstance(manifest, dict):
            raise ValueError("manifest.yaml must contain a mapping")
        plugin_id = str(manifest.get("id", "")).strip()
        if not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", plugin_id):
            raise ValueError("invalid plugin id")
        if manifest.get("api_version") != "1":
            raise ValueError("unsupported api_version; this host supports Lua API v1")
        entry = str(manifest.get("entry", "")).strip()
        relative = Path(entry)
        if (not entry or relative.is_absolute() or "\\" in entry
                or any(part in ("", ".", "..") for part in entry.split("/"))):
            raise ValueError("unsafe plugin entry path")
        entry_path = (folder / relative).resolve()
        if folder.resolve() not in entry_path.parents or not entry_path.is_file():
            raise ValueError("plugin entry file is missing or outside its package")
        if entry_path.stat().st_size > _MAX_SCRIPT_BYTES:
            raise ValueError("plugin entry script exceeds 1 MiB")
        if "permissions" not in manifest:
            permissions = set(_ALLOWED_PERMISSIONS)
            log.warning("Plugin %s has no permissions field; granting legacy API v1 capabilities", plugin_id)
        else:
            declared = manifest["permissions"]
            if not isinstance(declared, list) or any(not isinstance(p, str) for p in declared):
                raise ValueError("permissions must be a list of strings")
            unknown = set(declared) - _ALLOWED_PERMISSIONS
            if unknown:
                raise ValueError("unsupported permissions: " + ", ".join(sorted(unknown)))
            permissions = set(declared)

        lua = LuaRuntime(unpack_returned_tuples=True, register_eval=False,
                         register_builtins=False,
                         attribute_filter=self._filter_python_attributes)
        lua.execute(
            "debug.sethook(function() error('plugin instruction limit exceeded') end, '', 200000); "
            "debug=nil; os=nil; io=nil; package=nil; require=nil; dofile=nil; "
            "loadfile=nil; load=nil; collectgarbage=nil"
        )
        events = {}
        commands = {}
        api = lua.table()
        log_api = lua.table()
        if "events" in permissions:
            def on_event(name, callback):
                event = str(name).strip().lower()
                if event not in {"startup", "shutdown"} or not callable(callback):
                    raise ValueError("events.on supports startup/shutdown and a callback")
                events.setdefault(event, []).append(callback)
            events_api = lua.table()
            events_api["on"] = on_event
            api["events"] = events_api
        if "commands" in permissions:
            def register_command(name, callback):
                command_name = _normalize_command_name(name)
                if not callable(callback):
                    raise ValueError("commands.register requires a callback")
                if command_name in commands:
                    raise ValueError("duplicate plugin command: " + command_name)
                commands[command_name] = callback
            commands_api = lua.table()
            commands_api["register"] = register_command
            api["commands"] = commands_api
        if "voice" in permissions:
            voice_api = lua.table()
            voice_api["say"] = lambda message: self.say(str(message))
            api["voice"] = voice_api
        if "storage" in permissions:
            storage_api = lua.table()
            storage_path = (self.plugin_root / ".storage" / plugin_id).resolve()
            storage_root = (self.plugin_root / ".storage").resolve()
            if storage_root not in storage_path.parents:
                raise ValueError("invalid storage path")
            storage_path.mkdir(parents=True, exist_ok=True)
            data_file = storage_path / "data.json"

            def storage_get(key):
                key = str(key)
                if len(key) > 128:
                    raise ValueError("storage key is too long")
                if not data_file.exists():
                    return None
                data = json.loads(data_file.read_text(encoding="utf-8"))
                return data.get(key)

            def storage_set(key, value):
                key = str(key)
                if len(key) > 128 or not isinstance(value, (str, int, float, bool)):
                    raise ValueError("storage supports short keys and scalar values only")
                data = json.loads(data_file.read_text(encoding="utf-8")) if data_file.exists() else {}
                data[key] = value
                temp = data_file.with_suffix(".tmp")
                temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                temp.replace(data_file)
            storage_api["get"] = storage_get
            storage_api["set"] = storage_set
            api["storage"] = storage_api

        log_api["info"] = lambda message: log.info("[%s] %s", plugin_id, str(message))
        log_api["error"] = lambda message: log.error("[%s] %s", plugin_id, str(message))
        api["log"] = log_api
        lua.globals()["J"] = api
        source = entry_path.read_text(encoding="utf-8")
        lua.execute(source)
        loaded = _LoadedPlugin(plugin_id, lua, events, commands)
        self.plugins.append(loaded)
        for callback in events.get("startup", []):
            callback()
        log.info("Loaded plugin %s (%s)", manifest.get("name", plugin_id), plugin_id)

    @staticmethod
    def _filter_python_attributes(obj, attr, is_setting):
        if attr.startswith("_"):
            raise AttributeError("private Python attributes are not accessible to Lua plugins")
        return attr

    def dispatch(self, text):
        self.load_all()
        phrase = " ".join(str(text).casefold().split())
        for plugin in self.plugins:
            for name, callback in plugin.commands.items():
                if name in phrase:
                    try:
                        context = plugin.runtime.table()
                        context["text"] = str(text)
                        result = callback(context)
                        if isinstance(result, str) and result.strip():
                            self.say(result)
                    except Exception:
                        log.exception("Plugin %s command %s failed", plugin.plugin_id, name)
                        self.say("Команда модуля завершилась с ошибкой.")
                    return True
        return False

    def shutdown(self):
        for plugin in reversed(self.plugins):
            for callback in plugin.events.get("shutdown", []):
                try:
                    callback()
                except Exception:
                    log.exception("Plugin %s shutdown handler failed", plugin.plugin_id)
        self.plugins.clear()
