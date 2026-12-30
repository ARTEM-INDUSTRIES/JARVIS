from __future__ import annotations

import json
import re
import shutil
import tempfile
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from subprocess import TimeoutExpired
from typing import Any, Callable

import yaml

from platform_adapter import (
    UnsupportedPlatformError,
    ensure_plugin_subprocess_allowed,
    find_executable,
    run_plugin_command,
)

from . import storage
from .host_api import JarvisHostAPI, validate_public_http_url
from .manifest import PERMISSIONS, ManifestError, PluginManifest, load_manifest
from .package import build_package, compute_package_hash, init_plugin_project, safe_extract, validate_package
from .runtime_base import PluginContext, RuntimeResult
from .runtime_registry import RuntimeRegistry



@dataclass
class InstalledPlugin:
    id: str
    name: str
    version: str
    type: str
    runtime: str
    runtime_version: str
    entry: str
    description: str
    author: str
    permissions: list[str]
    enabled: bool
    status: str
    install_dir: str
    package_hash: str = ""
    source: str = ""
    installed_at: float = 0.0
    updated_at: float = 0.0
    last_error: str = ""
    granted_permissions: list[str] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _filter_permissions(allowed: list[str], granted: Any) -> list[str]:
    """Effective permissions never exceed manifest-declared or known permissions.

    Missing/non-list ``granted`` means no grant was recorded: default deny instead
    of silently granting every permission declared in the manifest.
    """
    allowed_set = set(allowed) & PERMISSIONS
    source = granted if isinstance(granted, list) else []
    seen: set[str] = set()
    result: list[str] = []
    for perm in source:
        if isinstance(perm, str) and perm in allowed_set and perm not in seen:
            seen.add(perm)
            result.append(perm)
    return result


class PluginManager:
    def __init__(self, *, ui_callback: Callable[[str, dict[str, Any]], Any] | None = None,
                 speak_callback: Callable[[str], Any] | None = None,
                 command_invoke_callback: Callable[[str, str], Any] | None = None,
                 shutdown_confirm_callback: Callable[[str], bool] | None = None,
                 event_publish_callback: Callable[[str, str, dict[str, Any]], Any] | None = None):
        storage.ensure_base_dirs()
        self.runtime_registry = RuntimeRegistry()
        self._lock = threading.RLock()
        self._state: dict[str, Any] = {"plugins": {}, "config": {}}
        self._running: dict[str, Any] = {}
        self._logs: dict[str, list[str]] = {}
        self._ui_callback = ui_callback
        self._speak_callback = speak_callback
        self.host_api = JarvisHostAPI(
            ui_callback=self._on_ui,
            speak_callback=self._on_speak,
            command_register_callback=self._on_command_register,
            command_invoke_callback=command_invoke_callback,
            shutdown_confirm_callback=shutdown_confirm_callback,
            event_publish_callback=event_publish_callback,
            log_callback=self._on_log,
            context_updater=self._refresh_context,
        )
        for name in ("lua", "python", "node", "ruby", "wasm"):
            rt = self.runtime_registry.get(name)
            if rt is not None and hasattr(rt, "set_callbacks"):
                rt.set_callbacks(exit_callback=self._on_runtime_exit)
        self._registered_commands: dict[str, str] = {}  # command_name -> plugin_id
        self._load_state()

    def _is_persistent_runtime(self, runtime_name: str) -> bool:
        rt = self.runtime_registry.get(runtime_name)
        return bool(rt is not None and getattr(rt, "is_persistent", False))

    def _refresh_context(self, context: PluginContext) -> None:
        """Refresh effective permissions and config on EVERY syscall of a running plugin."""
        if not isinstance(context.manifest, PluginManifest):
            return
        with self._lock:
            st = dict(self._state.get("plugins", {}).get(context.plugin_id) or {})
            cfg = dict((self._state.get("config", {}) or {}).get(context.plugin_id) or {})
        context.permissions = set(_filter_permissions(context.manifest.permissions, st.get("granted_permissions")))
        context.config = cfg

    def _on_runtime_exit(self, plugin_id: str, reason: str, intentional: bool) -> None:
        with self._lock:
            st = self._plugin_state(plugin_id)
            self._running.pop(plugin_id, None)
            if intentional:
                st["status"] = "stopped"
                if not reason:
                    st["last_error"] = ""
                else:
                    st["last_error"] = reason
            else:
                st["status"] = "error"
                st["last_error"] = reason or "Процесс runtime аварийно завершился"
        self._save_state()
        if intentional:
            self._log(plugin_id, "info", reason or "Плагин остановлен")
        else:
            self._log(plugin_id, "error", f"Аварийное завершение runtime: {reason or 'неизвестная причина'}")

    # ---------------- state ----------------
    def _load_state(self) -> None:
        path = storage.state_path()
        if not path.exists():
            self._save_state()
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                self._state = {"plugins": data.get("plugins") or {}, "config": data.get("config") or {}}
        except Exception:
            # keep empty state but don't destroy file
            backup = path.with_suffix(".broken.json")
            try:
                shutil.copy2(path, backup)
            except Exception:
                pass
            self._state = {"plugins": {}, "config": {}}

    def _save_state(self) -> None:
        with self._lock:
            path = storage.state_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(f".{threading.get_ident()}.tmp")
            tmp.write_text(json.dumps(self._state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            tmp.replace(path)

    def _plugin_state(self, plugin_id: str) -> dict[str, Any]:
        plugins = self._state.setdefault("plugins", {})
        if plugin_id not in plugins:
            plugins[plugin_id] = {}
        return plugins[plugin_id]

    def _log(self, plugin_id: str, level: str, message: str) -> None:
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        line = f"[{ts}] [{level.upper()}] {message}"
        with self._lock:
            self._logs.setdefault(plugin_id, []).append(line)
            if len(self._logs[plugin_id]) > 1000:
                del self._logs[plugin_id][: len(self._logs[plugin_id]) - 1000]
        try:
            log_dir = storage.plugin_logs_dir(plugin_id)
            log_dir.mkdir(parents=True, exist_ok=True)
            with (log_dir / "plugin.log").open("a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass

    def _on_ui(self, plugin_id: str, payload: dict[str, Any]) -> None:
        self._log(plugin_id, "info", payload.get("message") or payload.get("title") or "ui event")
        if self._ui_callback:
            self._ui_callback(plugin_id, payload)

    def _on_speak(self, text: str) -> None:
        if self._speak_callback:
            self._speak_callback(text)

    def _on_command_register(self, plugin_id: str, name: str, description: str) -> None:
        self._registered_commands[name] = plugin_id
        self._log(plugin_id, "info", f"Зарегистрирована команда: {name} ({description})")

    def _on_log(self, plugin_id: str, level: str, message: str) -> None:
        self._log(plugin_id, level, message)

    def get_logs(self, plugin_id: str, limit: int = 200) -> list[str]:
        plugin_id = str(plugin_id or "").strip()
        if not plugin_id:
            with self._lock:
                all_lines = []
                for lines in self._logs.values():
                    all_lines.extend(lines)
            all_lines.sort()
            return all_lines[-limit:]
        with self._lock:
            lines = list(self._logs.get(plugin_id, []))
        if not lines:
            # try reading file tail
            path = storage.plugin_logs_dir(plugin_id) / "plugin.log"
            if path.exists():
                try:
                    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()[-limit:]
                except Exception:
                    lines = []
        return lines[-limit:]

    # ---------------- discovery ----------------
    def _manifest_for_installed(self, plugin_id: str) -> PluginManifest:
        install_dir = storage.installed_plugins_dir() / storage.sanitize_id(plugin_id)
        manifest_path = install_dir / "manifest.yaml"
        return load_manifest(manifest_path)

    def list_installed(self) -> list[dict[str, Any]]:
        storage.ensure_base_dirs()
        result: list[dict[str, Any]] = []
        with self._lock:
            plugins_state = {
                k: dict(v) for k, v in (self._state.get("plugins") or {}).items() if isinstance(v, dict)
            }
        for child in sorted(storage.installed_plugins_dir().iterdir(), key=lambda p: p.name.lower()):
            if not child.is_dir():
                continue
            manifest_path = child / "manifest.yaml"
            if not manifest_path.exists():
                continue
            try:
                manifest = load_manifest(manifest_path)
            except Exception as exc:
                result.append({
                    "id": child.name,
                    "name": child.name,
                    "version": "?",
                    "type": "unknown",
                    "runtime": "unknown",
                    "runtime_version": "",
                    "entry": "",
                    "description": f"Ошибка манифеста: {exc}",
                    "author": "",
                    "permissions": [],
                    "enabled": False,
                    "status": "error",
                    "install_dir": str(child),
                    "last_error": str(exc),
                })
                continue
            st = plugins_state.get(manifest.id, {})
            result.append({
                "id": manifest.id,
                "name": manifest.name,
                "version": manifest.version,
                "type": manifest.type,
                "runtime": manifest.runtime_name,
                "runtime_version": manifest.runtime_version,
                "entry": manifest.entry,
                "description": manifest.description,
                "author": manifest.author,
                "permissions": manifest.permissions,
                "enabled": bool(st.get("enabled", False)),
                "status": str(st.get("status", "installed")),
                "install_dir": str(child),
                "package_hash": st.get("package_hash", ""),
                "source": st.get("source", ""),
                "installed_at": st.get("installed_at", 0),
                "updated_at": st.get("updated_at", 0),
                "last_error": st.get("last_error", ""),
                "granted_permissions": _filter_permissions(manifest.permissions, st.get("granted_permissions")),
                "permissions_confirmed": (
                    st["permissions_confirmed"]
                    if isinstance(st.get("permissions_confirmed"), bool)
                    else isinstance(st.get("granted_permissions"), list)
                ),
            })
        return result

    def get_plugin(self, plugin_id: str) -> dict[str, Any] | None:
        for item in self.list_installed():
            if item["id"] == plugin_id:
                return item
        return None

    # ---------------- validation / packaging ----------------
    def validate_manifest_path(self, path: Path) -> PluginManifest:
        path = Path(path)
        if path.is_dir():
            path = path / "manifest.yaml"
        return load_manifest(path)

    def validate_package_path(self, path: Path) -> PluginManifest:
        return validate_package(Path(path))

    def build(self, project_dir: Path, output: Path | None = None) -> Path:
        return build_package(Path(project_dir), Path(output) if output else None)

    def init_project(self, target_dir: Path, *, name: str, plugin_id: str, plugin_type: str,
                     runtime: str, author: str = "", description: str = "") -> Path:
        return init_plugin_project(Path(target_dir), name=name, plugin_id=plugin_id,
                                   plugin_type=plugin_type, runtime=runtime,
                                   author=author, description=description)

    # ---------------- install / uninstall ----------------
    def install(self, source: str, *, grant_permissions: bool = False,
                allow_dependencies: bool = False) -> dict[str, Any]:
        """Install from local .jarvis, local directory, or GitHub URL.
        Dependencies are never auto-installed without allow_dependencies=True (user confirmation).
        """
        source = str(source).strip()
        if not source:
            raise ManifestError("Не указан источник установки")
        storage.ensure_base_dirs()

        tmp_dir = Path(tempfile.mkdtemp(prefix="jarvis-plugin-install-"))
        try:
            package_path, origin = self._resolve_source_to_package(source, tmp_dir)
            manifest = validate_package(package_path)
            package_hash = compute_package_hash(package_path)

            # runtime availability check
            available, detail = self.runtime_registry.ensure_available(manifest.runtime_name)
            # allow install but warn in status? better install and mark unavailable for run
            install_dir = storage.installed_plugins_dir() / storage.sanitize_id(manifest.id)
            was_update = install_dir.exists()

            # Resolve dependencies before mutating installed state
            installed_dep_ids: list[str] = []
            if manifest.dependencies:
                from .dependencies import DependencyConfirmationError, DependencyResolver
                resolver = DependencyResolver()
                root_dir = Path(source).expanduser().resolve() if Path(source).expanduser().is_dir() else None
                plan = resolver.resolve_graph(manifest, root_dir)
                if plan and not allow_dependencies:
                    summary = [
                        {"id": m.id, "version": m.version, "name": m.name,
                         "source": d.repository or d.name}
                        for d, _p, m in plan
                    ]
                    raise DependencyConfirmationError(
                        "Пакет требует установки зависимостей. Подтвердите установку зависимостей.",
                        summary,
                    )
                for dep_spec, dep_pkg, dep_manifest in plan:
                    # Recursively install dependency (its transitive deps are in plan already,
                    # but allow_dependencies=True with nested deps could fetch again; install with allow_dependencies=True)
                    self.install(str(dep_pkg), grant_permissions=False, allow_dependencies=True)
                    installed_dep_ids.append(dep_manifest.id)

            safe_extract(package_path, install_dir)
            shutil.copy2(package_path, storage.plugin_packages_dir() / f"{storage.sanitize_id(manifest.id)}-{manifest.version}.jarvis")

            with self._lock:
                st = self._plugin_state(manifest.id)
                prev_granted = st.get("granted_permissions")
                prev_confirmed = st.get("permissions_confirmed")
                confirmed = (
                    True if grant_permissions
                    else prev_confirmed if isinstance(prev_confirmed, bool)
                    else isinstance(prev_granted, list)
                )
                st.update({
                    "enabled": bool(st.get("enabled", False)),
                    "status": "installed",
                    "package_hash": package_hash,
                    "source": origin,
                    "installed_at": st.get("installed_at") or time.time(),
                    "updated_at": time.time(),
                    "last_error": "" if available else f"Runtime {manifest.runtime_name} недоступен: {detail}",
                    "granted_permissions": list(manifest.permissions) if grant_permissions else _filter_permissions(manifest.permissions, prev_granted or []),
                    "permissions_confirmed": confirmed,
                })
                self._save_state()
            self._log(manifest.id, "info", f"{'Обновлён' if was_update else 'Установлен'} плагин {manifest.name} {manifest.version} из {origin}")
            return self.get_plugin(manifest.id) or {"id": manifest.id}
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def _resolve_source_to_package(self, source: str, tmp_dir: Path) -> tuple[Path, str]:
        # Local .jarvis
        local = Path(source).expanduser()
        if local.exists() and local.is_file() and local.suffix.lower() == ".jarvis":
            return local.resolve(), str(local.resolve())
        # Local project dir
        if local.exists() and local.is_dir():
            manifest_path = local / "manifest.yaml"
            if manifest_path.exists():
                pkg = build_package(local, tmp_dir / "package.jarvis")
                return pkg, str(local.resolve())
            raise ManifestError(f"В директории нет manifest.yaml: {local}")
        # GitHub / git URL
        if source.startswith("https://github.com/") or source.startswith("http://github.com/") or source.endswith(".git") or source.startswith("git@github.com:"):
            return self._install_from_git(source, tmp_dir)
        # maybe a direct .jarvis URL
        if source.startswith("https://") and source.lower().endswith(".jarvis"):
            pkg = tmp_dir / "downloaded.jarvis"
            self._download_file(source, pkg)
            return pkg, source
        raise ManifestError(
            "Источник не распознан. Используйте путь к .jarvis, директорию проекта, GitHub URL или URL на .jarvis файл."
        )

    def _download_file(self, url: str, dest: Path) -> None:
        try:
            safe_url = validate_public_http_url(url)
        except ValueError as exc:
            raise ManifestError(f"Небезопасный URL пакета: {exc}") from exc
        import requests
        with requests.get(safe_url, stream=True, timeout=(10, 30), allow_redirects=False) as r:
            if 300 <= r.status_code < 400:
                raise ManifestError(f"Редиректы при скачивании пакета запрещены (HTTP {r.status_code})")
            r.raise_for_status()
            total = 0
            with dest.open("wb") as f:
                for chunk in r.iter_content(chunk_size=1024 * 64):
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > 60 * 1024 * 1024:
                        raise ManifestError("Слишком большой файл пакета")
                    f.write(chunk)

    def _install_from_git(self, url: str, tmp_dir: Path) -> tuple[Path, str]:
        # Safe clone via git (no shell, no local/file URLs). User confirmation should happen in CLI/UI.
        try:
            ensure_plugin_subprocess_allowed("git clone")
        except UnsupportedPlatformError as exc:
            raise ManifestError(str(exc)) from exc
        git = find_executable("git")
        if not git:
            raise ManifestError("Для установки из GitHub требуется git")
        # Normalize: allow github.com/owner/repo
        normalized = url.strip()
        if normalized.startswith("github.com/"):
            normalized = "https://" + normalized
        if not re.fullmatch(r"(?:https://github\.com/|git@github\.com:)[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:\.git)?/?", normalized):
            raise ManifestError(f"Разрешены только GitHub репозитории (https://github.com/owner/repo или git@github.com:owner/repo): {url}")
        repo_dir = tmp_dir / "repo"
        # try shallow clone; tag/branch handled later
        cmd = [git, "clone", "--depth", "1", "--", normalized, str(repo_dir)]
        try:
            proc = run_plugin_command(cmd, timeout=120)
        except TimeoutExpired as exc:
            raise ManifestError("Таймаут клонирования репозитория (120s)") from exc
        if proc.returncode != 0:
            stderr = (proc.stderr or proc.stdout or "").strip()
            raise ManifestError(f"Не удалось клонировать репозиторий: {stderr[:1000]}")
        # If repo contains built .jarvis, prefer it; else build from source.
        jarvis_files = list(repo_dir.glob("*.jarvis")) + list((repo_dir / "dist").glob("*.jarvis"))
        if jarvis_files:
            # pick newest
            jarvis_files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
            return jarvis_files[0], normalized
        if (repo_dir / "manifest.yaml").exists():
            pkg = build_package(repo_dir, tmp_dir / "package.jarvis")
            return pkg, normalized
        raise ManifestError("В репозитории не найден manifest.yaml или .jarvis пакет")

    def uninstall(self, plugin_id: str) -> bool:
        plugin_id = str(plugin_id).strip()
        existing = self.get_plugin(plugin_id)
        runtime_name = (existing or {}).get("runtime", "lua")
        with self._lock:
            was_running = plugin_id in self._running
        if self._is_persistent_runtime(runtime_name) or was_running:
            self.stop(plugin_id)
        install_dir = storage.installed_plugins_dir() / storage.sanitize_id(plugin_id)
        # find actual by manifest if exists
        target_id = plugin_id
        if install_dir.exists() and (install_dir / "manifest.yaml").exists():
            try:
                target_id = load_manifest(install_dir / "manifest.yaml").id
            except Exception:
                pass
        with self._lock:
            if plugin_id in self._running:
                self.stop(plugin_id)
            self._state.get("plugins", {}).pop(target_id, None)
            self._state.get("plugins", {}).pop(plugin_id, None)
            self._save_state()
        removed = False
        # remove install dir by sanitized id or matching manifest id
        for child in list(storage.installed_plugins_dir().iterdir()) if storage.installed_plugins_dir().exists() else []:
            if not child.is_dir():
                continue
            if child.name == storage.sanitize_id(plugin_id):
                shutil.rmtree(child, ignore_errors=True)
                removed = True
                continue
            m = child / "manifest.yaml"
            if m.exists():
                try:
                    man = load_manifest(m)
                    if man.id == plugin_id:
                        shutil.rmtree(child, ignore_errors=True)
                        removed = True
                except Exception:
                    pass
        if removed:
            self._log(plugin_id, "info", "Плагин удалён")
        return removed

    def set_enabled(self, plugin_id: str, enabled: bool) -> dict[str, Any]:
        if not enabled:
            plugin = self.get_plugin(plugin_id)
            rt_name = (plugin or {}).get("runtime", "lua")
            if self._is_persistent_runtime(rt_name) or plugin_id in self._running:
                rt = self.runtime_registry.get(rt_name)
                if plugin_id in self._running or (rt is not None and rt.is_running(plugin_id)):
                    self.stop(plugin_id)
        with self._lock:
            st = self._plugin_state(plugin_id)
            st["enabled"] = bool(enabled)
            st["status"] = "enabled" if enabled else "disabled"
            self._save_state()
        self._log(plugin_id, "info", "Включён" if enabled else "Выключен")
        return self.get_plugin(plugin_id) or {"id": plugin_id, "enabled": enabled}

    # ---------------- execution ----------------
    def _context_for(self, manifest: PluginManifest) -> PluginContext:
        st = self._plugin_state(manifest.id)
        permissions = set(_filter_permissions(manifest.permissions, st.get("granted_permissions")))
        install_dir = storage.installed_plugins_dir() / storage.sanitize_id(manifest.id)
        data_dir = storage.plugin_data_dir(manifest.id)
        data_dir.mkdir(parents=True, exist_ok=True)
        config = (self._state.get("config", {}) or {}).get(manifest.id) or {}
        return PluginContext(
            plugin_id=manifest.id,
            manifest=manifest,
            install_dir=install_dir,
            data_dir=data_dir,
            permissions=permissions,
            config=config,
            host_api=self.host_api,
        )

    def run(self, plugin_id: str, *, event: str = "load", payload: dict[str, Any] | None = None,
            timeout: float = 30.0) -> RuntimeResult:
        plugin = self.get_plugin(plugin_id)
        if not plugin:
            return RuntimeResult(False, error=f"Плагин не найден: {plugin_id}")
        manifest = self._manifest_for_installed(plugin_id)
        runtime = self.runtime_registry.get(manifest.runtime_name)
        if not runtime:
            return RuntimeResult(False, error=f"Runtime не поддерживается: {manifest.runtime_name}")

        available, detail = runtime.is_available()
        if not available:
            with self._lock:
                self._plugin_state(manifest.id)["last_error"] = detail
                self._plugin_state(manifest.id)["status"] = "runtime-missing"
                self._save_state()
            return RuntimeResult(False, error=f"Runtime {manifest.runtime_name} недоступен: {detail}")

        context = self._context_for(manifest)
        persistent = bool(getattr(runtime, "is_persistent", False))
        logs_live = bool(getattr(runtime, "logs_live", False))
        if not persistent or event in ("load", "unload"):
            self._log(manifest.id, "info", f"Событие {event}: запуск")
        if not persistent:
            with self._lock:
                self._plugin_state(manifest.id)["status"] = "running"
                self._save_state()
        merged_payload = {"plugin_id": manifest.id, "name": manifest.name, "type": manifest.type}
        merged_payload.update(payload or {})
        try:
            result = runtime.run(context, event=event, payload=merged_payload, timeout=timeout)
        except Exception as exc:
            result = RuntimeResult(False, error=str(exc))

        if persistent:
            try:
                live = bool(runtime.is_running(manifest.id))
            except Exception:
                live = False
            with self._lock:
                st = self._plugin_state(manifest.id)
                if live and manifest.id not in self._running:
                    self._running[manifest.id] = {"runtime": manifest.runtime_name, "pid_since": time.time()}
                elif not live:
                    self._running.pop(manifest.id, None)
                if result.ok:
                    st["last_error"] = ""
                    st["status"] = "stopped" if (event == "unload" or not live) else "running"
                    is_err = False
                elif result.data.get("stopped") or result.data.get("terminated") or st.get("status") == "stopped":
                    st["status"] = "stopped"
                    st["last_error"] = ""
                    is_err = False
                else:
                    st["status"] = "error"
                    st["last_error"] = result.error or result.message or "Ошибка выполнения"
                    is_err = True
                status_value = st["status"]
                last_err = st["last_error"]
                self._save_state()
            if result.ok and event in ("load", "unload"):
                self._log(manifest.id, "info", result.message or status_value)
            elif is_err:
                self._log(manifest.id, "error", last_err)
                if result.output and not logs_live:
                    for line in result.output.splitlines()[-30:]:
                        self._log(manifest.id, "info", line)
            return result

        with self._lock:
            st = self._plugin_state(manifest.id)
            if result.ok:
                st["status"] = "ok"
                st["last_error"] = ""
            else:
                st["status"] = "error"
                st["last_error"] = result.error or result.message
            self._save_state()
        if result.ok:
            if result.output:
                for line in result.output.splitlines()[-50:]:
                    self._log(manifest.id, "info", line)
            self._log(manifest.id, "info", result.message or f"Событие {event} выполнено")
        else:
            self._log(manifest.id, "error", result.error or result.message or "Ошибка выполнения")
            if result.output:
                for line in result.output.splitlines()[-30:]:
                    self._log(manifest.id, "info", line)
        return result

    def start(self, plugin_id: str, *, timeout: float = 30.0) -> RuntimeResult:
        plugin = self.get_plugin(plugin_id)
        if not plugin:
            return RuntimeResult(False, error=f"Плагин не найден: {plugin_id}")
        self.set_enabled(plugin_id, True)
        return self.run(plugin_id, event="load", payload={"action": "start"}, timeout=timeout)

    def stop(self, plugin_id: str, *, timeout: float = 5.0) -> RuntimeResult:
        plugin = self.get_plugin(plugin_id)
        if not plugin:
            return RuntimeResult(False, error=f"Плагин не найден: {plugin_id}")
        res = self.run(plugin_id, event="unload", payload={"action": "stop"}, timeout=timeout)
        with self._lock:
            st = self._plugin_state(plugin_id)
            st["status"] = "stopped"
            self._running.pop(plugin_id, None)
            self._save_state()
        return res

    def restart(self, plugin_id: str, *, timeout: float = 30.0) -> RuntimeResult:
        plugin = self.get_plugin(plugin_id)
        if not plugin:
            return RuntimeResult(False, error=f"Плагин не найден: {plugin_id}")
        self.stop(plugin_id, timeout=min(5.0, timeout))
        return self.start(plugin_id, timeout=timeout)

    def reload(self, plugin_id: str) -> RuntimeResult:
        return self.restart(plugin_id)

    def close(self) -> None:
        """Stop all live runtime processes owned by this manager (idempotent)."""
        for name in ("lua", "python", "node", "ruby", "wasm"):
            rt = self.runtime_registry.get(name)
            if rt is not None and hasattr(rt, "stop_all"):
                try:
                    rt.stop_all(timeout=3.0)
                except Exception:
                    pass

    def __enter__(self) -> "PluginManager":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    # ---------------- config ----------------
    def get_config(self, plugin_id: str) -> dict[str, Any]:
        return dict((self._state.get("config", {}) or {}).get(plugin_id) or {})

    def set_config(self, plugin_id: str, config: dict[str, Any]) -> None:
        self._state.setdefault("config", {})[plugin_id] = dict(config or {})
        self._save_state()

    def set_granted_permissions(self, plugin_id: str, permissions: list[str]) -> None:
        manifest = self._manifest_for_installed(plugin_id)
        with self._lock:
            st = self._plugin_state(manifest.id)
            st["granted_permissions"] = _filter_permissions(manifest.permissions, permissions)
            st["permissions_confirmed"] = True
            self._save_state()

    # ---------------- diagnostics ----------------
    def doctor(self) -> dict[str, Any]:
        runtimes = [asdict(r) for r in self.runtime_registry.list()]
        plugins = self.list_installed()
        return {
            "plugins_count": len(plugins),
            "enabled_count": sum(1 for p in plugins if p.get("enabled")),
            "runtimes": runtimes,
            "paths": {
                "installed": str(storage.installed_plugins_dir()),
                "packages": str(storage.plugin_packages_dir()),
                "cache": str(storage.plugin_cache_dir()),
            },
        }
