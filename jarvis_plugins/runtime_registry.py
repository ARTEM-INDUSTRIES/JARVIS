from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from platform_adapter import find_executable, run_plugin_command, supports_plugin_subprocesses

from . import storage
from .runtime_base import PluginRuntime
from .runtime_lua import LuaRuntime
from .runtime_process import NodeRuntime, PythonRuntime, RubyRuntime, WasmRuntime
from .semver import runtime_requirement_satisfied


LUA_FULL_SUPPORT_NOTE = (
    "Полный жизненный цикл: постоянный процесс, JSON-RPC on_load/on_event/on_unload, "
    "syscall bridge с проверкой выданных прав на каждый вызов."
)
PROCESS_JSON_SUPPORT_NOTE = (
    "Полный жизненный цикл НЕ реализован: доступен только одноразовый запуск скрипта "
    "(stdin JSON → stdout JSON) без постоянного процесса, событийного цикла и syscall bridge. "
    "Поддержка интерпретатора как полноценного runtime не заявлена."
)


@dataclass
class RuntimeInfo:
    name: str
    title: str
    available: bool
    detail: str
    builtin: bool = True
    supports_host_api: bool = False
    install_hint: str = ""
    version: str = ""
    executable: str = ""
    versions: list[dict[str, Any]] = field(default_factory=list)
    lifecycle_supported: bool = False
    support_level: str = "process-json"
    support_note: str = ""
    managed_versions: list[str] = field(default_factory=list)
    selected_source: str = ""


# Filesystem locations for JARVIS-managed runtime binaries and selection.
def managed_registry_path() -> Path:
    return storage.runtimes_dir() / "managed.json"


def runtime_selection_path() -> Path:
    return storage.runtimes_dir() / "selection.json"


def read_json_file(path: Path, default: Any = None) -> Any:
    try:
        if Path(path).is_file():
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            return data if isinstance(data, type(default)) else default
    except Exception:
        pass
    return default


def write_json_atomic(path: Path, data: Any) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        os.replace(tmp_name, path)
    finally:
        try:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        except OSError:
            pass


def read_managed_registry() -> dict[str, dict[str, Any]]:
    data = read_json_file(managed_registry_path(), {})
    return data if isinstance(data, dict) else {}


def is_supported_lua_version(version_tuple: tuple[int, int, int] | list[int] | None) -> bool:
    """Lua 5.4 and subsequent supported 5.x versions (LuaJIT / 5.1-5.3 excluded)."""
    return bool(version_tuple) and len(version_tuple) >= 2 and version_tuple[0] == 5 and version_tuple[1] >= 4


def _version_str(vt: tuple[int, int, int] | list[int]) -> str:
    return f"{int(vt[0])}.{int(vt[1])}.{int(vt[2] if len(vt) > 2 else 0)}"


class RuntimeRegistry:
    """Detects installed interpreters, versions and compatibility with plugin manifests.

    Only `lua` has a full persistent plugin lifecycle. Python/Node/Ruby/WASM entries
    are reported with lifecycle_supported=False so neither CLI nor GUI claims full
    interpreter support before a real lifecycle is implemented and verified.
    """

    # Priority order of PATH lookup for Lua default auto-selection (matches LuaRuntime).
    _LUA_PATH_CANDIDATES = ("lua5.4", "lua54", "lua", "lua5.5", "lua55")
    # Extra names probed only to explain why a found interpreter is NOT usable.
    _LUA_REPORT_ONLY_CANDIDATES = ("luajit", "lua5.3", "lua53")

    _PROCESS_CANDIDATES = {
        "python": ("python3", "python"),
        "node": ("node",),
        "ruby": ("ruby",),
    }

    def __init__(self):
        self._lock = threading.RLock()
        self._runtimes: dict[str, PluginRuntime] = {
            "lua": LuaRuntime(),
            "python": PythonRuntime(),
            "node": NodeRuntime(),
            "ruby": RubyRuntime(),
            "wasm": WasmRuntime(),
        }
        self._titles = {
            "lua": "Lua 5.4+",
            "python": "Python 3.x",
            "node": "Node.js",
            "ruby": "Ruby 3.x",
            "wasm": "WebAssembly",
        }
        self._hints = {
            "lua": "Установите Lua 5.4+ (5.4 или 5.5) через системный пакетный менеджер (например pacman -S lua, apt-get install lua5.4) или установите локальную копию: jarvis runtime install lua --from /path/to/lua",
            "python": "Установите Python 3.x через пакетный менеджер ОС (управляемая установка и полный жизненный цикл пока не реализованы).",
            "node": "Установите Node.js LTS (18+) через пакетный менеджер ОС (управляемая установка и полный жизненный цикл пока не реализованы).",
            "ruby": "Установите Ruby 3.x с ruby-lang.org или через пакетный менеджер ОС.",
            "wasm": "Установите wasmtime (рекомендуется) или wasmer.",
        }
        self._selection: dict[str, Any] = {}
        self._lua_probe_cache: tuple[float, list[dict[str, Any]], dict[str, Any]] | None = None
        self.reload_selection()
        # Apply saved explicit executable without spawning any process at init.
        self._apply_saved_selection_to_lua()

    # ---------------- selection & managed metadata ----------------
    def reload_selection(self) -> dict[str, Any]:
        data = read_json_file(runtime_selection_path(), {})
        with self._lock:
            self._selection = data if isinstance(data, dict) else {}
        return dict(self._selection)

    def get_selection(self, name: str) -> dict[str, Any]:
        with self._lock:
            raw = self._selection.get(str(name), {})
            return dict(raw) if isinstance(raw, dict) else {}

    def _apply_saved_selection_to_lua(self) -> None:
        sel = self.get_selection("lua")
        path = str(sel.get("path") or "").strip()
        rt = self._runtimes.get("lua")
        if isinstance(rt, LuaRuntime):
            if path and supports_plugin_subprocesses() and Path(path).is_file():
                rt.set_executable(path)
            else:
                rt.set_executable(None)
        self._lua_probe_cache = None

    def apply_lua_executable(self, path: str | None) -> None:
        """Apply (or clear, with None) the binary used by LuaRuntime for future runs."""
        rt = self._runtimes.get("lua")
        if isinstance(rt, LuaRuntime):
            rt.set_executable(path)

    def _managed_versions_for(self, name: str) -> list[str]:
        reg = read_managed_registry()
        entries = reg.get(name) if isinstance(reg.get(name), dict) else {}
        versions: list[str] = []
        for ver, meta in entries.items():
            if isinstance(meta, dict) and meta.get("path"):
                full = (storage.runtimes_dir() / str(meta["path"])).resolve()
                try:
                    full.relative_to(storage.runtimes_dir().resolve())
                except ValueError:
                    continue
                if full.is_file():
                    versions.append(str(ver))
        versions.sort(key=lambda v: tuple(int(x) for x in (v.split(".") + ["0", "0"])[:3]) if v.replace(".", "").isdigit() else (0, 0, 0), reverse=True)
        return versions

    # ---------------- runtime lookup & simple availability ----------------
    def get(self, name: str) -> PluginRuntime | None:
        return self._runtimes.get(str(name or "").strip().lower())

    def ensure_available(self, name: str) -> tuple[bool, str]:
        key = str(name or "").strip().lower()
        runtime = self.get(key)
        if not runtime:
            return False, f"Неизвестный runtime: {key}"
        if key == "lua" and supports_plugin_subprocesses():
            # Ensure LuaRuntime uses the selected/managed executable when available.
            candidates, _sel = self._probe_lua_candidates(force=False)
            compat = [c for c in candidates if c["compatible"]]
            if compat:
                chosen = self._choose_lua_candidate(candidates)
                if chosen:
                    runtime.set_executable(chosen["path"])
        return runtime.is_available()

    # ---------------- probing helpers ----------------
    def _probe_lua_binary(self, path: str, *, managed: bool = False) -> dict[str, Any]:
        entry: dict[str, Any] = {
            "path": str(path),
            "version": "",
            "version_tuple": [],
            "compatible": False,
            "selected": False,
            "managed": bool(managed),
            "source": "managed" if managed else "path",
            "note": "",
        }
        try:
            r = run_plugin_command([str(path), "-v"], timeout=3)
            text = ((r.stdout or "") + "\n" + (r.stderr or "")).strip()
        except Exception as exc:
            entry["note"] = f"Не удалось выполнить -v: {exc}"
            return entry
        first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
        if "luajit" in text.lower():
            entry["note"] = "LuaJIT (ABI Lua 5.1) не поддерживается: нужна Lua 5.4+"
            return entry
        m = re.search(r"\bLua\s+(\d+)\.(\d+)(?:\.(\d+))?", first)
        if not m:
            entry["note"] = f"Не удалось распознать вывод версии: {first[:80] or 'пусто'}"
            return entry
        vt = (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0))
        entry["version_tuple"] = list(vt)
        entry["version"] = _version_str(vt)
        if is_supported_lua_version(vt):
            entry["compatible"] = True
            if managed:
                entry["note"] = "Управляемая копия JARVIS"
        else:
            entry["note"] = f"Lua {vt[0]}.{vt[1]} не подходит: нужна Lua 5.4 или новее (5.4/5.5+)"
        return entry

    def _probe_lua_candidates(self, *, force: bool = False) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        if not supports_plugin_subprocesses():
            return [], {}
        now = time.monotonic()
        with self._lock:
            if not force and self._lua_probe_cache and now - self._lua_probe_cache[0] < 10.0:
                candidates, sel = self._lua_probe_cache[1], self._lua_probe_cache[2]
                return [dict(c) for c in candidates], dict(sel)

        sel = self.get_selection("lua")
        explicit_path = str(sel.get("path") or "").strip()

        # Collect ordered candidate paths: explicit selection, managed, PATH, report-only.
        ordered: list[tuple[str, bool, str]] = []
        seen_lookup: set[str] = set()

        def add_candidate(raw_path: str, managed: bool, source: str) -> None:
            if not raw_path:
                return
            real = os.path.realpath(raw_path)
            if real in seen_lookup:
                return
            if not Path(raw_path).is_file():
                return
            seen_lookup.add(real)
            ordered.append((str(raw_path), managed, source))

        if explicit_path:
            add_candidate(explicit_path, explicit_path.startswith(str(storage.runtimes_dir())), "selected")

        for ver in self._managed_versions_for("lua"):
            meta = (read_managed_registry().get("lua") or {}).get(ver) or {}
            rel = str(meta.get("path") or "")
            if rel:
                add_candidate(str((storage.runtimes_dir() / rel).resolve()), True, "managed")

        for name in self._LUA_PATH_CANDIDATES:
            p = find_executable(name)
            if p:
                add_candidate(p, False, "path")
        for name in self._LUA_REPORT_ONLY_CANDIDATES:
            p = find_executable(name)
            if p:
                add_candidate(p, False, "report")

        candidates = []
        for path, managed, source in ordered:
            entry = self._probe_lua_binary(path, managed=managed)
            if source == "selected" and entry["compatible"]:
                entry["source"] = "selected"
            candidates.append(entry)

        chosen = self._choose_lua_candidate(candidates)
        chosen_path = chosen["path"] if chosen else ""
        chosen_real = os.path.realpath(chosen_path) if chosen_path else ""
        sel_info: dict[str, Any] = {}
        for c in candidates:
            c["selected"] = bool(c["compatible"] and chosen_real and os.path.realpath(c["path"]) == chosen_real)
        if chosen:
            sel_info = {
                "path": chosen["path"],
                "version": chosen["version"],
                "source": ("managed" if chosen["managed"]
                           else ("selection" if explicit_path and os.path.realpath(explicit_path) == chosen_real
                                 else "system")),
            }

        with self._lock:
            self._lua_probe_cache = (time.monotonic(), [dict(c) for c in candidates], dict(sel_info))
        return candidates, sel_info

    def _choose_lua_candidate(self, candidates: list[dict[str, Any]]) -> dict[str, Any] | None:
        compat = [c for c in candidates if c.get("compatible")]
        if not compat:
            return None
        explicit = self.get_selection("lua").get("path")
        if explicit:
            exp_real = os.path.realpath(str(explicit))
            for c in compat:
                if os.path.realpath(c["path"]) == exp_real:
                    return c
        return compat[0]

    def _lua_info(self, *, force: bool = False) -> RuntimeInfo:
        name = "lua"
        if not supports_plugin_subprocesses():
            return RuntimeInfo(
                name=name,
                title=self._titles[name],
                available=False,
                detail="Lua через внешний процесс недоступен на этой платформе (Android/неподдерживаемая ОС)",
                builtin=True,
                supports_host_api=True,
                install_hint="",
                lifecycle_supported=True,
                support_level="full",
                support_note=LUA_FULL_SUPPORT_NOTE,
            )
        candidates, sel_info = self._probe_lua_candidates(force=force)
        chosen_path = str(sel_info.get("path") or "")
        rt = self._runtimes["lua"]
        if isinstance(rt, LuaRuntime):
            rt.set_executable(chosen_path or None)
        compat = [c for c in candidates if c["compatible"]]
        if not compat:
            details = []
            for c in candidates:
                if c.get("version"):
                    details.append(f"{c['version']} ({c['path']})")
            extra = f" Найденные несовместимые интерпретаторы: {', '.join(details)}." if details else ""
            return RuntimeInfo(
                name=name,
                title=self._titles[name],
                available=False,
                detail=f"Lua 5.4+ не найден в системе.{extra}",
                builtin=True,
                supports_host_api=True,
                install_hint=self._hints[name],
                versions=candidates,
                lifecycle_supported=True,
                support_level="full",
                support_note=LUA_FULL_SUPPORT_NOTE,
                managed_versions=self._managed_versions_for(name),
            )
        version = str(sel_info.get("version") or "")
        return RuntimeInfo(
            name=name,
            title=self._titles[name],
            available=True,
            detail=f"Lua {version} ({chosen_path})",
            builtin=True,
            supports_host_api=True,
            install_hint="",
            version=version,
            executable=chosen_path,
            versions=candidates,
            lifecycle_supported=True,
            support_level="full",
            support_note=LUA_FULL_SUPPORT_NOTE,
            managed_versions=self._managed_versions_for(name),
            selected_source=str(sel_info.get("source") or ""),
        )

    def _probe_process_version(self, path: str, version_args: list[str]) -> tuple[str, str]:
        """Return (version_string, first_line)."""
        try:
            r = run_plugin_command([path] + list(version_args), timeout=3)
        except Exception:
            return "", ""
        text = ((r.stdout or "") + "\n" + (r.stderr or "")).strip()
        first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
        m = re.search(r"(?<![\d.])v?(\d+)\.(\d+)(?:\.(\d+))?", first)
        if not m:
            return "", first
        return f"{int(m.group(1))}.{int(m.group(2))}.{int(m.group(3) or 0)}", first

    def _process_info(self, name: str, *, force: bool = False) -> RuntimeInfo:
        del force  # process runtimes are probed directly each call (cheap)
        runtime = self._runtimes[name]
        if not supports_plugin_subprocesses():
            return RuntimeInfo(
                name=name,
                title=self._titles[name],
                available=False,
                detail=f"{name}: внешние процессы отключены на этой платформе (Android/неподдерживаемая ОС)",
                builtin=True,
                supports_host_api=False,
                install_hint="",
                lifecycle_supported=False,
                support_level="process-json",
                support_note=PROCESS_JSON_SUPPORT_NOTE,
            )

        versions: list[dict[str, Any]] = []
        if name == "wasm":
            runner = runtime._runner() if hasattr(runtime, "_runner") else None
            ok, detail = runtime.is_available()
            ver_str = ""
            exe = str(runner[0]) if runner else ""
            if runner:
                ver_str, _line = self._probe_process_version(str(runner[0]), ["--version"])
            entry = {
                "path": exe,
                "version": ver_str,
                "version_tuple": [int(x) for x in ver_str.split(".")] if ver_str else [],
                "compatible": bool(ok),
                "selected": bool(ok),
                "managed": False,
                "source": "path",
                "note": "" if ok else "wasmtime/wasmer не найден",
            }
            if exe:
                versions.append(entry)
            return RuntimeInfo(
                name=name,
                title=self._titles[name],
                available=bool(ok),
                detail=detail,
                builtin=True,
                supports_host_api=False,
                install_hint="" if ok else self._hints[name],
                version=ver_str if ok else "",
                executable=exe if ok else "",
                versions=versions if ok else [],
                lifecycle_supported=False,
                support_level="process-json",
                support_note=PROCESS_JSON_SUPPORT_NOTE,
            )

        names = self._PROCESS_CANDIDATES.get(name, (name,))
        floor = {"python": (3, 0, 0), "node": (18, 0, 0), "ruby": (3, 0, 0)}.get(name, (0, 0, 0))
        seen: set[str] = set()
        chosen_exe = ""
        chosen_ver = ""
        chosen_line = ""
        for bin_name in names:
            path = find_executable(bin_name)
            if not path:
                continue
            real = os.path.realpath(path)
            if real in seen:
                continue
            seen.add(real)
            ver_str, first_line = self._probe_process_version(path, getattr(runtime, "version_args", ["--version"]))
            vt = tuple(int(x) for x in ver_str.split(".")) if ver_str else None
            compat = bool(vt and vt >= floor)
            note = "" if compat else ("ниже минимальной поддерживаемой версии" if ver_str else "версия не распознана")
            versions.append({
                "path": path,
                "version": ver_str,
                "version_tuple": list(vt) if vt else [],
                "compatible": compat,
                "selected": False,
                "managed": False,
                "source": "path",
                "note": note,
            })
            if compat and not chosen_exe:
                chosen_exe, chosen_ver, chosen_line = path, ver_str, first_line

        for v in versions:
            v["selected"] = bool(chosen_exe and v["path"] == chosen_exe)

        ok = bool(chosen_exe)
        detail = (f"{chosen_line} ({chosen_exe})" if chosen_line else chosen_exe) if ok else f"{names[0]} не найден"
        return RuntimeInfo(
            name=name,
            title=self._titles[name],
            available=ok,
            detail=detail,
            builtin=True,
            supports_host_api=False,
            install_hint="" if ok else self._hints[name],
            version=chosen_ver if ok else "",
            executable=chosen_exe if ok else "",
            versions=versions,
            lifecycle_supported=False,
            support_level="process-json",
            support_note=PROCESS_JSON_SUPPORT_NOTE,
            managed_versions=self._managed_versions_for(name),
        )

    def _info_for(self, name: str, *, force: bool = False) -> RuntimeInfo:
        if name == "lua":
            return self._lua_info(force=force)
        return self._process_info(name, force=force)

    # ---------------- public listing / detection / compatibility ----------------
    def list(self) -> list[RuntimeInfo]:
        return [self._info_for(name, force=False) for name in self._runtimes]

    def detect(self, name: str | None = None, *, force: bool = True) -> list[RuntimeInfo]:
        """Fresh detection of interpreters (optionally a single runtime name)."""
        if name:
            key = str(name).strip().lower()
            if key not in self._runtimes:
                raise KeyError(f"Неизвестный runtime: {name}")
            self.reload_selection()
            return [self._info_for(key, force=force)]
        self.reload_selection()
        return [self._info_for(key, force=force) for key in self._runtimes]

    def info(self, name: str, *, force: bool = False) -> RuntimeInfo | None:
        key = str(name or "").strip().lower()
        if key not in self._runtimes:
            return None
        return self._info_for(key, force=force)

    def check_compatibility(self, name: str, requirement: str = "") -> tuple[bool, str]:
        """Check runtime availability AND plugin's manifest runtime.version requirement."""
        key = str(name or "").strip().lower()
        runtime = self.get(key)
        if not runtime:
            return False, f"Неизвестный runtime: {name or '(пусто)'}"
        if not supports_plugin_subprocesses():
            return False, f"Runtime {key} недоступен: запуск внешних процессов отключён на этой платформе"
        if key == "lua":
            candidates, sel_info = self._probe_lua_candidates(force=False)
            chosen_path = str(sel_info.get("path") or "")
            if isinstance(runtime, LuaRuntime):
                if chosen_path:
                    runtime.set_executable(chosen_path)
                elif not candidates:
                    return False, "Lua 5.4+ не найден в системе"
            return runtime.check_version(requirement)

        ok, detail = runtime.is_available()
        if not ok:
            return False, detail
        info = self._process_info(key)
        version = info.version
        if not version and key == "wasm":
            if str(requirement or "").strip() in ("", "*"):
                return True, detail
            return False, f"Не удалось определить версию WASM runner для проверки требования '{requirement}' ({detail})"
        return runtime_requirement_satisfied(version or detail, requirement, bare_means_min=False)
