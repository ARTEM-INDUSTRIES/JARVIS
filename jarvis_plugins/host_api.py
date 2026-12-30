from __future__ import annotations

import ipaddress
import json
import socket
import subprocess
import time
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

from platform_adapter import ensure_plugin_subprocess_allowed, run_plugin_command

from . import storage
from .runtime_base import PluginContext


class PermissionDenied(RuntimeError):
    pass


class ShutdownRequest(RuntimeError):
    """Raised inside host call when plugin requests shutdown (already confirmed)."""


def validate_public_http_url(url: str) -> str:
    """Validate URL for plugin network access: http(s), public IP, no credentials."""
    parsed = urlparse(str(url or "").strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Разрешены только публичные HTTP/HTTPS URL")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("URL с логином/паролем запрещены")
    host = parsed.hostname
    if host in {"localhost", "localhost.localdomain"} or host.endswith((".local", ".internal")):
        raise ValueError("Локальные адреса запрещены")
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
        for item in infos:
            addr = ipaddress.ip_address(item[4][0])
            if not addr.is_global:
                raise ValueError(f"Частные и локальные IP-адреса запрещены: {addr}")
    except socket.gaierror as exc:
        raise ValueError(f"Не удалось определить IP хоста: {exc}") from exc
    return parsed.geturl()


class JarvisHostAPI:
    """Controlled syscall bridge for plugins.

    Only this object touches host capabilities. Lua processes talk to it via JSON-RPC.
    Every method checks manifest-granted permissions from `context.permissions`.
    """

    def __init__(self, *, ui_callback: Callable[[str, dict[str, Any]], Any] | None = None,
                 speak_callback: Callable[[str], Any] | None = None,
                 command_register_callback: Callable[[str, str, str], Any] | None = None,
                 command_invoke_callback: Callable[[str, str], Any] | None = None,
                 shutdown_confirm_callback: Callable[[str], bool] | None = None,
                 shutdown_execute_callback: Callable[[], Any] | None = None,
                 log_callback: Callable[[str, str, str], Any] | None = None,
                 event_publish_callback: Callable[[str, str, dict[str, Any]], Any] | None = None,
                 event_subscribe_callback: Callable[[str, str], Any] | None = None,
                 context_updater: Callable[[Any], None] | None = None):
        self.context_updater = context_updater
        self.ui_callback = ui_callback
        self.speak_callback = speak_callback
        self.command_register_callback = command_register_callback
        self.command_invoke_callback = command_invoke_callback
        self.shutdown_confirm_callback = shutdown_confirm_callback
        self.shutdown_execute_callback = shutdown_execute_callback
        self.log_callback = log_callback
        self.event_publish_callback = event_publish_callback
        self.event_subscribe_callback = event_subscribe_callback

    def _check(self, context: PluginContext, permission: str) -> None:
        if permission not in context.permissions:
            raise PermissionDenied(f"Плагину {context.plugin_id} не разрешено: {permission}")

    def _data_root(self, context: PluginContext) -> Path:
        root = storage.plugin_data_dir(context.plugin_id).resolve()
        root.mkdir(parents=True, exist_ok=True)
        return root

    def _safe_data_path(self, context: PluginContext, relative: str) -> Path:
        root = self._data_root(context)
        raw = str(relative or "").strip()
        if not raw:
            return root
        # Disallow NUL and traversal segments
        if "\x00" in raw:
            raise PermissionError("Недопустимый путь")
        rel = Path(raw.replace("\\", "/"))
        if rel.is_absolute() or ".." in rel.parts:
            raise PermissionError("Разрешены только относительные пути без '..' внутри данных плагина")
        target = (root / rel).resolve()
        if not (target == root or root in target.parents):
            raise PermissionError("Выход за пределы данных плагина запрещён")
        # Also prevent symlink escapes
        if target.exists():
            real = target.resolve(strict=True)
            if not (real == root or root in real.parents):
                raise PermissionError("Переход по символической ссылке за пределы данных запрещён")
        return target

    def _safe_read_path(self, context: PluginContext, relative: str) -> Path:
        raw = str(relative or "").strip()
        if "\x00" in raw:
            raise PermissionError("Недопустимый путь")
        norm = raw.replace("\\", "/")
        rel_parts = Path(norm).parts
        if Path(norm).is_absolute() or ".." in rel_parts:
            raise PermissionError("Разрешены только относительные пути без '..'")
        # Allow reading bundled plugin assets read-only via assets/... path
        if norm.startswith("assets/"):
            assets_root = (context.install_dir / "assets").resolve()
            if not assets_root.is_dir():
                raise FileNotFoundError(raw)
            target = (assets_root / norm[len("assets/"):]).resolve()
            if not (target == assets_root or assets_root in target.parents):
                raise PermissionError("Недопустимый путь к ресурсам")
            return target
        return self._safe_data_path(context, relative)

    def handle_call(self, context: PluginContext, method: str, params: dict[str, Any]) -> Any:
        params = params if isinstance(params, dict) else {}
        if self.context_updater is not None:
            self.context_updater(context)

        # ---------------- logging / core ----------------
        if method == "log.write":
            level = str(params.get("level") or "info")
            message = str(params.get("message") or "")
            if self.log_callback:
                self.log_callback(context.plugin_id, level, message)
            return True

        # ---------------- UI (show) ----------------
        if method == "ui.show":
            self._check(context, "ui.show")
            message = str(params.get("message") or "")
            opts = params.get("opts") if isinstance(params.get("opts"), dict) else {}
            if self.ui_callback:
                self.ui_callback(context.plugin_id, {"message": message, "opts": opts})
            if self.log_callback:
                self.log_callback(context.plugin_id, "info", f"UI: {message}")
            return True

        if method == "ui.notify":
            self._check(context, "ui.show")
            title = str(params.get("title") or "Jarvis Plugin")
            message = str(params.get("message") or "")
            if self.ui_callback:
                self.ui_callback(context.plugin_id, {"title": title, "message": message, "opts": {"notify": True}})
            return True

        if method == "ui.panel":
            self._check(context, "ui.panel")
            spec = params.get("panel") if isinstance(params.get("panel"), dict) else {}
            if self.ui_callback:
                self.ui_callback(context.plugin_id, {"message": str(spec.get("title") or "Панель модуля"), "panel": spec, "opts": {}})
            return True

        # ---------------- Voice ----------------
        if method == "voice.speak":
            self._check(context, "voice.speak")
            text = str(params.get("text") or "").strip()
            if not text:
                return False
            if self.speak_callback:
                self.speak_callback(text)
            if self.ui_callback:
                self.ui_callback(context.plugin_id, {"message": f"🔊 {text}", "opts": {}})
            if self.log_callback:
                self.log_callback(context.plugin_id, "info", f"voice.speak: {text}")
            return True

        if method == "voice.event":
            self._check(context, "voice.listen")
            if self.log_callback:
                self.log_callback(context.plugin_id, "info", f"voice.event subscribed/emitted: {params}")
            return True

        # ---------------- Commands ----------------
        if method == "command.register":
            self._check(context, "command.register")
            name = str(params.get("name") or "").strip()
            description = str(params.get("description") or "").strip()
            if not name:
                raise ValueError("Имя команды пустое")
            if self.command_register_callback:
                self.command_register_callback(context.plugin_id, name, description)
            return True

        if method == "command.invoke":
            self._check(context, "command.execute")
            command = str(params.get("command") or params.get("name") or "").strip()
            if not command:
                raise ValueError("Команда не указана")
            if self.command_invoke_callback:
                return self.command_invoke_callback(command, str(params.get("args") or ""))
            raise ValueError(f"Вызов команды '{command}' недоступен в текущем окружении")

        # ---------------- Jobs ----------------
        if method == "job.run":
            self._check(context, "job.run")
            ensure_plugin_subprocess_allowed("job.run")
            argv = params.get("command")
            if isinstance(argv, str):
                # Never use shell=True; treat single string as executable without args for safety
                argv = [argv]
            if not isinstance(argv, list) or not argv or len(argv) > 64 or not all(isinstance(x, str) and x for x in argv):
                raise ValueError("job.run требует непустой массив непустых строк (command: ['prog', 'arg']), максимум 64 аргумента")
            timeout = max(1, min(int(params.get("timeout", 30)), 300))
            try:
                proc = run_plugin_command(argv, timeout=timeout)
                result = {"ok": proc.returncode == 0, "code": proc.returncode, "stdout": (proc.stdout or "")[:8000], "stderr": (proc.stderr or "")[:4000]}
                if self.log_callback:
                    self.log_callback(context.plugin_id, "info", f"job.run {argv[0]} -> {proc.returncode}")
                return result
            except FileNotFoundError as exc:
                raise ValueError(f"Программа не найдена: {argv[0]}") from exc
            except subprocess.TimeoutExpired as exc:
                out = exc.stdout if exc.stdout is not None else exc.output
                out_text = out.decode(errors="replace") if isinstance(out, bytes) else str(out or "")
                return {"ok": False, "code": None, "stdout": out_text[:8000], "stderr": f"Таймаут задачи ({timeout}s)"}

        # ---------------- Lifecycle: terminate / shutdown ----------------
        if method == "terminate":
            # Module can always stop itself
            raise PermissionError(f"__PLUGIN_TERMINATE__:{str(params.get('reason') or 'terminated by module')}")

        if method == "shutdown":
            self._check(context, "system.shutdown")
            if self.shutdown_confirm_callback is None:
                raise PermissionDenied("Завершение Jarvis требует подтверждения пользователя (недоступно в этом контексте)")
            confirmed = bool(self.shutdown_confirm_callback(context.plugin_id))
            if self.log_callback:
                self.log_callback(context.plugin_id, "warn", f"Запрос shutdown: подтверждение={'да' if confirmed else 'нет'}")
            if confirmed and self.shutdown_execute_callback:
                self.shutdown_execute_callback()
                return True
            return False

        # ---------------- Events ----------------
        if method == "event.emit":
            self._check(context, "event.subscribe")
            name = str(params.get("name") or "").strip()
            data = params.get("data") if isinstance(params.get("data"), dict) else {}
            if self.event_publish_callback:
                self.event_publish_callback(context.plugin_id, name, data)
            if self.log_callback:
                self.log_callback(context.plugin_id, "info", f"event.emit: {name}")
            return True

        if method == "event.subscribe":
            self._check(context, "event.subscribe")
            name = str(params.get("name") or "").strip()
            if self.event_subscribe_callback:
                self.event_subscribe_callback(context.plugin_id, name)
            if self.log_callback:
                self.log_callback(context.plugin_id, "info", f"event.subscribe: {name}")
            return True

        # ---------------- Storage ----------------
        if method == "storage.get":
            self._check(context, "storage.read")
            key = str(params.get("key") or "").strip()
            if not key:
                raise ValueError("Ключ storage пуст")
            path = self._safe_data_path(context, "storage.json")
            data = {}
            if path.exists():
                try:
                    data = json.loads(path.read_text(encoding="utf-8")) or {}
                except Exception:
                    data = {}
            return data.get(key, params.get("default"))

        if method == "storage.set":
            self._check(context, "storage.write")
            key = str(params.get("key") or "").strip()
            if not key:
                raise ValueError("Ключ storage пуст")
            path = self._safe_data_path(context, "storage.json")
            data = {}
            if path.exists():
                try:
                    data = json.loads(path.read_text(encoding="utf-8")) or {}
                except Exception:
                    data = {}
            data[key] = params.get("value")
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            return True

        # ---------------- Files ----------------
        if method == "file.read":
            self._check(context, "file.read")
            path = self._safe_read_path(context, str(params.get("path") or ""))
            if not path.exists() or not path.is_file():
                raise FileNotFoundError(str(params.get("path")))
            if path.stat().st_size > 1024 * 1024:
                raise ValueError("Файл слишком большой для file.read (макс 1 МБ)")
            return path.read_text(encoding="utf-8", errors="replace")

        if method == "file.write":
            self._check(context, "file.write")
            path = self._safe_data_path(context, str(params.get("path") or ""))
            content = str(params.get("content") or "")
            if len(content.encode("utf-8")) > 1024 * 1024:
                raise ValueError("Слишком большой контент для file.write (макс 1 МБ)")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
            return True

        if method == "file.list":
            self._check(context, "file.read")
            path = self._safe_read_path(context, str(params.get("path") or "."))
            if not path.exists():
                return []
            if path.is_file():
                return [{"name": path.name, "is_dir": False}]
            items = []
            for child in sorted(path.iterdir(), key=lambda p: p.name.lower()):
                items.append({"name": child.name, "is_dir": child.is_dir()})
            return items

        # ---------------- Network ----------------
        if method == "network.get":
            self._check(context, "network.http")
            url = validate_public_http_url(str(params.get("url") or ""))
            import requests
            headers = params.get("headers") if isinstance(params.get("headers"), dict) else {}
            safe_headers = {str(k): str(v) for k, v in headers.items() if str(k).lower() not in {"host", "content-length"}}
            resp = requests.get(url, headers=safe_headers, timeout=(5, 15), allow_redirects=False)
            return {"status": resp.status_code, "text": resp.text[:50000]}

        # ---------------- Runtime helper ----------------
        if method == "runtime.sleep":
            ms = max(0, min(int(params.get("ms") or 0), 5000))
            time.sleep(ms / 1000.0)
            return True

        raise ValueError(f"Неизвестный метод Jarvis API: {method}")
