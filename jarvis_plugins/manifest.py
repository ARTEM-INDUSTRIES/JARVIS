from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

PLUGIN_TYPES = {"voice", "custom", "command"}
RUNTIME_NAMES = {"lua", "python", "node", "ruby", "wasm"}
PERMISSIONS = {
    "file.read",
    "file.write",
    "ui.show",
    "ui.panel",
    "voice.speak",
    "voice.listen",
    "command.register",
    "command.execute",
    "job.run",
    "event.subscribe",
    "storage.read",
    "storage.write",
    "network.http",
    "system.shutdown",
}
SEMVER_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:[-+][0-9A-Za-z.-]+)?$")
ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{1,127}$")
RUNTIME_VERSION_HINTS = {
    "lua": re.compile(r"^(>=\s*)?5\.[45](\.\d+)?$"),
    "python": re.compile(r"^3(\.|$)"),
    "node": re.compile(r"^(18|20|22|24|25|26)(\.|$)"),
    "ruby": re.compile(r"^3(\.|$)"),
    "wasm": re.compile(r"^(1|wasi|wasm32)(\.|$)|^.*$"),
}


class ManifestError(ValueError):
    pass


@dataclass
class RuntimeSpec:
    name: str
    version: str = ""


@dataclass
class DependencySpec:
    repository: str = ""
    version: str = ""
    name: str = ""
    optional: bool = False

    @classmethod
    def from_value(cls, value: Any) -> "DependencySpec":
        if isinstance(value, str):
            # shorthand: github repo or local id
            if value.startswith("http://") or value.startswith("https://") or value.startswith("git@"):
                return cls(repository=value)
            return cls(name=value)
        if not isinstance(value, dict):
            raise ManifestError("Зависимость должна быть строкой или объектом")
        repo = str(value.get("repository") or value.get("repo") or value.get("url") or "").strip()
        version = str(value.get("version") or value.get("tag") or value.get("ref") or "").strip()
        name = str(value.get("name") or value.get("id") or "").strip()
        optional = bool(value.get("optional", False))
        if not repo and not name:
            raise ManifestError("У зависимости должен быть repository/url или name/id")
        return cls(repository=repo, version=version, name=name, optional=optional)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {}
        if self.repository:
            data["repository"] = self.repository
        if self.version:
            data["version"] = self.version
        if self.name:
            data["name"] = self.name
        if self.optional:
            data["optional"] = True
        return data


@dataclass
class PluginManifest:
    name: str
    id: str
    version: str
    description: str = ""
    author: str = ""
    type: str = "custom"
    runtime: RuntimeSpec = field(default_factory=lambda: RuntimeSpec("lua", "5.4"))
    entry: str = "entry.lua"
    permissions: list[str] = field(default_factory=list)
    dependencies: list[DependencySpec] = field(default_factory=list)
    homepage: str = ""
    license: str = ""
    config_schema: dict[str, Any] = field(default_factory=dict)
    hooks: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def runtime_name(self) -> str:
        return self.runtime.name

    @property
    def runtime_version(self) -> str:
        return self.runtime.version

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "id": self.id,
            "version": self.version,
            "description": self.description,
            "author": self.author,
            "type": self.type,
            "runtime": {"name": self.runtime.name, "version": self.runtime.version},
            "entry": self.entry,
            "permissions": list(self.permissions),
            "dependencies": [d.to_dict() for d in self.dependencies],
            "homepage": self.homepage,
            "license": self.license,
            "config_schema": self.config_schema,
            "hooks": self.hooks,
        }


def _expect(condition: bool, message: str) -> None:
    if not condition:
        raise ManifestError(message)


def _normalize_permissions(value: Any) -> list[str]:
    if value is None:
        return []
    _expect(isinstance(value, list), "permissions должен быть списком")
    result: list[str] = []
    for item in value:
        _expect(isinstance(item, str) and item.strip(), "Каждое разрешение должно быть непустой строкой")
        perm = item.strip()
        _expect(perm in PERMISSIONS, f"Неизвестное разрешение: {perm}")
        if perm not in result:
            result.append(perm)
    return result


def _normalize_dependencies(value: Any) -> list[DependencySpec]:
    if value is None:
        return []
    _expect(isinstance(value, list), "dependencies должен быть списком")
    return [DependencySpec.from_value(item) for item in value]


def _normalize_runtime(value: Any, manifest_type: str) -> RuntimeSpec:
    default = "lua" if manifest_type in {"voice", "custom", "command"} else "lua"
    if value is None:
        return RuntimeSpec(default, "5.4" if default == "lua" else "")
    if isinstance(value, str):
        name = value.strip().lower()
        return RuntimeSpec(name, "5.4" if name == "lua" else "")
    _expect(isinstance(value, dict), "runtime должен быть строкой или объектом")
    name = str(value.get("name") or default).strip().lower()
    version = str(value.get("version") or "").strip()
    return RuntimeSpec(name, version)


def parse_manifest(data: dict[str, Any], *, source: str = "manifest.yaml") -> PluginManifest:
    _expect(isinstance(data, dict), f"{source}: корень манифеста должен быть объектом")

    name = str(data.get("name") or "").strip()
    plugin_id = str(data.get("id") or "").strip()
    version = str(data.get("version") or "").strip()
    description = str(data.get("description") or "").strip()
    author = str(data.get("author") or "").strip()
    plugin_type = str(data.get("type") or "custom").strip().lower()
    entry = str(data.get("entry") or "entry.lua").strip()
    homepage = str(data.get("homepage") or "").strip()
    license_name = str(data.get("license") or "").strip()
    hooks = data.get("hooks") or {}
    config_schema = data.get("config_schema") or {}

    _expect(name, f"{source}: поле name обязательно")
    _expect(plugin_id, f"{source}: поле id обязательно")
    _expect(ID_RE.fullmatch(plugin_id), f"{source}: id должен содержать буквы/цифры/._- и быть длиной 2..128")
    _expect(version, f"{source}: поле version обязательно")
    _expect(SEMVER_RE.fullmatch(version), f"{source}: version должен быть semver, например 1.0.0")
    _expect(plugin_type in PLUGIN_TYPES, f"{source}: type должен быть одним из {sorted(PLUGIN_TYPES)}")
    _expect(entry, f"{source}: поле entry обязательно")
    _expect(isinstance(hooks, dict), f"{source}: hooks должен быть объектом")
    _expect(isinstance(config_schema, dict), f"{source}: config_schema должен быть объектом")

    runtime = _normalize_runtime(data.get("runtime"), plugin_type)
    _expect(runtime.name in RUNTIME_NAMES, f"{source}: неподдерживаемый runtime '{runtime.name}'")
    hint = RUNTIME_VERSION_HINTS.get(runtime.name)
    if runtime.version and hint and not hint.match(runtime.version):
        raise ManifestError(
            f"{source}: версия runtime '{runtime.version}' не подходит для {runtime.name}"
        )

    permissions = _normalize_permissions(data.get("permissions"))
    dependencies = _normalize_dependencies(data.get("dependencies"))

    # Entry safety: no absolute paths, no traversal.
    entry_path = Path(entry)
    _expect(not entry_path.is_absolute(), f"{source}: entry не должен быть абсолютным путём")
    _expect(".." not in entry_path.parts, f"{source}: entry не должен содержать '..'")

    return PluginManifest(
        name=name,
        id=plugin_id,
        version=version,
        description=description,
        author=author,
        type=plugin_type,
        runtime=runtime,
        entry=entry.replace("\\", "/"),
        permissions=permissions,
        dependencies=dependencies,
        homepage=homepage,
        license=license_name,
        config_schema=config_schema,
        hooks=hooks,
        raw=dict(data),
    )


def load_manifest(path: Path) -> PluginManifest:
    source = str(path)
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except FileNotFoundError as exc:
        raise ManifestError(f"Не найден манифест: {path}") from exc
    except Exception as exc:
        raise ManifestError(f"Не удалось прочитать {path}: {exc}") from exc
    return parse_manifest(data, source=source)


def dump_manifest(manifest: PluginManifest) -> str:
    return yaml.safe_dump(manifest.to_dict(), allow_unicode=True, sort_keys=False)
