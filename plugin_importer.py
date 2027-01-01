"""Safe installer and registry for user-imported .jarvis plugin packages."""
from pathlib import Path, PurePosixPath
import os
import re
import shutil
import stat
import tempfile
import zipfile

import yaml
from PySide6.QtCore import QObject, Property, Signal, Slot, QStandardPaths, QUrl
from PySide6.QtWidgets import QFileDialog


MAX_ARCHIVE_BYTES = 100 * 1024 * 1024
MAX_UNPACKED_BYTES = 100 * 1024 * 1024
MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_FILES = 256


class PluginImportManager(QObject):
    installedPluginsChanged = Signal()
    settingsMessageChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        app_data = QStandardPaths.writableLocation(QStandardPaths.AppDataLocation)
        self._plugin_root = Path(app_data) / "plugins"
        self._plugin_root.mkdir(parents=True, exist_ok=True)
        self._installed_plugins = []
        self._settings_message = "Перетащи файл .jarvis в область импорта."
        self.refreshPlugins()

    @Property("QVariantList", notify=installedPluginsChanged)
    def installedPlugins(self):
        return self._installed_plugins

    @Property(str, notify=settingsMessageChanged)
    def settingsMessage(self):
        return self._settings_message

    def _set_message(self, message):
        message = str(message)
        if message != self._settings_message:
            self._settings_message = message
            self.settingsMessageChanged.emit()

    @Slot()
    def refreshPlugins(self):
        plugins = []
        self._plugin_root.mkdir(parents=True, exist_ok=True)
        for folder in sorted(self._plugin_root.iterdir()):
            manifest_path = folder / "manifest.yaml"
            if not folder.is_dir() or folder.is_symlink() or not manifest_path.is_file():
                continue
            try:
                manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {}
                if isinstance(manifest, dict):
                    plugins.append({
                        "id": str(manifest.get("id", folder.name)),
                        "name": str(manifest.get("name", folder.name)),
                        "version": str(manifest.get("version", "")),
                    })
            except (OSError, yaml.YAMLError):
                continue
        self._installed_plugins = plugins
        self.installedPluginsChanged.emit()

    @Slot(result=str)
    def choosePluginFile(self):
        selected, _ = QFileDialog.getOpenFileName(
            None, "Импортировать модуль Jarvis", str(Path.home()),
            "Пакеты Jarvis (*.jarvis);;Все файлы (*)",
        )
        return selected

    @Slot(str, result=bool)
    def importPluginFile(self, source_path):
        try:
            raw = str(source_path).strip()
            if raw.startswith("file:"):
                raw = QUrl(raw).toLocalFile()
            archive = Path(raw).expanduser()
            if not archive.is_file() or archive.suffix.lower() != ".jarvis":
                raise ValueError("Выбери существующий файл с расширением .jarvis.")
            if archive.stat().st_size > MAX_ARCHIVE_BYTES:
                raise ValueError("Размер пакета превышает лимит 100 МБ.")

            with zipfile.ZipFile(archive, "r") as package:
                entries = package.infolist()
                if not entries or len(entries) > MAX_FILES:
                    raise ValueError("В пакете недопустимое количество файлов.")
                names = set()
                total_size = 0
                for item in entries:
                    name = item.filename
                    posix = PurePosixPath(name)
                    mode = item.external_attr >> 16
                    raw_parts = name.split("/")
                    if item.is_dir() and raw_parts[-1] == "":
                        raw_parts = raw_parts[:-1]
                    if (not name or posix.is_absolute() or "\\" in name
                            or any(part in ("", ".", "..") for part in raw_parts)
                            or (raw_parts and ":" in raw_parts[0])):
                        raise ValueError(f"Небезопасный путь в архиве: {name}")
                    if name in names:
                        raise ValueError(f"Повторяющийся путь в архиве: {name}")
                    names.add(name)
                    file_type = stat.S_IFMT(mode)
                    if stat.S_ISLNK(mode):
                        raise ValueError(f"Символические ссылки запрещены: {name}")
                    if file_type not in (0, stat.S_IFREG, stat.S_IFDIR):
                        raise ValueError(f"Специальные файлы запрещены: {name}")
                    if item.flag_bits & 0x1:
                        raise ValueError("Зашифрованные ZIP-пакеты не поддерживаются.")
                    if item.file_size > MAX_FILE_BYTES:
                        raise ValueError(f"Файл слишком большой: {name}")
                    total_size += item.file_size
                    if total_size > MAX_UNPACKED_BYTES:
                        raise ValueError("Распакованный пакет превышает лимит 100 МБ.")
                    if item.compress_size and item.file_size > item.compress_size * 250:
                        raise ValueError(f"Подозрительная степень сжатия: {name}")

                if "manifest.yaml" not in names:
                    raise ValueError("В пакете отсутствует manifest.yaml.")
                manifest_info = package.getinfo("manifest.yaml")
                if manifest_info.is_dir():
                    raise ValueError("manifest.yaml должен быть обычным файлом.")
                if manifest_info.file_size > 64 * 1024:
                    raise ValueError("manifest.yaml слишком большой.")
                manifest = yaml.safe_load(package.read(manifest_info)) or {}
                if not isinstance(manifest, dict):
                    raise ValueError("manifest.yaml должен содержать YAML-объект.")

                plugin_id = str(manifest.get("id", "")).strip()
                name = str(manifest.get("name", "")).strip()
                version = str(manifest.get("version", "")).strip()
                api_version = str(manifest.get("api_version", ""))
                entry = str(manifest.get("entry", "")).strip()
                if not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", plugin_id):
                    raise ValueError("Некорректный id модуля в manifest.yaml.")
                if not name or len(name) > 120:
                    raise ValueError("В manifest.yaml указано некорректное имя модуля.")
                if not re.fullmatch(r"\d+\.\d+\.\d+", version):
                    raise ValueError("Версия модуля должна иметь формат X.Y.Z.")
                if api_version != "1":
                    raise ValueError("Поддерживается только api_version: \"1\".")
                entry_path = PurePosixPath(entry)
                if (not entry or entry_path.is_absolute() or "\\" in entry
                        or any(part in ("", ".", "..") for part in entry.split("/"))
                        or entry not in names):
                    raise ValueError("Точка входа модуля отсутствует или содержит небезопасный путь.")
                if entry.endswith("/") or package.getinfo(entry).is_dir():
                    raise ValueError("Точка входа должна указывать на файл.")

                destination = self._plugin_root / plugin_id
                if destination.exists() or destination.is_symlink():
                    raise ValueError("Модуль с таким ID уже установлен. Удаление и обновление пока не поддерживаются.")

                temp_dir = Path(tempfile.mkdtemp(prefix=".import-", dir=self._plugin_root))
                try:
                    for item in entries:
                        target = temp_dir.joinpath(*PurePosixPath(item.filename).parts)
                        resolved = target.resolve()
                        if temp_dir.resolve() not in resolved.parents and resolved != temp_dir.resolve():
                            raise ValueError("Путь файла выходит за пределы пакета.")
                        if item.is_dir():
                            target.mkdir(parents=True, exist_ok=True)
                            continue
                        target.parent.mkdir(parents=True, exist_ok=True)
                        with package.open(item, "r") as src, target.open("xb") as dst:
                            shutil.copyfileobj(src, dst, length=1024 * 1024)
                    os.replace(temp_dir, destination)
                except Exception:
                    shutil.rmtree(temp_dir, ignore_errors=True)
                    raise

            self.refreshPlugins()
            self._set_message(f"Модуль «{name}» импортирован. Он будет загружен при следующей голосовой команде.")
            return True
        except Exception as exc:
            self._set_message(f"Не удалось импортировать модуль: {exc}")
            return False
