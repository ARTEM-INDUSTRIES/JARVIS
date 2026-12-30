"""Management of JARVIS-local runtime installations and explicit version selection.

Safety rules:
- Only `lua` has a full plugin lifecycle and therefore managed install/uninstall.
  Python/Node/Ruby/WASM have architecture placeholders with
  `managed_install_enabled = False` (no support claim, no managed install).
- Nothing is installed or removed without explicit user confirmation.
- System package managers are NEVER invoked automatically for an unprivileged
  user and `sudo` is never prepended; the exact command is printed instead.
- All operations are refused on Android / platforms without subprocess support.
"""
from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from platform_adapter import PlatformAdapter, run_plugin_command, supports_plugin_subprocesses

from . import storage
from .manifest import ManifestError
from .runtime_registry import (
    LUA_FULL_SUPPORT_NOTE,
    PROCESS_JSON_SUPPORT_NOTE,
    RuntimeRegistry,
    is_supported_lua_version,
    read_managed_registry,
    runtime_selection_path,
    write_json_atomic,
)


# Architecture readiness: only Lua has a verified full lifecycle. Python/Node
# intentionally have managed_install_enabled=False until their lifecycle exists.
MANAGED_INSTALL_ENABLED: dict[str, bool] = {
    "lua": True,
    "python": False,
    "node": False,
    "ruby": False,
    "wasm": False,
}

_SYSTEM_PACKAGE_COMMANDS: dict[str, dict[str, list[str]]] = {
    "pacman": {
        "lua": ["pacman", "-S", "--needed", "lua"],
        "python": ["pacman", "-S", "--needed", "python"],
        "node": ["pacman", "-S", "--needed", "nodejs"],
        "ruby": ["pacman", "-S", "--needed", "ruby"],
    },
    "apt-get": {
        "lua": ["apt-get", "install", "-y", "lua5.4"],
        "python": ["apt-get", "install", "-y", "python3"],
        "node": ["apt-get", "install", "-y", "nodejs"],
        "ruby": ["apt-get", "install", "-y", "ruby"],
    },
    "dnf": {
        "lua": ["dnf", "install", "-y", "lua"],
        "python": ["dnf", "install", "-y", "python3"],
        "node": ["dnf", "install", "-y", "nodejs"],
        "ruby": ["dnf", "install", "-y", "ruby"],
    },
    "zypper": {
        "lua": ["zypper", "install", "-y", "lua54"],
        "python": ["zypper", "install", "-y", "python3"],
        "node": ["zypper", "install", "-y", "nodejs-default"],
        "ruby": ["zypper", "install", "-y", "ruby"],
    },
    "winget": {
        "lua": ["winget", "install", "-e", "--id", "Lua.Lua"],
        "python": ["winget", "install", "-e", "--id", "Python.Python.3.12"],
        "node": ["winget", "install", "-e", "--id", "OpenJS.NodeJS.LTS"],
        "ruby": ["winget", "install", "-e", "--id", "RubyInstallerTeam.Ruby.3.2"],
    },
}

_LUA_VERSION_RE = re.compile(r"\bLua\s+(\d+)\.(\d+)(?:\.(\d+))?", re.IGNORECASE)


class RuntimeManagerError(ManifestError):
    """Refused or failed runtime management operation."""


@dataclass
class RuntimeOperationResult:
    ok: bool
    message: str
    code: int = 0
    data: dict[str, Any] = field(default_factory=dict)


def _is_root() -> bool:
    if os.name == "nt":
        try:
            import ctypes
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False
    try:
        return os.geteuid() == 0
    except AttributeError:
        return False


def _confirm(operation: str, *, yes: bool, confirm: bool | None) -> tuple[bool, str]:
    """Return (granted, refusal_message). No implicit consent anywhere."""
    if yes or confirm is True:
        return True, ""
    if confirm is False:
        return False, "Операция отменена пользователем."
    if sys.stdin is not None and sys.stdin.isatty():
        try:
            answer = input(f"Подтвердить: {operation}? [y/N]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return False, "Операция отменена пользователем."
        if answer in ("y", "yes", "д", "да"):
            return True, ""
        return False, "Операция отменена пользователем."
    return False, (
        f"Требуется явное подтверждение ({operation}). "
        "Повторите команду с флагом --yes (или выполните её в интерактивном терминале)."
    )


def _parse_lua_version(binary: Path) -> tuple[str, tuple[int, int, int], str]:
    """Verify a local binary is genuine Lua 5.4+; return (version, tuple, banner)."""
    try:
        r = run_plugin_command([str(binary), "-v"], timeout=5)
    except Exception as exc:
        raise RuntimeManagerError(f"Не удалось проверить бинарник {binary}: {exc}") from exc
    text = ((r.stdout or "") + "\n" + (r.stderr or "")).strip()
    first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
    if "luajit" in text.lower():
        raise RuntimeManagerError("Выбран LuaJIT (ABI Lua 5.1): нужна Lua 5.4 или новее.")
    m = _LUA_VERSION_RE.search(first)
    if not m:
        raise RuntimeManagerError(f"Бинарник не распознан как Lua: {first[:120] or 'пустой вывод -v'}")
    vt = (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0))
    if not is_supported_lua_version(vt):
        raise RuntimeManagerError(f"Lua {vt[0]}.{vt[1]}.{vt[2]} не подходит: нужна Lua 5.4+ (5.4/5.5 и новее).")
    version = f"{vt[0]}.{vt[1]}.{vt[2]}"
    return version, vt, first


def _managed_lua_root() -> Path:
    return storage.runtimes_dir() / "lua"


def _managed_lua_entries() -> dict[str, dict[str, Any]]:
    reg = read_managed_registry()
    entries = reg.get("lua")
    return dict(entries) if isinstance(entries, dict) else {}


def _save_managed_lua(entries: dict[str, dict[str, Any]]) -> None:
    reg = read_managed_registry()
    if entries:
        reg["lua"] = entries
    else:
        reg.pop("lua", None)
    write_json_atomic(storage.runtimes_dir() / "managed.json", reg)


def _set_selection(path: str, version: str, source: str) -> None:
    data = {}
    if path:
        data["lua"] = {"path": path, "version": version, "source": source}
    write_json_atomic(runtime_selection_path(), data)


class RuntimeManager:
    """Explicit, confirmed management of JARVIS-local runtime installations."""

    def __init__(self, registry: RuntimeRegistry | None = None):
        self.registry = registry or RuntimeRegistry()
        self.adapter = PlatformAdapter()

    def _check_platform(self) -> None:
        if not supports_plugin_subprocesses():
            raise RuntimeManagerError(
                "Управление интерпретаторами недоступно на этой платформе "
                "(Android/ОС без внешних процессов)."
            )

    def _check_managed_install(self, name: str, *, system: bool = False) -> None:
        key = str(name or "").strip().lower()
        info = self.registry.info(key)
        if not info:
            raise RuntimeManagerError(f"Неизвестный runtime: {name}")
        if not MANAGED_INSTALL_ENABLED.get(key, False):
            cmd = self.system_install_command(key)
            cmd_text = ""
            if cmd:
                prefix = "sudo " if os.name != "nt" else ""
                cmd_text = f"\nРучная команда системного пакетного менеджера: {prefix}{' '.join(cmd)}"
            raise RuntimeManagerError(
                f"Управляемая установка/удаление для '{key}' не реализована. {PROCESS_JSON_SUPPORT_NOTE}\n"
                f"Ручная установка (если нужна только одноразовая обработка JSON): {info.install_hint}{cmd_text}"
            )

    def system_install_command(self, name: str) -> list[str] | None:
        pm = self.adapter.package_manager
        if not pm:
            return None
        return list((_SYSTEM_PACKAGE_COMMANDS.get(pm) or {}).get(str(name).strip().lower()) or [])

    def _handle_system_install(
        self, name: str, *, yes: bool, confirm: bool | None, version: str
    ) -> RuntimeOperationResult:
        key = str(name).strip().lower()
        cmd = self.system_install_command(key)
        if not cmd:
            info = self.registry.info(key)
            raise RuntimeManagerError(
                f"Системный пакетный менеджер для '{key}' не настроен или команда неизвестна. "
                f"Установите вручную: {info.install_hint if info else 'используйте пакетный менеджер ОС'}"
            )
        if version:
            raise RuntimeManagerError(
                "Выбор конкретной версии через --system не поддерживается: используйте --from /path/to/lua "
                "для управляемой копии нужной версии."
            )
        granted, refusal = _confirm(f"установку '{key}' через системный пакетный менеджер ({' '.join(cmd)})",
                                   yes=yes, confirm=confirm)
        if not granted:
            raise RuntimeManagerError(refusal)
        if not _is_root():
            prefix = "sudo " if os.name != "nt" else ""
            raise RuntimeManagerError(
                "Автоматическая установка системных пакетов без привилегий не выполняется.\n"
                f"Выполните вручную: {prefix}{' '.join(cmd)}\n"
                f"Затем: jarvis runtime detect {key}"
            )
        try:
            r = run_plugin_command(cmd, timeout=300)
        except Exception as exc:
            raise RuntimeManagerError(f"Ошибка запуска пакетного менеджера: {exc}") from exc
        if r.returncode != 0:
            raise RuntimeManagerError(
                f"Пакетный менеджер завершился с кодом {r.returncode}: "
                f"{(r.stderr or r.stdout or '').strip()[-600:]}"
            )
        info = self.registry.info(key, force=True)
        return RuntimeOperationResult(
            True,
            f"{key} установлен через системный пакетный менеджер. {info.detail if info else ''}",
            data={"system_command": cmd, "runtime": info.__dict__ if info else {}},
        )

    def install(
        self,
        name: str,
        *,
        from_path: str = "",
        version: str = "",
        system: bool = False,
        yes: bool = False,
        confirm: bool | None = None,
    ) -> RuntimeOperationResult:
        """Install a verified Lua 5.4+ binary into JARVIS-managed storage."""
        self._check_platform()
        key = str(name or "").strip().lower()
        self._check_managed_install(key, system=system)

        if system:
            return self._handle_system_install(key, yes=yes, confirm=confirm, version=version)

        raw = str(from_path or "").strip()
        if not raw:
            raise RuntimeManagerError(
                "Для управляемой установки укажите локальный бинарник: "
                "--from /path/to/lua (альтернатива: --system с явным подтверждением)."
            )
        src = Path(raw).expanduser().resolve()
        if not src.is_file():
            raise RuntimeManagerError(f"Файл не найден: {src}")
        if version:
            found_v, _vt0, _b0 = _parse_lua_version(src)
            want = version.lstrip("vV").strip()
            if not (found_v == want or found_v.startswith(want + ".")):
                raise RuntimeManagerError(f"Указанная версия {version} не совпадает с бинарником ({found_v}).")

        granted, refusal = _confirm(f"установку Lua из {src} в каталог JARVIS", yes=yes, confirm=confirm)
        if not granted:
            raise RuntimeManagerError(refusal)

        # Verify BEFORE copying (no untrusted binary reaches managed storage).
        ver, _vt, banner = _parse_lua_version(src)
        root = _managed_lua_root().resolve()
        target_dir = (root / ver).resolve()
        try:
            target_dir.relative_to(root)
        except ValueError as exc:
            raise RuntimeManagerError("Недопустимый путь установки.") from exc
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / "lua"

        fd, tmp_name = tempfile.mkstemp(prefix=".lua-", dir=str(target_dir))
        try:
            with os.fdopen(fd, "wb") as out_fh, open(src, "rb") as in_fh:
                shutil.copyfileobj(in_fh, out_fh, length=1024 * 1024)
            os.chmod(tmp_name, 0o755)
            # Re-verify the copied file before activating it.
            _parse_lua_version(Path(tmp_name))
            os.replace(tmp_name, target)
        finally:
            try:
                if os.path.exists(tmp_name):
                    os.unlink(tmp_name)
            except OSError:
                pass

        entries = _managed_lua_entries()
        entries[ver] = {
            "path": f"lua/{ver}/lua",
            "version": ver,
            "banner": banner[:200],
            "source": "local-binary",
        }
        _save_managed_lua(entries)
        selected_abs = str(target)
        _set_selection(selected_abs, ver, "managed")
        self.registry.reload_selection()
        self.registry.apply_lua_executable(selected_abs)
        return RuntimeOperationResult(
            True,
            f"Lua {ver} установлена в {target} и выбрана активной. {LUA_FULL_SUPPORT_NOTE}",
            data={"name": "lua", "version": ver, "path": selected_abs, "managed": True},
        )

    def uninstall(
        self,
        name: str,
        *,
        version: str = "",
        yes: bool = False,
        confirm: bool | None = None,
    ) -> RuntimeOperationResult:
        """Remove ONLY JARVIS-managed copies; never touch system interpreters."""
        self._check_platform()
        key = str(name or "").strip().lower()
        self._check_managed_install(key)

        entries = _managed_lua_entries()
        if not entries:
            raise RuntimeManagerError(
                "Управляемых копий Lua нет. Системные интерпретаторы JARVIS не удаляет — "
                "удалите их вручную через пакетный менеджер ОС."
            )
        if version:
            want = str(version).lstrip("vV").strip()
            keys = [k for k in entries if k == want or k.startswith(want + ".")]
            if not keys:
                raise RuntimeManagerError(
                    f"Управляемая версия Lua {version} не найдена. Доступны: {', '.join(sorted(entries))}"
                )
        else:
            keys = sorted(entries)

        granted, refusal = _confirm(
            f"удаление управляемых копий Lua ({', '.join(keys)})", yes=yes, confirm=confirm
        )
        if not granted:
            raise RuntimeManagerError(refusal)

        root = _managed_lua_root().resolve()
        removed: list[str] = []
        removed_paths: set[str] = set()
        for ver in keys:
            meta = entries.pop(ver, {})
            rel = str(meta.get("path") or "")
            if rel:
                p = (storage.runtimes_dir() / rel).resolve()
                try:
                    p.relative_to(root)
                except ValueError:
                    continue
                removed_paths.add(str(p))
            ver_dir = (root / ver).resolve()
            try:
                ver_dir.relative_to(root)
                if ver_dir.is_dir():
                    shutil.rmtree(ver_dir)
                removed.append(ver)
            except ValueError:
                continue
        _save_managed_lua(entries)

        sel = self.registry.get_selection("lua")
        sel_path = str(sel.get("path") or "")
        if sel_path and (sel_path in removed_paths or any(
            sel_path.startswith(str(root / k) + os.sep) for k in keys
        )):
            # Fall back to another managed version or auto-detection.
            remaining = sorted(entries)
            if remaining:
                best = remaining[-1]
                rel = str((entries.get(best) or {}).get("path") or "")
                chosen = str((storage.runtimes_dir() / rel).resolve()) if rel else ""
                _set_selection(chosen, best, "managed")
                self.registry.reload_selection()
                self.registry.apply_lua_executable(chosen or None)
            else:
                _set_selection("", "", "")
                self.registry.reload_selection()
                self.registry.apply_lua_executable(None)

        return RuntimeOperationResult(
            True,
            f"Удалены управляемые копии Lua: {', '.join(removed)}. Системные интерпретаторы не затронуты.",
            data={"name": "lua", "removed": removed, "remaining": sorted(entries)},
        )

    def select(
        self,
        name: str,
        *,
        version: str = "",
        path: str = "",
    ) -> RuntimeOperationResult:
        """Select an active Lua 5.4+ binary (managed version, explicit path, or auto)."""
        self._check_platform()
        key = str(name or "").strip().lower()
        self._check_managed_install(key)

        if path and version:
            raise RuntimeManagerError("Укажите либо --version, либо --path, не оба.")
        target = ""
        ver = ""
        source = ""
        if path:
            p = Path(path).expanduser().resolve()
            if not p.is_file():
                raise RuntimeManagerError(f"Бинарник не найден: {p}")
            ver, _vt, _banner = _parse_lua_version(p)
            target, source = str(p), "selection"
        elif version:
            entries = _managed_lua_entries()
            want = str(version).lstrip("vV").strip()
            matches = [k for k in entries if k == want or k.startswith(want + ".")]
            if not matches:
                raise RuntimeManagerError(
                    f"Управляемая версия Lua {version} не найдена. Установите: "
                    f"jarvis runtime install lua --from /path/to/lua --yes"
                )
            ver = matches[-1]
            rel = str((entries.get(ver) or {}).get("path") or "")
            root = _managed_lua_root().resolve()
            p = (storage.runtimes_dir() / rel).resolve()
            try:
                p.relative_to(root)
            except ValueError as exc:
                raise RuntimeManagerError("Некорректный путь управляемой копии.") from exc
            if not p.is_file():
                raise RuntimeManagerError(f"Файл управляемой копии отсутствует: {p}")
            _parse_lua_version(p)
            target, source = str(p), "managed"
        else:
            source = ""
            ver = ""

        _set_selection(target, ver, source)
        self.registry.reload_selection()
        self.registry.apply_lua_executable(target or None)
        info = self.registry.info("lua", force=True)
        return RuntimeOperationResult(
            True,
            f"Активная Lua: {info.detail if info else '(автовыбор)'}" if not target else f"Выбрана Lua {ver}: {target}",
            data={"name": "lua", "version": ver, "path": target, "runtime": info.__dict__ if info else {}},
        )
