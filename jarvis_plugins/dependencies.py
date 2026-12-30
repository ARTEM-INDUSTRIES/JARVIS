from __future__ import annotations

import hashlib
import json
import re
import shutil
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from subprocess import TimeoutExpired
from typing import Any, Callable

from platform_adapter import UnsupportedPlatformError, ensure_plugin_subprocess_allowed, find_executable, run_plugin_command

from . import storage
from .manifest import DependencySpec, ManifestError, PluginManifest, load_manifest
from .package import build_package, validate_package


class DependencyError(ManifestError):
    pass


def _parse_ver(v: str) -> tuple[int, int, int] | None:
    m = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", str(v or ""))
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)


def version_matches(version: str, constraint: str) -> bool:
    """Check semver-ish version against simple constraints: '', '*', '1.2.0', '>=1.0.0', '^1.2.0', '~1.2.0', tags like 'v1.2.0'."""
    constraint = (constraint or "").strip()
    if not constraint or constraint == "*" or constraint == "latest":
        return True
    pv = _parse_ver(version)
    if pv is None:
        return version.lstrip("v") == constraint.lstrip("v")
    if constraint.startswith(">="):
        target = _parse_ver(constraint[2:])
        return pv >= target if target else False
    if constraint.startswith("<="):
        target = _parse_ver(constraint[2:])
        return pv <= target if target else False
    if constraint.startswith(">"):
        target = _parse_ver(constraint[1:])
        return pv > target if target else False
    if constraint.startswith("<"):
        target = _parse_ver(constraint[1:])
        return pv < target if target else False
    if constraint.startswith("^"):
        target = _parse_ver(constraint[1:])
        return bool(target and pv >= target and pv[0] == target[0])
    if constraint.startswith("~"):
        target = _parse_ver(constraint[1:])
        return bool(target and pv >= target and pv[0] == target[0] and pv[1] == target[1])
    target = _parse_ver(constraint)
    if target:
        return pv == target
    return constraint.lstrip("v") in {str(version).lstrip("v")}


def _github_repo_name(url: str) -> str:
    u = url.rstrip("/")
    if u.endswith(".git"):
        u = u[:-4]
    return u.rstrip("/").split("/")[-1]


class DependencyResolver:
    """Resolves manifest dependencies (local ids and GitHub repos) with caching,
    cycle detection and conflict checks.
    """

    def __init__(self, cache_dir: Path | None = None, timeout: int = 90):
        storage.ensure_base_dirs()
        self.cache_dir = Path(cache_dir or storage.plugin_cache_dir())
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.timeout = timeout

    # ---------------- fetching ----------------
    def fetch_github(self, repository: str, version: str = "", *, use_cache: bool = True) -> tuple[Path, PluginManifest]:
        """Fetch a GitHub repo (tag/commit/branch) or its .jarvis release asset, cached on disk."""
        repo_url = repository.strip()
        if not re.fullmatch(r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(\.git)?/?", repo_url):
            raise DependencyError(f"Поддерживаются только GitHub репозитории (https://github.com/...): {repository}")
        if not version:
            version = "HEAD"
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/@+-]{0,127}", version) or ".." in version:
            raise DependencyError(f"Некорректная версия/тег зависимости: {version!r}")
        try:
            ensure_plugin_subprocess_allowed("Загрузка git-зависимостей")
        except UnsupportedPlatformError as exc:
            raise DependencyError(str(exc)) from exc

        key = hashlib.sha256(f"{repo_url}@{version}".encode()).hexdigest()[:20]
        cache_pkg = self.cache_dir / f"{key}.jarvis"
        cache_manifest = self.cache_dir / f"{key}.manifest.json"

        if use_cache and cache_pkg.exists():
            manifest = validate_package(cache_pkg)
            return cache_pkg, manifest

        git = find_executable("git")
        if not git:
            raise DependencyError("Для загрузки зависимостей из GitHub нужен git")

        tmp = Path(tempfile.mkdtemp(prefix="jarvis-dep-"))
        try:
            repo_dir = tmp / "repo"
            cmd = [git, "clone", "--depth", "1"]
            if version != "HEAD":
                cmd += ["--branch", version]
            cmd += ["--", repo_url, str(repo_dir)]
            try:
                proc = run_plugin_command(cmd, timeout=self.timeout)
                if proc.returncode != 0 and version != "HEAD":
                    # branch/tag might be commit sha or non-branch tag -> full clone then checkout
                    proc_full = run_plugin_command(
                        [git, "clone", "--", repo_url, str(repo_dir)], timeout=self.timeout,
                    )
                    if proc_full.returncode != 0:
                        raise DependencyError(f"Не удалось клонировать {repo_url}: {(proc_full.stderr or '')[:500]}")
                    co = run_plugin_command(
                        [git, "-C", str(repo_dir), "checkout", "--detach", version], timeout=30,
                    )
                    if co.returncode != 0:
                        raise DependencyError(f"Версия/тег '{version}' не найден в {repo_url}")
                elif proc.returncode != 0:
                    raise DependencyError(f"Не удалось клонировать {repo_url}: {(proc.stderr or '')[:500]}")
            except TimeoutExpired as exc:
                raise DependencyError(f"Таймаут git-загрузки {repo_url} ({self.timeout}s)") from exc

            pkg: Path | None = None
            # Prefer prebuilt .jarvis asset in repo root/dist, otherwise build from manifest.
            candidates = list(repo_dir.glob("*.jarvis")) + list((repo_dir / "dist").glob("*.jarvis"))
            if candidates:
                pkg = candidates[0]
            else:
                if not (repo_dir / "manifest.yaml").exists():
                    # maybe package in subdirectory (one level)
                    subs = list(repo_dir.glob("*/manifest.yaml"))
                    if subs:
                        sub = subs[0].parent
                        pkg = build_package(sub, tmp / "dep.jarvis")
                    else:
                        raise DependencyError(f"В {repo_url} не найден manifest.yaml или .jarvis пакет")
                else:
                    pkg = build_package(repo_dir, tmp / "dep.jarvis")

            manifest = validate_package(pkg)
            shutil.copy2(pkg, cache_pkg)
            cache_manifest.write_text(json.dumps(manifest.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
            return cache_pkg, manifest
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def resolve_source_package(self, dep: DependencySpec, base_dir: Path | None = None) -> tuple[Path, PluginManifest]:
        # Local directory relative to base_dir
        if dep.repository:
            return self.fetch_github(dep.repository, dep.version)
        # Named dependency: find installed or local sibling package
        name = dep.name
        if not name:
            raise DependencyError("Не задано имя зависимости")
        # Check installed
        from .storage import installed_plugins_dir
        for child in installed_plugins_dir().iterdir() if installed_plugins_dir().exists() else []:
            mp = child / "manifest.yaml"
            if mp.exists():
                try:
                    m = load_manifest(mp)
                    if m.id == name and version_matches(m.version, dep.version):
                        return self._pack_installed(child), m
                except Exception:
                    continue
        # Local sibling folder
        if base_dir and (base_dir / name / "manifest.yaml").exists():
            folder = base_dir / name
            m = load_manifest(folder / "manifest.yaml")
            if not version_matches(m.version, dep.version):
                raise DependencyError(f"Локальная зависимость {name} имеет версию {m.version}, требуется {dep.version}")
            pkg = build_package(folder, self.cache_dir / f"{name}-{m.version}.jarvis")
            return pkg, m
        raise DependencyError(f"Зависимость '{name}' не найдена локально. Укажите repository (GitHub URL).")

    def _pack_installed(self, folder: Path) -> Path:
        return build_package(folder, self.cache_dir / f"{folder.name}-installed.jarvis")

    # ---------------- graph resolution ----------------
    def resolve_graph(self, root_manifest: PluginManifest, root_dir: Path | None = None) -> list[tuple[DependencySpec, Path, PluginManifest]]:
        """Return ordered (dependency, package_path, manifest) list (transitive, deduplicated).
        Raises DependencyError on cycles or version conflicts.
        """
        resolved: dict[str, tuple[Path, PluginManifest, DependencySpec]] = {}
        order: list[str] = []
        visiting: list[str] = []

        def visit(manifest: PluginManifest, source_dir: Path | None, stack: list[str]) -> None:
            for dep in manifest.dependencies:
                if dep.optional:
                    # optional dependencies are resolved only if easily available
                    pass
                ident = dep.repository or dep.name or ""
                # cycle detection by repo/name id
                key_hint = _github_repo_name(dep.repository) if dep.repository else (dep.name or ident)
                cycle_stack = stack + [key_hint]
                # Fetch package + manifest to inspect real id and nested dependencies
                try:
                    pkg, child_manifest = self.resolve_source_package(dep, source_dir)
                except DependencyError:
                    if dep.optional:
                        continue
                    raise
                real_id = child_manifest.id
                if real_id in stack or key_hint in stack:
                    raise DependencyError("Обнаружена циклическая зависимость: " + " -> ".join(cycle_stack + [real_id]))

                if real_id in resolved:
                    existing_manifest = resolved[real_id][1]
                    # Conflict if version constraint doesn't match already selected version
                    if not version_matches(existing_manifest.version, dep.version):
                        raise DependencyError(
                            f"Конфликт версий для зависимости {real_id}: уже выбрана {existing_manifest.version}, "
                            f"но {manifest.id} требует {dep.version}"
                        )
                    continue

                visiting.append(real_id)
                # verify constraint against fetched version
                if dep.version and not version_matches(child_manifest.version, dep.version):
                    # For git tags, manifest version might match tag; if not, enforce semver compatibility
                    raise DependencyError(
                        f"Несовместимая версия зависимости {real_id}: получена {child_manifest.version}, требуется {dep.version}"
                    )
                resolved[real_id] = (pkg, child_manifest, dep)
                visit(child_manifest, pkg.parent if pkg else source_dir, stack + [real_id, key_hint])
                if real_id not in order:
                    order.append(real_id)
                visiting.remove(real_id)

        visit(root_manifest, root_dir, [])
        result = []
        for rid in order:
            pkg, m, d = resolved[rid]
            result.append((d, pkg, m))
        return result


class DependencyConfirmationError(DependencyError):
    def __init__(self, message: str, plan: list[dict[str, Any]]):
        super().__init__(message)
        self.plan = plan
