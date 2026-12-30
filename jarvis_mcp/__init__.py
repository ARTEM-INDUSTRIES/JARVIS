"""Per-user MCP-only configuration for the outbound MCP client."""
from __future__ import annotations

import atexit
import os
import sys
import threading
from pathlib import Path

from .client import MCPManager

__all__ = [
    "MCPManager", "get_mcp_manager", "mcp_config_path", "ensure_mcp_config",
    "user_config_path", "ensure_user_config",
]

_lock = threading.Lock()
_manager: MCPManager | None = None


def mcp_config_path() -> Path:
    """Return the dedicated per-user MCP YAML path, never the app/repository config."""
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


def ensure_mcp_config() -> Path:
    """Create an empty, private MCP-only YAML file; never fetch or edit app config."""
    target = mcp_config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file():
        return target

    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    try:
        fd = os.open(target, flags, 0o600)
    except FileExistsError:
        if target.is_file():
            return target
        raise
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write("servers: {}\n")
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return target


# Backward-compatible names now resolve exclusively to the dedicated MCP file.
user_config_path = mcp_config_path
ensure_user_config = ensure_mcp_config


def get_mcp_manager(config_path: str | Path | None = None, *, allow_stdio: bool = True) -> MCPManager:
    """Return the process-wide MCP client manager using the user's dedicated MCP YAML."""
    global _manager
    with _lock:
        if _manager is None:
            path = Path(config_path).expanduser() if config_path else ensure_mcp_config()
            _manager = MCPManager(path, allow_stdio=allow_stdio)
            atexit.register(_manager.close)
        return _manager
