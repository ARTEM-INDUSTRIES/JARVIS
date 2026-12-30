"""JARVIS MCP client integration. This package never exposes an MCP server."""
from __future__ import annotations

import atexit
import os
import shutil
import sys
import threading
from pathlib import Path

from .client import MCPManager

__all__ = ["MCPManager", "get_mcp_manager", "user_mcp_config_path", "ensure_user_mcp_config"]

_lock = threading.Lock()
_manager: MCPManager | None = None


def user_mcp_config_path() -> Path:
    """Return the per-user MCP YAML path, honoring an explicit override."""
    override = os.environ.get("JARVIS_MCP_CONFIG")
    if override:
        return Path(override).expanduser().resolve()
    if sys.platform == "win32":
        root = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
        return root / "Jarvis" / "mcp.yaml"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Jarvis" / "mcp.yaml"
    root = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return root / "jarvis" / "mcp.yaml"


def ensure_user_mcp_config() -> Path:
    """Seed a private per-user config from the repository template, without overwriting edits."""
    target = user_mcp_config_path()
    if target.exists():
        return target
    template = Path(__file__).resolve().parents[1] / "config" / "mcp.example.yaml"
    if not template.is_file():
        raise FileNotFoundError(f"MCP configuration template is missing: {template}")
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".tmp")
    try:
        shutil.copyfile(template, temporary)
        try:
            temporary.chmod(0o600)
        except OSError:
            pass
        try:
            temporary.replace(target)
        except FileExistsError:
            temporary.unlink(missing_ok=True)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def get_mcp_manager(config_path: str | Path | None = None, *, allow_stdio: bool = True) -> MCPManager:
    """Return the process-wide MCP client manager using the user's own YAML."""
    global _manager
    with _lock:
        if _manager is None:
            path = Path(config_path).expanduser() if config_path else ensure_user_mcp_config()
            _manager = MCPManager(path, allow_stdio=allow_stdio)
            atexit.register(_manager.close)
        return _manager
