"""Presentation and workflow helpers for the plugin manager GUI.

Pure Python (no Qt, no network client imports) so the logic behind QML slots —
package preview, permission confirmation, drop-URL normalization, plugin cards,
runtime cards and Android limits — can be unit-tested with the real
``PluginManager`` and Lua runtime.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import unquote, urlparse

from platform_adapter import detect_platform, supports_plugin_subprocesses

from .manifest import PERMISSIONS, PluginManifest
from .package import validate_package

PERMISSION_ORDER = [
    "file.read",
    "file.write",
    "storage.read",
    "storage.write",
    "network.http",
    "ui.show",
    "ui.panel",
    "voice.speak",
    "voice.listen",
    "command.register",
    "command.execute",
    "event.subscribe",
    "job.run",
    "system.shutdown",
]

PERMISSION_INFO: dict[str, dict[str, str]] = {
    "file.read": {
        "title": "Чтение файлов",
        "description": "Читать файлы внутри каталога плагина и разрешённых данных",
        "risk": "low",
    },
    "file.write": {
        "title": "Запись файлов",
        "description": "Создавать и изменять файлы в разрешённых каталогах",
        "risk": "medium",
    },
    "storage.read": {
        "title": "Чтение хранилища",
        "description": "Читать собственное постоянное хранилище плагина",
        "risk": "low",
    },
    "storage.write": {
        "title": "Запись хранилища",
        "description": "Сохранять данные в собственное хранилище плагина",
        "risk": "low",
    },
    "network.http": {
        "title": "Сеть (HTTP)",
        "description": "Делать HTTP-запросы к внешним серверам от имени плагина",
        "risk": "high",
    },
    "ui.show": {
        "title": "Показ сообщений",
        "description": "Показывать уведомления и текст в интерфейсе JARVIS",
        "risk": "low",
    },
    "ui.panel": {
        "title": "Панель интерфейса",
        "description": "Обновлять данные своей панели в интерфейсе",
        "risk": "low",
    },
    "voice.speak": {
        "title": "Синтез речи",
        "description": "Озвучивать текст голосом ассистента",
        "risk": "medium",
    },
    "voice.listen": {
        "title": "Голосовые события",
        "description": "Получать и распознавать голосовые события",
        "risk": "high",
    },
    "command.register": {
        "title": "Регистрация команд",
        "description": "Добавлять собственные голосовые/текстовые команды",
        "risk": "medium",
    },
    "command.execute": {
        "title": "Выполнение команд",
        "description": "Вызывать зарегистрированные команды JARVIS",
        "risk": "high",
    },
    "event.subscribe": {
        "title": "Подписка на события",
        "description": "Подписываться на системные события JARVIS",
        "risk": "medium",
    },
    "job.run": {
        "title": "Запуск процессов",
        "description": "Запускать внешние программы и системные команды (shell/ОС)",
        "risk": "high",
    },
    "system.shutdown": {
        "title": "Завершение работы",
        "description": "Запрашивать выключение/перезагрузку системы (с подтверждением)",
        "risk": "high",
    },
}

_STATUS_LABELS = {
    "running": "Запущен",
    "stopped": "Остановлен",
    "ok": "Выполнено",
    "error": "Ошибка",
    "disabled": "Выключен",
    "enabled": "Включён",
    "installed": "Установлен",
    "runtime-missing": "Нет runtime",
}


def permission_label(perm: str) -> str:
    info = PERMISSION_INFO.get(str(perm))
    return f"{info['title']} ({perm})" if info else str(perm)


def permission_details(permissions: Iterable[str], granted: Iterable[str] = ()) -> list[dict[str, Any]]:
    granted_set = {str(g) for g in (granted or [])}
    result: list[dict[str, Any]] = []
    for perm in permissions or []:
        perm = str(perm)
        if perm not in PERMISSIONS:
            continue
        info = PERMISSION_INFO.get(perm, {"title": perm, "description": "", "risk": "medium"})
        result.append({
            "id": perm,
            "title": info["title"],
            "description": info["description"],
            "risk": info["risk"],
            "granted": perm in granted_set,
            "requested": True,
        })
    return result


def normalize_local_path(value: Any) -> str:
    """Convert a QML drop URL or user path to a local filesystem path.

    Handles percent-encoded UTF-8 paths (spaces, Cyrillic), ``file://localhost``
    and Windows drive letters (``file:///C:/...``). Non-file URLs are rejected so
    drag-and-drop cannot silently trigger remote downloads.
    """
    raw = str(value or "").strip()
    if not raw:
        raise ValueError("Не указан путь к пакету")
    if raw.lower().startswith("file:"):
        parsed = urlparse(raw)
        if parsed.scheme.lower() != "file":
            raise ValueError(f"Поддерживаются только локальные файлы: {raw}")
        if parsed.netloc and parsed.netloc.lower() not in {"", "localhost"}:
            raise ValueError(f"Сетевой путь file:// не поддерживается: {raw}")
        path = unquote(parsed.path)
        # Windows drive: /C:/foo -> C:/foo (or /C|/foo form from some shells)
        if re.match(r"^/[A-Za-z]:[\\/]", path) or re.match(r"^/[A-Za-z]\|/", path):
            path = path[1:].replace("|", ":", 1)
        return path
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", raw):
        raise ValueError(f"Для локальной установки нужен файл .jarvis, а не URL: {raw}")
    return unquote(raw) if "%20" in raw and not Path(raw).exists() else raw


def check_jarvis_path(path_str: str) -> Path:
    if not path_str:
        raise ValueError("Файл не выбран")
    path = Path(path_str).expanduser()
    if path.suffix.lower() != ".jarvis":
        raise ValueError(f"Ожидается файл с расширением .jarvis: {path.name or path}")
    if not path.is_file():
        raise ValueError(f"Файл пакета не найден: {path}")
    return path


def _dependency_info(dep: Any) -> dict[str, Any]:
    name = str(getattr(dep, "name", "") or "")
    repo = str(getattr(dep, "repository", "") or "")
    version = str(getattr(dep, "version", "") or "")
    optional = bool(getattr(dep, "optional", False))
    source = repo or name or "?"
    label = f"{source}" + (f" @ {version}" if version else "") + (" (необяз.)" if optional else "")
    return {
        "name": name,
        "repository": repo,
        "version": version,
        "optional": optional,
        "label": label,
    }


def inspect_package(source: Any, plugin_manager: Any = None) -> dict[str, Any]:
    """Validate a local ``.jarvis`` archive and return preview metadata.

    Never installs, never fetches dependencies and never grants permissions.
    Always returns a dict with ``ok`` (and ``error`` on failure).
    """
    raw_source = str(source or "")
    try:
        local_str = normalize_local_path(source)
        path = check_jarvis_path(local_str)
        manifest: PluginManifest = validate_package(path)
    except Exception as exc:
        return {
            "ok": False,
            "path": raw_source,
            "id": "",
            "name": "",
            "error": str(exc) or exc.__class__.__name__,
        }

    existing = None
    granted: list[str] = []
    if plugin_manager is not None:
        try:
            existing = plugin_manager.get_plugin(manifest.id)
        except Exception:
            existing = None
    if existing:
        granted = [p for p in existing.get("granted_permissions") or [] if p in manifest.permissions]

    details = permission_details(manifest.permissions, granted)
    for entry in details:
        # Preselect for the preview checkbox model: previously granted on update,
        # all requested on fresh install (user still confirms explicitly).
        entry["checked"] = (entry["id"] in granted) if existing else True

    deps = [_dependency_info(d) for d in manifest.dependencies]
    has_required_deps = any(not d["optional"] for d in deps)

    runtime_available = False
    runtime_detail = ""
    try:
        if plugin_manager is not None and hasattr(plugin_manager, "runtime_registry"):
            rt_reg = plugin_manager.runtime_registry
        else:
            from .runtime_registry import RuntimeRegistry
            rt_reg = RuntimeRegistry()
        runtime_available, runtime_detail = rt_reg.ensure_available(manifest.runtime_name)
    except Exception as exc:
        runtime_detail = str(exc)

    return {
        "ok": True,
        "path": str(path),
        "id": manifest.id,
        "name": manifest.name,
        "version": manifest.version,
        "type": manifest.type,
        "runtime": manifest.runtime_name,
        "runtime_version": manifest.runtime_version,
        "entry": manifest.entry,
        "author": manifest.author,
        "description": manifest.description,
        "permissions": list(manifest.permissions),
        "permission_details": details,
        "granted_permissions": list(granted),
        "dependencies": deps,
        "has_required_dependencies": has_required_deps,
        "runtime_available": bool(runtime_available),
        "runtime_detail": str(runtime_detail or ""),
        "already_installed": bool(existing),
        "installed_version": str((existing or {}).get("version", "")),
        "enabled": bool((existing or {}).get("enabled", False)),
        "error": "",
    }


def filter_confirmable_permissions(manifest_permissions: Iterable[str], selection: Any) -> list[str]:
    """Intersect user-selected permissions with manifest permissions and PERMISSIONS."""
    if not isinstance(selection, (list, tuple, set)):
        return []
    allowed = set(manifest_permissions or []) & PERMISSIONS
    seen: set[str] = set()
    result: list[str] = []
    for item in selection:
        if isinstance(item, str) and item in allowed and item not in seen:
            seen.add(item)
            result.append(item)
    return result


def needs_permission_confirmation(item: dict[str, Any] | None) -> bool:
    """True if the plugin declares permissions never explicitly confirmed by user."""
    if not item:
        return False
    perms = item.get("permissions") or []
    if not perms:
        return False
    return not bool(item.get("permissions_confirmed", False))


def permission_prompt_payload(item: dict[str, Any], action: str) -> dict[str, Any]:
    granted = list(item.get("granted_permissions") or [])
    perms = list(item.get("permissions") or [])
    details = permission_details(perms, granted)
    for d in details:
        # First confirmation: preselect all requested; otherwise preselect granted.
        d["checked"] = True if needs_permission_confirmation(item) else d["granted"]
    action_titles = {
        "start": "запуска",
        "restart": "перезапуска",
        "enable": "включения",
        "save": "сохранения разрешений",
    }
    return {
        "pluginId": str(item.get("id", "")),
        "name": str(item.get("name") or item.get("id") or ""),
        "version": str(item.get("version", "")),
        "action": action,
        "actionTitle": action_titles.get(action, action),
        "description": str(item.get("description", "")),
        "runtime": str(item.get("runtime", "")),
        "permissions": perms,
        "granted": granted,
        "missing": [p for p in perms if p not in granted],
        "permission_details": details,
    }


def format_details_text(item: dict[str, Any]) -> str:
    perms = list(item.get("permissions") or [])
    granted = list(item.get("granted_permissions") or [])
    granted_titles = [f"{permission_label(p)}" for p in granted] if granted else ["не выданы"]
    denied = [p for p in perms if p not in granted]
    lines = [
        f"Название: {item.get('name', '')}",
        f"ID: {item.get('id', '')}",
        f"Версия: {item.get('version', '')}",
        f"Тип: {item.get('type', '')} · Runtime: {item.get('runtime', '')} {item.get('runtime_version', '')}".strip(),
        f"Точка входа: {item.get('entry', '')}",
        f"Автор: {item.get('author') or '—'}",
        f"Статус: {_STATUS_LABELS.get(str(item.get('status')), item.get('status'))} ({item.get('status', '')}) · Включён: {'да' if item.get('enabled') else 'нет'}",
        f"Описание: {item.get('description') or '—'}",
        "Выданные права (" + str(len(granted)) + "/" + str(len(perms)) + "): " + ", ".join(granted_titles),
    ]
    if denied:
        lines.append("Не выданы (заблокированы sandbox): " + ", ".join(permission_label(p) for p in denied))
    lines.append(f"Каталог: {item.get('install_dir', '')}")
    if item.get("source"):
        lines.append(f"Источник: {item.get('source')}")
    if item.get("last_error"):
        lines.append(f"Последняя ошибка: {item.get('last_error')}")
    return "\n".join(lines)


def build_plugin_card(item: dict[str, Any], *, subprocess_supported: bool | None = None) -> dict[str, Any]:
    data = dict(item or {})
    status = str(data.get("status") or "installed")
    perms = list(data.get("permissions") or [])
    granted = list(data.get("granted_permissions") or [])
    is_running = status == "running" and data.get("runtime") in {"lua", "python", "node", "ruby", "wasm"}
    if subprocess_supported is None:
        subprocess_supported = supports_plugin_subprocesses()
    data.update({
        "status_label": _STATUS_LABELS.get(status, status),
        "is_running": is_running,
        "permissions_info": permission_details(perms, granted),
        "granted_count": len(granted),
        "requested_count": len(perms),
        "missing_permissions": [p for p in perms if p not in granted],
        "needs_permission_confirm": needs_permission_confirmation(data),
        "can_run": bool(subprocess_supported),
        "details_text": format_details_text(data),
    })
    return data


def build_plugin_cards(items: Iterable[dict[str, Any]], *, subprocess_supported: bool | None = None) -> list[dict[str, Any]]:
    if subprocess_supported is None:
        subprocess_supported = supports_plugin_subprocesses()
    return [build_plugin_card(item, subprocess_supported=subprocess_supported) for item in (items or [])]


def build_runtime_cards(infos: Iterable[Any], *, subprocess_supported: bool | None = None) -> list[dict[str, Any]]:
    if subprocess_supported is None:
        subprocess_supported = supports_plugin_subprocesses()
    cards: list[dict[str, Any]] = []
    for info in infos or []:
        raw = dict(info) if isinstance(info, dict) else dict(getattr(info, "__dict__", {}) or {})
        available = bool(raw.get("available")) and bool(subprocess_supported)
        hint = str(raw.get("install_hint") or "")
        detail = str(raw.get("detail") or "")
        if not subprocess_supported:
            hint = "На этой платформе внешние интерпретаторы и пакетные менеджеры недоступны (Android)."
            if not detail:
                detail = "Запуск внешних процессов отключён платформой."
        cards.append({
            "name": str(raw.get("name", "")),
            "title": str(raw.get("title") or raw.get("name") or ""),
            "available": available,
            "detail": detail,
            "builtin": bool(raw.get("builtin", True)),
            "supports_host_api": bool(raw.get("supports_host_api", False)),
            "install_hint": "" if available else hint,
            "status_label": ("ДОСТУПЕН" if available else ("ОТКЛЮЧЁН НА ПЛАТФОРМЕ" if not subprocess_supported else "НЕ НАЙДЕН")),
        })
    return cards


def platform_capabilities() -> dict[str, Any]:
    plat = detect_platform()
    return {
        "platform": plat,
        "is_android": plat == "android",
        "subprocesses_supported": bool(supports_plugin_subprocesses()),
    }
