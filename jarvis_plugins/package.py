from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import zipfile
from pathlib import Path
from typing import Any

from .manifest import ManifestError, PluginManifest, dump_manifest, load_manifest, parse_manifest

MAX_PACKAGE_BYTES = 50 * 1024 * 1024
MAX_FILES = 400
MAX_SINGLE_FILE_BYTES = 10 * 1024 * 1024
MANIFEST_NAME = "manifest.yaml"
ALLOWED_ROOT_FILES = {MANIFEST_NAME, "README.md", "LICENSE", "LICENSE.txt", "CHANGELOG.md"}
ALLOWED_ROOT_DIRS = {"assets", "scripts", "lib", "ui", "data"}
TEXT_EXTS = {".lua", ".py", ".js", ".rb", ".wasm", ".json", ".yaml", ".yml", ".md", ".txt", ".qml", ".svg"}


def _safe_rel_path(name: str) -> Path:
    # zipfile names can contain backslashes on Windows-created archives.
    normalized = name.replace("\\", "/")
    if not normalized or normalized.endswith("/"):
        return Path(normalized)
    path = Path(normalized)
    if path.is_absolute():
        raise ManifestError(f"Недопустимый абсолютный путь в архиве: {name}")
    if any(part in {"", ".", ".."} for part in path.parts):
        # allow trailing slash handled earlier; empty part means // or leading /
        raise ManifestError(f"Недопустимый путь в архиве: {name}")
    # Reject drive letters / hidden traversal tricks.
    if ":" in name:
        raise ManifestError(f"Недопустимый путь в архиве: {name}")
    return path


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def validate_lua_entry_source(source: str, *, entry_name: str = "entry.lua") -> None:
    """Validate lifecycle declarations without executing untrusted plugin code.

    New SDK projects must declare both preload() and onLoad(). The legacy
    on_load() hook remains accepted so existing plugin projects can be rebuilt.
    """
    def declared(name: str) -> bool:
        patterns = (
            rf"(?m)^\s*function\s+{re.escape(name)}\s*\(",
            rf"(?m)^\s*{re.escape(name)}\s*=\s*function\s*\(",
        )
        return any(re.search(pattern, source) for pattern in patterns)

    has_preload = declared("preload")
    has_onload = declared("onLoad")
    has_legacy = declared("on_load")
    if has_preload != has_onload:
        missing = "onLoad()" if has_preload else "preload()"
        raise ManifestError(f"{entry_name}: обязательная функция {missing} отсутствует")
    if not has_preload and not has_legacy:
        raise ManifestError(
            f"{entry_name}: добавьте обязательные функции preload() и onLoad() "
            "(для совместимости допускается старый on_load())"
        )



def compute_package_hash(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def validate_package(path: Path) -> PluginManifest:
    path = Path(path)
    if not path.is_file():
        raise ManifestError(f"Пакет не найден: {path}")
    size = path.stat().st_size
    if size > MAX_PACKAGE_BYTES:
        raise ManifestError(f"Пакет слишком большой ({size} байт), лимит {MAX_PACKAGE_BYTES} байт")
    if path.suffix.lower() != ".jarvis":
        raise ManifestError("Пакет должен иметь расширение .jarvis")

    with zipfile.ZipFile(path) as zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        if not infos:
            raise ManifestError("Архив пуст")
        if len(infos) > MAX_FILES:
            raise ManifestError(f"Слишком много файлов в пакете ({len(infos)} > {MAX_FILES})")

        names_seen: set[str] = set()
        manifest_info = None
        total_uncompressed = 0
        for info in infos:
            rel = _safe_rel_path(info.filename)
            rel_str = rel.as_posix()
            lower = rel_str.lower()
            if lower in names_seen:
                raise ManifestError(f"Дублирующийся файл в архиве: {rel_str}")
            names_seen.add(lower)

            # Only allow known root entries / dirs.
            root = rel.parts[0]
            if len(rel.parts) == 1:
                if root not in ALLOWED_ROOT_FILES and root != MANIFEST_NAME:
                    # allow entry file or other small text file declared later; be lenient but safe
                    pass
            else:
                if root not in ALLOWED_ROOT_DIRS:
                    # allow runtime-specific source dirs like src/ but keep constrained
                    if root not in {"src", "bin"}:
                        raise ManifestError(f"Недопустимая директория в пакете: {root}")

            # Zip Slip / traversal guard for extraction target.
            if info.flag_bits & 0x1:
                # encrypted entries are not supported
                raise ManifestError(f"Зашифрованные записи не поддерживаются: {rel_str}")
            if info.file_size > MAX_SINGLE_FILE_BYTES:
                raise ManifestError(f"Файл слишком большой: {rel_str}")
            total_uncompressed += info.file_size
            if total_uncompressed > MAX_PACKAGE_BYTES * 5:
                raise ManifestError("Подозрительно большой распакованный размер архива")
            if info.compress_size > 0 and info.file_size / max(info.compress_size, 1) > 200:
                raise ManifestError(f"Подозрительное сжатие (zip bomb?): {rel_str}")

            # Disallow symlinks.
            mode = (info.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                raise ManifestError(f"Символические ссылки в пакете запрещены: {rel_str}")

            if rel_str == MANIFEST_NAME:
                manifest_info = info

        if manifest_info is None:
            raise ManifestError("В пакете отсутствует manifest.yaml")

        with zf.open(manifest_info) as mf:
            raw = mf.read(MAX_SINGLE_FILE_BYTES + 1)
            if len(raw) > MAX_SINGLE_FILE_BYTES:
                raise ManifestError("manifest.yaml слишком большой")
        try:
            import yaml
            data = yaml.safe_load(raw.decode("utf-8")) or {}
        except Exception as exc:
            raise ManifestError(f"manifest.yaml повреждён: {exc}") from exc
        manifest = parse_manifest(data, source=MANIFEST_NAME)

        # Entry must exist.
        entry_rel = _safe_rel_path(manifest.entry)
        entry_str = entry_rel.as_posix().lower()
        if entry_str not in names_seen:
            raise ManifestError(f"Файл entry не найден в пакете: {manifest.entry}")

        # Validate Lua lifecycle declarations statically; never execute package code.
        if manifest.runtime_name == "lua":
            entry_info = next(
                info for info in infos
                if _safe_rel_path(info.filename).as_posix().lower() == entry_str
            )
            with zf.open(entry_info) as ef:
                entry_bytes = ef.read(MAX_SINGLE_FILE_BYTES + 1)
            if len(entry_bytes) > MAX_SINGLE_FILE_BYTES:
                raise ManifestError(f"Lua entry слишком большой: {manifest.entry}")
            try:
                entry_source = entry_bytes.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ManifestError(f"Lua entry должен быть UTF-8: {manifest.entry}") from exc
            validate_lua_entry_source(entry_source, entry_name=manifest.entry)

        # Basic type/runtime sanity.
        if manifest.runtime_name == "lua" and not manifest.entry.endswith(".lua"):
            raise ManifestError("Для Lua runtime entry должен быть .lua файлом")
        if manifest.runtime_name == "python" and not manifest.entry.endswith(".py"):
            raise ManifestError("Для Python runtime entry должен быть .py файлом")
        if manifest.runtime_name == "node" and not manifest.entry.endswith((".js", ".mjs", ".cjs")):
            raise ManifestError("Для Node runtime entry должен быть JS файлом")
        if manifest.runtime_name == "ruby" and not manifest.entry.endswith(".rb"):
            raise ManifestError("Для Ruby runtime entry должен быть .rb файлом")
        if manifest.runtime_name == "wasm" and not manifest.entry.endswith(".wasm"):
            raise ManifestError("Для WASM runtime entry должен быть .wasm файлом")

        return manifest


def safe_extract(package_path: Path, dest_dir: Path) -> PluginManifest:
    manifest = validate_package(package_path)
    dest_dir = Path(dest_dir)
    if dest_dir.exists():
        shutil.rmtree(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_resolved = dest_dir.resolve()

    with zipfile.ZipFile(package_path) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            rel = _safe_rel_path(info.filename)
            target = (dest_dir / rel).resolve()
            if not (target == dest_resolved or dest_resolved in target.parents):
                raise ManifestError(f"Zip Slip обнаружен: {info.filename}")
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, target.open("wb") as out:
                shutil.copyfileobj(src, out, length=1024 * 64)

    # Ensure manifest is present after extraction (defensive).
    manifest_path = dest_dir / MANIFEST_NAME
    if not manifest_path.is_file():
        raise ManifestError("manifest.yaml отсутствует после распаковки")
    return load_manifest(manifest_path)


def build_package(project_dir: Path, output: Path | None = None) -> Path:
    project_dir = Path(project_dir).resolve()
    manifest = load_manifest(project_dir / MANIFEST_NAME)
    output = Path(output) if output else project_dir / "dist" / f"{manifest.id}-{manifest.version}.jarvis"
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        output.unlink()

    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        # Manifest first.
        zf.write(project_dir / MANIFEST_NAME, MANIFEST_NAME)

        for path in sorted(project_dir.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(project_dir)
            if rel.parts[0] in {".git", "dist", "__pycache__", ".venv", "build"}:
                continue
            if rel.as_posix() == MANIFEST_NAME:
                continue
            # Skip hidden junk.
            if any(part.startswith(".") and part not in {".gitignore"} for part in rel.parts):
                # allow .gitignore? no
                continue
            # Safety checks mirror validator.
            if path.stat().st_size > MAX_SINGLE_FILE_BYTES:
                raise ManifestError(f"Файл слишком большой для пакета: {rel}")
            _safe_rel_path(rel.as_posix())
            zf.write(path, rel.as_posix())

    # Final validation.
    validate_package(output)
    return output


def init_plugin_project(target_dir: Path, *, name: str, plugin_id: str, plugin_type: str = "custom",
                        runtime: str = "lua", author: str = "", description: str = "") -> Path:
    target_dir = Path(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = target_dir / MANIFEST_NAME
    if manifest_path.exists():
        raise ManifestError(f"manifest.yaml уже существует: {manifest_path}")

    runtime = runtime.lower().strip() or "lua"
    if runtime not in {"lua", "python", "node", "ruby", "wasm"}:
        raise ManifestError(f"Неподдерживаемый runtime: {runtime}")
    entry_by_runtime = {
        "lua": "entry.lua",
        "python": "entry.py",
        "node": "entry.js",
        "ruby": "entry.rb",
        "wasm": "entry.wasm",
    }
    entry = entry_by_runtime[runtime]
    manifest = {
        "name": name,
        "id": plugin_id,
        "version": "0.1.0",
        "description": description or f"{name} plugin for Jarvis",
        "author": author or os.environ.get("USER") or os.environ.get("USERNAME") or "",
        "type": plugin_type,
        "runtime": {"name": runtime, "version": "5.4" if runtime == "lua" else ""},
        "entry": entry,
        "permissions": ["ui.show", "voice.speak", "storage.read", "storage.write"],
        "dependencies": [],
    }
    parsed = parse_manifest(manifest)
    manifest_path.write_text(dump_manifest(parsed), encoding="utf-8")

    readme = target_dir / "README.md"
    readme.write_text(
        f"# {name}\n\n{manifest['description']}\n\n## Разработка\n\n```bash\njarvis plugin validate .\njarvis plugin build .\njarvis plugin run .\n```\n",
        encoding="utf-8",
    )
    (target_dir / "assets").mkdir(exist_ok=True)
    (target_dir / "scripts").mkdir(exist_ok=True)

    templates = {
        "lua": """-- JARVIS Lua SDK entry point
-- The entry chunk is evaluated first; then preload() and onLoad() run in order.
-- Short SDK facade: j:voice(), j:show(), j:log(), j:command(), j:storage_get()...

local greeting = "Привет от JARVIS!"

function preload()
  -- Подготовка перед загрузкой: чтение настроек, проверка данных и т.п.
  j:log("info", "preload: подготовка плагина")
end

function onLoad()
  -- Основная инициализация плагина.
  j:voice(greeting)
  j:log("info", "Плагин загружен")
end

function onCommand(input)
  local text = type(input) == "table" and (input.input or input.text or "") or tostring(input or "")
  j:show("Команда от плагина: " .. tostring(text))
  return text
end

function onUnload()
  j:log("info", "Плагин выгружен")
end
""",
        "python": """# Jarvis Python plugin entry point
# This template is for the process runtime adapter.

import json
import sys

def main():
    request = json.loads(sys.stdin.read() or '{}')
    event = request.get('event')
    if event == 'load':
        print(json.dumps({"ok": True, "message": "Python plugin loaded"}))
    elif event == 'command':
        print(json.dumps({"ok": True, "message": f"Command: {request.get('input','') }"}))
    else:
        print(json.dumps({"ok": True}))

if __name__ == '__main__':
    main()
""",
        "node": """// Jarvis Node.js plugin entry point
const fs = require('fs');
const input = fs.readFileSync(0, 'utf8') || '{}';
const req = JSON.parse(input);
if (req.event === 'load') {
  console.log(JSON.stringify({ok: true, message: 'Node plugin loaded'}));
} else if (req.event === 'command') {
  console.log(JSON.stringify({ok: true, message: `Command: ${req.input || ''}`}));
} else {
  console.log(JSON.stringify({ok: true}));
}
""",
        "ruby": """# Jarvis Ruby plugin entry point
require 'json'
req = JSON.parse(STDIN.read.presence || '{}') rescue {}
case req['event']
when 'load'
  puts({ok: true, message: 'Ruby plugin loaded'}.to_json)
when 'command'
  puts({ok: true, message: "Command: #{req['input']}"}.to_json)
else
  puts({ok: true}.to_json)
end
""",
    }
    if runtime == "wasm":
        # Can't generate a real wasm binary without toolchain; create a placeholder note.
        (target_dir / "entry.wasm.txt").write_text(
            "Помести сюда скомпилированный WASM модуль и переименуй в entry.wasm.\n",
            encoding="utf-8",
        )
    else:
        (target_dir / entry).write_text(templates[runtime], encoding="utf-8")
    return target_dir
