"""Strict configuration parsing for outbound MCP client connections."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

import yaml

_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,47}$")
_ENV_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


class MCPConfigError(ValueError):
    """Raised when an MCP server configuration is invalid."""


def _expand_env(value: str, *, field_name: str) -> str:
    def replace(match: re.Match[str]) -> str:
        key = match.group(1)
        result = os.environ.get(key)
        if result is None:
            raise MCPConfigError(f"{field_name}: environment variable {key} is not set")
        return result

    return _ENV_RE.sub(replace, value)


@dataclass(frozen=True)
class MCPServerConfig:
    name: str
    transport: str
    enabled: bool = False
    command: str = ""
    args: tuple[str, ...] = ()
    env: dict[str, str] = field(default_factory=dict)
    cwd: str | None = None
    url: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    allow_insecure_http: bool = False

    @classmethod
    def from_mapping(cls, name: str, raw: object) -> "MCPServerConfig":
        if not isinstance(name, str) or not _NAME_RE.fullmatch(name):
            raise MCPConfigError("server ID must be 1-48 characters: letters, digits, dot, underscore or hyphen")
        if not isinstance(raw, dict):
            raise MCPConfigError(f"servers.{name} must be a mapping")

        transport = str(raw.get("transport", "")).strip().lower().replace("-", "_")
        if transport not in {"stdio", "streamable_http"}:
            raise MCPConfigError(f"servers.{name}.transport must be stdio or streamable_http")

        enabled = raw.get("enabled", False)
        if not isinstance(enabled, bool):
            raise MCPConfigError(f"servers.{name}.enabled must be true or false")

        if transport == "stdio":
            command = str(raw.get("command", "")).strip()
            args = raw.get("args", [])
            env = raw.get("env", {})
            cwd = raw.get("cwd")
            if not command:
                raise MCPConfigError(f"servers.{name}.command is required for stdio")
            if not isinstance(args, list) or not all(isinstance(item, str) for item in args):
                raise MCPConfigError(f"servers.{name}.args must be a list of strings")
            if not isinstance(env, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in env.items()):
                raise MCPConfigError(f"servers.{name}.env must contain string values")
            if cwd is not None and not isinstance(cwd, str):
                raise MCPConfigError(f"servers.{name}.cwd must be a string")
            expanded_env = {key: _expand_env(value, field_name=f"servers.{name}.env.{key}") for key, value in env.items()}
            return cls(
                name=name, transport=transport, enabled=enabled, command=command,
                args=tuple(args), env=expanded_env,
                cwd=str(Path(cwd).expanduser()) if cwd else None,
            )

        url = str(raw.get("url", "")).strip()
        parsed = urlsplit(url)
        allow_insecure = raw.get("allow_insecure_http", False)
        if not isinstance(allow_insecure, bool):
            raise MCPConfigError(f"servers.{name}.allow_insecure_http must be boolean")
        if parsed.scheme not in {"https", "http"} or not parsed.hostname:
            raise MCPConfigError(f"servers.{name}.url must be an absolute HTTP(S) URL")
        local_hosts = {"localhost", "127.0.0.1", "::1"}
        if parsed.scheme == "http" and parsed.hostname not in local_hosts and not allow_insecure:
            raise MCPConfigError(
                f"servers.{name}: remote HTTP is disabled; use HTTPS or explicitly set allow_insecure_http: true"
            )
        headers = raw.get("headers", {})
        if not isinstance(headers, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in headers.items()):
            raise MCPConfigError(f"servers.{name}.headers must contain string values")
        expanded_headers = {
            key: _expand_env(value, field_name=f"servers.{name}.headers.{key}")
            for key, value in headers.items()
        }
        return cls(
            name=name, transport=transport, enabled=enabled, url=url,
            headers=expanded_headers, allow_insecure_http=allow_insecure,
        )


def load_server_configs(path: str | Path) -> dict[str, MCPServerConfig]:
    config_path = Path(path).expanduser()
    if not config_path.is_file():
        return {}
    try:
        data = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        raise MCPConfigError(f"cannot read {config_path}: {exc}") from exc
    if not isinstance(data, dict):
        raise MCPConfigError("root config must be a YAML mapping")
    # Dedicated mcp.yaml uses a top-level "servers" mapping. Continue to
    # read the legacy app config format for users who explicitly point here.
    if "servers" in data:
        servers = data.get("servers") or {}
    else:
        section = data.get("mcp", {}) or {}
        if not isinstance(section, dict):
            raise MCPConfigError("mcp must be a YAML mapping")
        servers = section.get("servers", {}) or {}
    if not isinstance(servers, dict):
        raise MCPConfigError("servers must be a YAML mapping")
    return {name: MCPServerConfig.from_mapping(name, value) for name, value in servers.items()}
