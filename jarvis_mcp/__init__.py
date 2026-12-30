"""JARVIS MCP client integration. This package never exposes an MCP server."""
from __future__ import annotations

import atexit
import os
import threading
from pathlib import Path

from .client import MCPManager

__all__ = ["MCPManager", "get_mcp_manager"]

_lock = threading.Lock()
_manager: MCPManager | None = None


def get_mcp_manager(config_path: str | Path | None = None, *, allow_stdio: bool = True) -> MCPManager:
    """Return the process-wide MCP client manager."""
    global _manager
    with _lock:
        if _manager is None:
            configured = os.environ.get("JARVIS_CONFIG")
            path = Path(configured).expanduser() if configured else (
                Path(config_path).expanduser() if config_path else Path(__file__).resolve().parents[1] / "config.yaml"
            )
            _manager = MCPManager(path, allow_stdio=allow_stdio)
            atexit.register(_manager.close)
        return _manager
