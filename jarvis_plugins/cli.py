from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path
from subprocess import TimeoutExpired

from platform_adapter import UnsupportedPlatformError, ensure_plugin_subprocess_allowed, find_executable, run_plugin_command

from . import __version__
from .manifest import ManifestError, dump_manifest, load_manifest
from .manager import PluginManager
from .package import build_package, init_plugin_project, validate_package
from .runtime_registry import RuntimeRegistry


def _print(data: object) -> None:
    if isinstance(data, (dict, list)):
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(data)


_MAIN_MANAGERS: list[PluginManager] | None = None


def _manager() -> PluginManager:
    mgr = PluginManager()
    if _MAIN_MANAGERS is not None:
        _MAIN_MANAGERS.append(mgr)
    return mgr


def cmd_plugin_init(args: argparse.Namespace) -> int:
    target = Path(args.path).expanduser().resolve()
    name = args.name or target.name
    plugin_id = args.id or f"local.{name.lower().replace(' ', '-').replace('_','-')}"
    init_plugin_project(
        target,
        name=name,
        plugin_id=plugin_id,
        plugin_type=args.type,
        runtime=args.runtime,
        author=args.author or "",
        description=args.description or "",
    )
    print(f"Создан проект плагина: {target}")
    print(f"  manifest: {target / 'manifest.yaml'}")
    print(f"  entry:    {target}")
    return 0


def cmd_plugin_build(args: argparse.Namespace) -> int:
    project = Path(args.path).expanduser().resolve()
    out = Path(args.output).expanduser().resolve() if args.output else None
    pkg = build_package(project, out)
    print(str(pkg))
    return 0


def cmd_plugin_validate(args: argparse.Namespace) -> int:
    path = Path(args.path).expanduser().resolve()
    if path.is_dir():
        manifest = load_manifest(path / "manifest.yaml")
        print(f"OK: manifest валиден ({manifest.id} {manifest.version})")
        # also validate structure basics
        entry = path / manifest.entry
        if not entry.exists():
            print(f"ОШИБКА: entry не найден: {entry}", file=sys.stderr)
            return 2
        return 0
    manifest = validate_package(path)
    print(f"OK: пакет валиден ({manifest.id} {manifest.version})")
    return 0


def cmd_plugin_run(args: argparse.Namespace) -> int:
    mgr = _manager()
    path = Path(args.path).expanduser().resolve()
    temp_installed = False
    plugin_id = None
    if path.is_dir() or (path.is_file() and path.suffix.lower() == ".jarvis"):
        manifest = load_manifest(path / "manifest.yaml") if path.is_dir() else validate_package(path)
        existing = mgr.get_plugin(manifest.id)
        if not existing:
            mgr.install(str(path), grant_permissions=False)
            temp_installed = not args.keep_installed
        else:
            # Refresh from source without changing the existing permission grants.
            mgr.install(str(path), grant_permissions=False)
        plugin_id = manifest.id
    else:
        # treat as plugin id
        plugin_id = str(args.path)
    if args.grant_permissions:
        item = mgr.get_plugin(plugin_id)
        if item:
            mgr.set_granted_permissions(plugin_id, item.get("permissions") or [])
    try:
        item = mgr.get_plugin(plugin_id)
        if item:
            requested = set(item.get("permissions") or [])
            granted = set(item.get("granted_permissions") or [])
            missing = sorted(requested - granted)
            if missing:
                print("Плагину требуются права: " + ", ".join(missing))
                if sys.stdin and sys.stdin.isatty():
                    answer = input("Выдать перечисленные права этому плагину? [y/N]: ").strip().lower()
                    if answer in {"y", "yes", "д", "да"}:
                        mgr.set_granted_permissions(plugin_id, sorted(granted | requested))
                    else:
                        print("Запуск отменён. Выдать права позже можно через jarvis plugin grant.", file=sys.stderr)
                        return 3
                else:
                    print("Для запуска повторите команду с --grant-permissions либо заранее выдайте права через jarvis plugin grant.", file=sys.stderr)
                    return 3
        result = mgr.run(plugin_id, event=args.event, payload={"input": args.input or ""}, timeout=args.timeout)
        if result.output:
            print(result.output)
        if result.error:
            print(result.error, file=sys.stderr)
        val = (result.data or {}).get("value")
        if result.ok and val is not None:
            _print(val)
        elif result.message and not result.output:
            print(result.message)
        return 0 if result.ok else 1
    finally:
        if temp_installed and plugin_id and not args.keep_installed:
            mgr.uninstall(plugin_id)


def cmd_plugin_install(args: argparse.Namespace) -> int:
    from .dependencies import DependencyConfirmationError
    mgr = _manager()
    try:
        info = mgr.install(args.source, grant_permissions=args.grant_permissions and not args.no_permissions,
                           allow_dependencies=args.yes_deps)
    except DependencyConfirmationError as exc:
        print("Модуль требует зависимости:")
        for dep in exc.plan:
            print(f"  - {dep.get('name')} ({dep.get('id')}) v{dep.get('version')} из {dep.get('source')}")
            for perm in dep.get("permissions") or []:
                print(f"      запрошено право: {perm}")
        if args.no_deps:
            print("Установка отменена (--no-deps).", file=sys.stderr)
            return 3
        if not (sys.stdin and sys.stdin.isatty()):
            print("Установка зависимостей требует явного подтверждения: повторите с --yes-deps.", file=sys.stderr)
            return 3
        answer = input("Установить зависимости из указанных источников (без выдачи им прав)? [y/N]: ").strip().lower()
        if answer not in {"y", "yes", "д", "да"}:
            print("Установка отменена пользователем.", file=sys.stderr)
            return 3
        info = mgr.install(args.source, grant_permissions=args.grant_permissions and not args.no_permissions,
                           allow_dependencies=True)
    print(f"Установлен: {info.get('name')} ({info.get('id')}) v{info.get('version')}")
    print(f"Runtime: {info.get('runtime')}  Тип: {info.get('type')}")
    print(f"Путь: {info.get('install_dir')}")
    requested = info.get("permissions") or []
    granted = set(info.get("granted_permissions") or [])
    missing = [permission for permission in requested if permission not in granted]
    if missing:
        print("Права пока не выданы: " + ", ".join(missing))
        print(f"Выдать их можно командой: jarvis plugin grant {info.get('id')} " + " ".join(missing))
    if info.get("last_error"):
        print(f"Предупреждение: {info.get('last_error')}", file=sys.stderr)
    return 0


def cmd_plugin_permissions(args: argparse.Namespace) -> int:
    mgr = _manager()
    item = mgr.get_plugin(args.id)
    if not item:
        print(f"Плагин не найден: {args.id}", file=sys.stderr)
        return 1
    requested = item.get("permissions") or []
    granted = set(item.get("granted_permissions") or [])
    print(f"Плагин: {item.get('name')} ({args.id})")
    print("Запрошенные права:")
    if not requested:
        print("  (не требуются)")
    for permission in requested:
        marker = "✓" if permission in granted else "—"
        print(f"  {marker} {permission}")
    return 0


def cmd_plugin_grant(args: argparse.Namespace) -> int:
    mgr = _manager()
    item = mgr.get_plugin(args.id)
    if not item:
        print(f"Плагин не найден: {args.id}", file=sys.stderr)
        return 1
    requested = set(item.get("permissions") or [])
    invalid = sorted(set(args.permissions) - requested)
    if invalid:
        print("Эти права не запрошены плагином: " + ", ".join(invalid), file=sys.stderr)
        return 2
    current = set(item.get("granted_permissions") or [])
    mgr.set_granted_permissions(args.id, sorted(current | set(args.permissions)))
    print("Выданы права: " + (", ".join(args.permissions) if args.permissions else "(без изменений)"))
    return 0


def cmd_plugin_uninstall(args: argparse.Namespace) -> int:
    mgr = _manager()
    ok = mgr.uninstall(args.id)
    if not ok:
        print(f"Плагин не найден: {args.id}", file=sys.stderr)
        return 1
    print(f"Удалён: {args.id}")
    return 0


def cmd_plugin_list(args: argparse.Namespace) -> int:
    mgr = _manager()
    items = mgr.list_installed()
    if args.json:
        _print(items)
        return 0
    if not items:
        print("Установленных плагинов нет.")
        return 0
    for p in items:
        status = p.get("status", "")
        enabled = "on" if p.get("enabled") else "off"
        print(f"- {p['name']} ({p['id']}) v{p['version']} [{p['type']}/{p['runtime']}] {enabled} {status}")
    return 0


def cmd_plugin_info(args: argparse.Namespace) -> int:
    mgr = _manager()
    item = mgr.get_plugin(args.id)
    if not item:
        # try loading from path
        path = Path(args.id).expanduser()
        if path.exists():
            if path.is_dir():
                m = load_manifest(path / "manifest.yaml")
            else:
                m = validate_package(path)
            _print(m.to_dict())
            return 0
        print(f"Плагин не найден: {args.id}", file=sys.stderr)
        return 1
    if not args.json:
        logs = mgr.get_logs(args.id, limit=10)
        item = dict(item)
        item["recent_logs"] = logs
    _print(item)
    return 0


def cmd_plugin_enable(args: argparse.Namespace) -> int:
    mgr = _manager()
    item = mgr.set_enabled(args.id, True)
    print(f"Включён: {item.get('id', args.id)}")
    return 0


def cmd_plugin_disable(args: argparse.Namespace) -> int:
    mgr = _manager()
    item = mgr.set_enabled(args.id, False)
    print(f"Выключен: {item.get('id', args.id)}")
    return 0


def cmd_plugin_start(args: argparse.Namespace) -> int:
    mgr = _manager()
    res = mgr.start(args.id)
    if res.output:
        print(res.output)
    if not res.ok:
        print(res.error or "Ошибка запуска", file=sys.stderr)
        return 1
    print(res.message or "Запущен")
    return 0


def cmd_plugin_stop(args: argparse.Namespace) -> int:
    mgr = _manager()
    res = mgr.stop(args.id)
    if not res.ok:
        print(res.error or "Ошибка остановки", file=sys.stderr)
        return 1
    print(res.message or "Остановлен")
    return 0


def cmd_plugin_restart(args: argparse.Namespace) -> int:
    mgr = _manager()
    res = mgr.restart(args.id)
    if not res.ok:
        print(res.error or "Ошибка перезапуска", file=sys.stderr)
        return 1
    print(res.message or "Перезапущен")
    return 0


def cmd_plugin_logs(args: argparse.Namespace) -> int:
    mgr = _manager()
    for line in mgr.get_logs(args.id, limit=args.limit):
        print(line)
    return 0


def cmd_plugin_search(args: argparse.Namespace) -> int:
    # Local catalog: search installed + known example registry file if present.
    mgr = _manager()
    query = (args.query or "").lower().strip()
    results = []
    for item in mgr.list_installed():
        hay = " ".join([str(item.get(k, "")) for k in ("name", "id", "description", "type", "runtime")]).lower()
        if not query or query in hay:
            results.append({"source": "installed", **item})

    # Also search local examples catalog
    examples_dir = Path(__file__).resolve().parents[1] / "plugins" / "examples"
    if examples_dir.exists():
        for manifest_path in examples_dir.glob("*/manifest.yaml"):
            try:
                m = load_manifest(manifest_path)
                hay = f"{m.name} {m.id} {m.description} {m.type} {m.runtime_name}".lower()
                if not query or query in hay:
                    results.append({
                        "source": "examples",
                        "id": m.id,
                        "name": m.name,
                        "version": m.version,
                        "type": m.type,
                        "runtime": m.runtime_name,
                        "description": m.description,
                        "path": str(manifest_path.parent),
                    })
            except Exception:
                pass

    # GitHub search hint / optional API lookup
    if args.github and query:
        try:
            import requests
            resp = requests.get(
                "https://api.github.com/search/repositories",
                params={"q": f"{query} topic:jarvis-plugin", "per_page": 10},
                headers={"Accept": "application/vnd.github+json", "User-Agent": "Jarvis-Plugin-CLI"},
                timeout=(5, 15),
            )
            if resp.ok:
                data = resp.json()
                for repo in data.get("items", []):
                    results.append({
                        "source": "github",
                        "id": repo.get("full_name"),
                        "name": repo.get("name"),
                        "version": repo.get("default_branch", ""),
                        "type": "unknown",
                        "runtime": "unknown",
                        "description": repo.get("description") or "",
                        "url": repo.get("html_url"),
                    })
        except Exception as exc:
            print(f"Предупреждение: поиск GitHub недоступен: {exc}", file=sys.stderr)

    if args.json:
        _print(results)
    else:
        if not results:
            print("Ничего не найдено.")
            return 0
        for r in results:
            src = r.get("source")
            name = r.get("name")
            rid = r.get("id")
            ver = r.get("version", "")
            desc = r.get("description", "")
            extra = r.get("url") or r.get("path") or ""
            print(f"- [{src}] {name} ({rid}) {ver} {desc} {extra}".rstrip())
    return 0


def cmd_plugin_update(args: argparse.Namespace) -> int:
    mgr = _manager()
    plugins = mgr.list_installed()
    if args.id:
        plugins = [p for p in plugins if p.get("id") == args.id]
        if not plugins:
            print(f"Плагин не найден: {args.id}", file=sys.stderr)
            return 1
    updated = 0
    for p in plugins:
        source = p.get("source")
        if not source:
            print(f"- {p['id']}: источник не сохранён, пропуск")
            continue
        try:
            mgr.install(source, grant_permissions=False)
            print(f"- {p['id']}: обновлён из {source} (существующие права сохранены)")
            updated += 1
        except Exception as exc:
            print(f"- {p['id']}: ошибка обновления: {exc}", file=sys.stderr)
    print(f"Обновлено: {updated}")
    return 0


def cmd_plugin_publish(args: argparse.Namespace) -> int:
    path = Path(args.path).expanduser().resolve()
    if path.is_dir():
        manifest = load_manifest(path / "manifest.yaml")
        pkg = build_package(path)
    else:
        manifest = validate_package(path)
        pkg = path
    # Real publish target depends on registry; we prepare package and metadata.
    meta = {
        "id": manifest.id,
        "name": manifest.name,
        "version": manifest.version,
        "package": str(pkg),
        "manifest": manifest.to_dict(),
        "instructions": [
            "Создайте GitHub release и приложите .jarvis пакет как asset.",
            "Пользователи смогут установить пакет командой: jarvis plugin install <url-на-.jarvis> или <github-repo-url>",
        ],
    }
    out = pkg.with_suffix(".publish.json")
    out.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Пакет готов к публикации: {pkg}")
    print(f"Метаданные: {out}")
    if args.github_release:
        ensure_plugin_subprocess_allowed("gh release")
        gh = find_executable("gh")
        if not gh:
            print("gh CLI не найден; пропускаю создание release", file=sys.stderr)
            return 1
        repo = args.repo
        if not repo:
            print("Для --github-release укажите --repo owner/name", file=sys.stderr)
            return 2
        tag = args.tag or f"v{manifest.version}"
        cmd = [gh, "release", "create", tag, str(pkg), "--repo", repo, "--title", f"{manifest.name} {tag}", "--notes", manifest.description or "Jarvis plugin release"]
        if args.draft:
            cmd.append("--draft")
        try:
            proc = run_plugin_command(cmd, timeout=180)
        except TimeoutExpired:
            print("Таймаут выполнения gh release create", file=sys.stderr)
            return 1
        if proc.stdout:
            print(proc.stdout.strip())
        if proc.stderr:
            print(proc.stderr.strip(), file=sys.stderr)
        return proc.returncode
    return 0


def _print_runtime_card(item: dict, *, verbose: bool = False) -> None:
    mark = "✓" if item.get("available") else "✗"
    ver = f" [{item.get('version')}]" if item.get("version") else ""
    print(f"{mark} {item.get('title')} ({item.get('name')}){ver} - {item.get('detail')}")
    if item.get("lifecycle_supported"):
        print(f"    Поддержка: полный жизненный цикл — {item.get('support_note') or ''}")
    else:
        print(f"    Поддержка: НЕ ПОЛНАЯ (только одноразовый JSON-вызов) — {item.get('support_note') or ''}")
    if not item.get("available") and item.get("install_hint"):
        print(f"    Рекомендация: {item['install_hint']}")
    versions = item.get("versions") or []
    if verbose and versions:
        print("    Найденные бинарники:")
        for v in versions:
            flags = []
            if v.get("selected"):
                flags.append("активный")
            if v.get("managed"):
                flags.append("управляемый")
            if not v.get("compatible"):
                flags.append(f"не подходит: {v.get('note')}")
            extra = f" ({', '.join(flags)})" if flags else ""
            vver = v.get("version") or "—"
            print(f"      - {vver}  {v.get('path')}{extra}")
    managed = item.get("managed_versions") or []
    if managed:
        print(f"    Управляемые версии JARVIS: {', '.join(managed)}")


def cmd_runtime_list(args: argparse.Namespace) -> int:
    reg = RuntimeRegistry()
    force = bool(getattr(args, "refresh", False))
    items = [r.__dict__ for r in reg.detect(force=force)] if force else [r.__dict__ for r in reg.list()]
    if args.json:
        _print(items)
        return 0
    for item in items:
        _print_runtime_card(item)
    return 0


def cmd_runtime_info(args: argparse.Namespace) -> int:
    reg = RuntimeRegistry()
    item = reg.info(args.name, force=bool(getattr(args, "refresh", False)))
    if item is None:
        if getattr(args, "json", False):
            _print({"ok": False, "error": f"Неизвестный runtime: {args.name}"})
        else:
            print(f"Неизвестный runtime: {args.name}", file=sys.stderr)
        return 1
    if args.json:
        _print(item.__dict__)
        return 0
    _print_runtime_card(item.__dict__, verbose=True)
    return 0


def cmd_runtime_detect(args: argparse.Namespace) -> int:
    reg = RuntimeRegistry()
    try:
        infos = reg.detect(getattr(args, "name", None), force=True)
    except KeyError as exc:
        if getattr(args, "json", False):
            _print({"ok": False, "error": str(exc).strip("'")})
        else:
            print(str(exc).strip("'"), file=sys.stderr)
        return 1
    items = [r.__dict__ for r in infos]
    if args.json:
        _print(items)
        return 0
    for item in items:
        _print_runtime_card(item, verbose=True)
    return 0


def _run_runtime_action(fn, args) -> int:
    from .runtime_manager import RuntimeManagerError
    try:
        res = fn()
    except RuntimeManagerError as exc:
        if getattr(args, "json", False):
            _print({"ok": False, "code": 2, "error": str(exc)})
        else:
            print(f"Ошибка: {exc}", file=sys.stderr)
        return 2
    if getattr(args, "json", False):
        _print({"ok": res.ok, "code": res.code, "message": res.message, **res.data})
    else:
        print(res.message)
    return int(res.code)


def cmd_runtime_install(args: argparse.Namespace) -> int:
    from .runtime_manager import RuntimeManager
    rm = RuntimeManager(RuntimeRegistry())
    return _run_runtime_action(
        lambda: rm.install(
            args.name,
            from_path=getattr(args, "from_path", "") or "",
            version=getattr(args, "version_spec", "") or "",
            system=bool(getattr(args, "system", False)),
            yes=bool(getattr(args, "yes", False)),
        ),
        args,
    )


def cmd_runtime_uninstall(args: argparse.Namespace) -> int:
    from .runtime_manager import RuntimeManager
    rm = RuntimeManager(RuntimeRegistry())
    return _run_runtime_action(
        lambda: rm.uninstall(
            args.name,
            version=getattr(args, "version_spec", "") or "",
            yes=bool(getattr(args, "yes", False)),
        ),
        args,
    )


def cmd_runtime_select(args: argparse.Namespace) -> int:
    from .runtime_manager import RuntimeManager
    rm = RuntimeManager(RuntimeRegistry())
    return _run_runtime_action(
        lambda: rm.select(
            args.name,
            version=getattr(args, "version_spec", "") or "",
            path=getattr(args, "path", "") or "",
        ),
        args,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="jarvis", description="Jarvis CLI / Plugin SDK")
    parser.add_argument("--version", action="version", version=f"JARVIS Plugin CLI {__version__}")
    sub = parser.add_subparsers(dest="command")

    plugin = sub.add_parser("plugin", help="Управление плагинами")
    psub = plugin.add_subparsers(dest="plugin_cmd")

    p = psub.add_parser("init", help="Создать новый проект плагина")
    p.add_argument("path", help="Путь к новой директории проекта")
    p.add_argument("--name", default="")
    p.add_argument("--id", default="")
    p.add_argument("--type", choices=["voice", "custom", "command"], default="custom")
    p.add_argument("--runtime", choices=["lua", "python", "node", "ruby", "wasm"], default="lua")
    p.add_argument("--author", default="")
    p.add_argument("--description", default="")
    p.set_defaults(func=cmd_plugin_init)

    p = psub.add_parser("build", help="Собрать .jarvis пакет")
    p.add_argument("path", help="Директория проекта")
    p.add_argument("--output", default="")
    p.set_defaults(func=cmd_plugin_build)

    p = psub.add_parser("validate", help="Проверить manifest или .jarvis пакет")
    p.add_argument("path", help="Директория проекта или .jarvis файл")
    p.set_defaults(func=cmd_plugin_validate)

    p = psub.add_parser("run", help="Запустить плагин в безопасной среде")
    p.add_argument("path", help="Директория проекта, .jarvis файл или id установленного плагина")
    p.add_argument("--event", default="load")
    p.add_argument("--input", default="")
    p.add_argument("--timeout", type=float, default=30.0)
    p.add_argument("--keep-installed", action="store_true")
    p.add_argument("--grant-permissions", action="store_true",
                   help="Явно выдать плагину все права из его manifest.yaml")
    p.set_defaults(func=cmd_plugin_run)

    p = psub.add_parser("install", help="Установить плагин")
    p.add_argument("source", help="Путь к .jarvis/директории или GitHub URL")
    p.add_argument("--grant-permissions", action="store_true",
                   help="Явно выдать все права, запрошенные плагином")
    p.add_argument("--no-permissions", action="store_true",
                   help="Не выдавать права (режим по умолчанию)")
    p.add_argument("--yes-deps", action="store_true", help="Подтвердить установку зависимостей")
    p.add_argument("--no-deps", action="store_true", help="Запретить установку зависимостей")
    p.set_defaults(func=cmd_plugin_install)

    p = psub.add_parser("permissions", help="Показать запрошенные и выданные права")
    p.add_argument("id")
    p.set_defaults(func=cmd_plugin_permissions)

    p = psub.add_parser("grant", help="Выдать плагину выбранные запрошенные права")
    p.add_argument("id")
    p.add_argument("permissions", nargs="+")
    p.set_defaults(func=cmd_plugin_grant)

    p = psub.add_parser("uninstall", help="Удалить плагин")
    p.add_argument("id")
    p.set_defaults(func=cmd_plugin_uninstall)

    p = psub.add_parser("list", help="Показать установленные плагины")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_plugin_list)

    p = psub.add_parser("info", help="Показать детали плагина")
    p.add_argument("id", help="ID плагина или путь")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_plugin_info)

    p = psub.add_parser("enable", help="Включить плагин")
    p.add_argument("id")
    p.set_defaults(func=cmd_plugin_enable)

    p = psub.add_parser("disable", help="Выключить плагин")
    p.add_argument("id")
    p.set_defaults(func=cmd_plugin_disable)

    p = psub.add_parser("start", help="Запустить плагин (постоянный процесс живёт, пока запущен хост JARVIS)")
    p.add_argument("id")
    p.set_defaults(func=cmd_plugin_start)

    p = psub.add_parser("stop", help="Остановить плагин")
    p.add_argument("id")
    p.set_defaults(func=cmd_plugin_stop)

    p = psub.add_parser("restart", help="Перезапустить плагин (новый процесс и чистое состояние Lua)")
    p.add_argument("id")
    p.set_defaults(func=cmd_plugin_restart)

    p = psub.add_parser("logs", help="Показать логи плагина")
    p.add_argument("id")
    p.add_argument("--limit", type=int, default=100)
    p.set_defaults(func=cmd_plugin_logs)

    p = psub.add_parser("search", help="Найти плагины")
    p.add_argument("query", nargs="?", default="")
    p.add_argument("--github", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_plugin_search)

    p = psub.add_parser("update", help="Обновить установленные плагины")
    p.add_argument("id", nargs="?", default="")
    p.set_defaults(func=cmd_plugin_update)

    p = psub.add_parser("publish", help="Подготовить/опубликовать пакет")
    p.add_argument("path", help="Директория проекта или .jarvis")
    p.add_argument("--github-release", action="store_true")
    p.add_argument("--repo", default="")
    p.add_argument("--tag", default="")
    p.add_argument("--draft", action="store_true")
    p.set_defaults(func=cmd_plugin_publish)

    runtime = sub.add_parser("runtime", help="Управление runtime")
    rsub = runtime.add_subparsers(dest="runtime_cmd")

    p = rsub.add_parser("list", help="Список интерпретаторов и версий")
    p.add_argument("--json", action="store_true")
    p.add_argument("--refresh", action="store_true", help="Сбросить кэш определения версий")
    p.set_defaults(func=cmd_runtime_list)

    p = rsub.add_parser("info", help="Подробная информация об интерпретаторе")
    p.add_argument("name")
    p.add_argument("--json", action="store_true")
    p.add_argument("--refresh", action="store_true")
    p.set_defaults(func=cmd_runtime_info)

    p = rsub.add_parser("detect", help="Повторное обнаружение интерпретаторов")
    p.add_argument("name", nargs="?", default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_runtime_detect)

    p = rsub.add_parser("install", help="Установить управляемую копию Lua (--from) или системный пакет (--system)")
    p.add_argument("name")
    p.add_argument("--version", dest="version_spec", default="", help="Ожидаемая версия бинарника")
    p.add_argument("--from", dest="from_path", default="", help="Путь к проверенному локальному бинарнику Lua 5.4+")
    p.add_argument("--system", action="store_true", help="Использовать системный пакетный менеджер (только с --yes и правами root)")
    p.add_argument("--yes", action="store_true", help="Явное согласие на установку")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_runtime_install)

    p = rsub.add_parser("uninstall", help="Удалить управляемую копию Lua из каталога JARVIS")
    p.add_argument("name")
    p.add_argument("--version", dest="version_spec", default="", help="Версия управляемой копии")
    p.add_argument("--yes", action="store_true", help="Явное согласие на удаление")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_runtime_uninstall)

    p = rsub.add_parser("select", help="Выбрать активную версию Lua")
    p.add_argument("name")
    p.add_argument("--version", dest="version_spec", default="", help="Управляемая версия")
    p.add_argument("--path", default="", help="Путь к бинарнику Lua 5.4+")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_runtime_select)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 0
    if args.command == "plugin" and not getattr(args, "plugin_cmd", None):
        parser.parse_args(["plugin", "--help"])
        return 0
    if args.command == "runtime" and not getattr(args, "runtime_cmd", None):
        parser.parse_args(["runtime", "--help"])
        return 0
    global _MAIN_MANAGERS
    prev_managers = _MAIN_MANAGERS
    _MAIN_MANAGERS = []
    try:
        return int(args.func(args))
    except (ManifestError, UnsupportedPlatformError) as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Прервано", file=sys.stderr)
        return 130
    finally:
        managers, _MAIN_MANAGERS = _MAIN_MANAGERS, prev_managers
        for mgr in (managers or [])[::-1]:
            try:
                mgr.close()
            except Exception:
                pass


if __name__ == "__main__":
    raise SystemExit(main())
