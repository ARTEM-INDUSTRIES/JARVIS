"""Per-user configuration bootstrap for the outbound MCP client."""
from __future__ import annotations

import atexit
import os
import sys
import threading
from pathlib import Path
from urllib.request import Request, urlopen

import yaml

from .client import MCPManager

__all__ = ["MCPManager", "get_mcp_manager", "user_mcp_config_path", "ensure_user_mcp_config"]

_lock = threading.Lock()
_manager: MCPManager | None = None

_DEFAULT_TEMPLATE_URL = (
    "https://raw.githubusercontent.com/ARTEM-INDUSTRIES/JARVIS/"
    "main/config/mcp.example.yaml"
)
_MAX_TEMPLATE_BYTES = 1024 * 1024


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


def _download_template() -> bytes:
    """Download the canonical starter YAML from this project's GitHub repository."""
    url = os.environ.get("JARVIS_MCP_TEMPLATE_URL", _DEFAULT_TEMPLATE_URL).strip()
    if not url.startswith("https://"):
        raise ValueError("JARVIS_MCP_TEMPLATE_URL must use HTTPS")
    headers = {"User-Agent": "JARVIS-MCP-config-bootstrap"}
    token = os.environ.get("JARVIS_GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(url, headers=headers)
    with urlopen(request, timeout=10) as response:
        content = response.read(_MAX_TEMPLATE_BYTES + 1)
    if not content or len(content) > _MAX_TEMPLATE_BYTES:
        raise ValueError("GitHub MCP YAML template is empty or too large")
    try:
        data = yaml.safe_load(content.decode("utf-8"))
    except (UnicodeDecodeError, yaml.YAMLError) as exc:
        raise ValueError(f"GitHub MCP YAML template is not valid UTF-8 YAML: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("mcp", {}), dict):
        raise ValueError("GitHub MCP YAML template must contain a YAML mapping and an 'mcp' mapping")
    return content


def ensure_user_mcp_config() -> Path:
    """Download the GitHub starter on first use; never overwrite a user's local YAML."""
    target = user_mcp_config_path()
    if target.is_file():
        return target

    content = _download_template()
    target.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    try:
        fd = os.open(target, flags, 0o600)
    except FileExistsError:
        # Another process may have completed first-run setup after our initial check.
        if target.is_file():
            return target
        raise
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
    except Exception:
        target.unlink(missing_ok=True)
        raise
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
