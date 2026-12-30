from __future__ import annotations

from pathlib import Path

from platform_adapter import plugin_data_root


APP_NAME = "Jarvis"


def data_root() -> Path:
    return plugin_data_root(APP_NAME)


def plugins_root() -> Path:
    return data_root() / "plugins"


def installed_plugins_dir() -> Path:
    return plugins_root() / "installed"


def plugin_packages_dir() -> Path:
    return plugins_root() / "packages"


def plugin_cache_dir() -> Path:
    return plugins_root() / "cache"


def plugin_data_dir(plugin_id: str) -> Path:
    safe = sanitize_id(plugin_id)
    return plugins_root() / "data" / safe


def plugin_logs_dir(plugin_id: str) -> Path:
    safe = sanitize_id(plugin_id)
    return plugins_root() / "logs" / safe


def runtimes_dir() -> Path:
    return plugins_root() / "runtimes"


def registry_index_path() -> Path:
    return plugins_root() / "registry" / "index.json"


def state_path() -> Path:
    return plugins_root() / "state.json"


def ensure_base_dirs() -> None:
    for path in [
        installed_plugins_dir(),
        plugin_packages_dir(),
        plugin_cache_dir(),
        runtimes_dir(),
        registry_index_path().parent,
    ]:
        path.mkdir(parents=True, exist_ok=True)


def sanitize_id(plugin_id: str) -> str:
    raw = str(plugin_id or "").strip()
    if not raw:
        raise ValueError("Пустой идентификатор плагина")
    safe = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in raw)
    while "__" in safe:
        safe = safe.replace("__", "_")
    return safe.strip("._") or "plugin"
