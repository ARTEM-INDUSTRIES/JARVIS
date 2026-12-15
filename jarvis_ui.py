"""QML-based Jarvis desktop UI, keeping the existing local Python Brain."""
from pathlib import Path
import hashlib
import json
import logging
import re
import shutil
import subprocess

import requests
import yaml
from PySide6.QtCore import QObject, Property, Signal, Slot, QSignalBlocker, QUrl, QThread, QSize
from PySide6.QtGui import QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtWidgets import (QMenu, QStyle, QSystemTrayIcon, QFileDialog, QDialog,
                               QLineEdit, QLabel, QPushButton, QVBoxLayout, QHBoxLayout, QMessageBox, QInputDialog)

from brain import Brain
from weather import load_api_key, save_api_key
from todo_manager import TodoManager
from security_core import encrypt_path, decrypt_vault

log = logging.getLogger("buddy.ui")
HERE = Path(__file__).resolve().parent
QML_DIR = HERE / "ui" / "qml"
QML_FILES = {"desktop": QML_DIR / "Desktop.qml", "mobile": QML_DIR / "Mobile.qml"}


class Bridge(QObject):
    """Thread-safe signals consumed by Brain and forwarded to QML."""
    mood = Signal(str)
    caption = Signal(str, float)
    speaking = Signal(bool)
    amplitude = Signal(float)
    shutdown = Signal()
    todoOpenRequested = Signal()
    todoChanged = Signal()
    securityEncryptRequested = Signal(str, str)
    securityDecryptRequested = Signal()
    securityResult = Signal(bool, str)



class VaultPasswordDialog(QDialog):
    """Dedicated masked password prompt; credentials never pass through speech/LLM."""
    def __init__(self, object_name, kind, confirm_password=True, parent=None):
        super().__init__(parent)
        self.setWindowTitle("JARVIS SECURITY")
        self.setMinimumWidth(390)
        self.setModal(True)
        layout = QVBoxLayout(self)
        if confirm_password:
            title_text = "Шифрование " + ("папки" if kind == "folder" else "файла")
        else:
            title_text = "Разблокировка хранилища"
        title = QLabel(title_text)
        title.setStyleSheet("font-size: 18px; font-weight: 600;")
        layout.addWidget(title)
        layout.addWidget(QLabel(f"Объект: {object_name}"))
        layout.addWidget(QLabel("Пароль"))
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.Password)
        self.password.setInputMethodHints(self.password.inputMethodHints())
        self.password.setPlaceholderText("Введите пароль")
        layout.addWidget(self.password)
        self.confirm = None
        if confirm_password:
            layout.addWidget(QLabel("Повторите пароль"))
            self.confirm = QLineEdit()
            self.confirm.setEchoMode(QLineEdit.Password)
            self.confirm.setPlaceholderText("Повторите пароль")
            layout.addWidget(self.confirm)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton("Отмена")
        apply = QPushButton("Продолжить" if not confirm_password else "Зашифровать")
        apply.setDefault(True)
        cancel.clicked.connect(self.reject)
        apply.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(apply)
        layout.addLayout(buttons)
        self.password.returnPressed.connect(apply.click)
        self.password.setFocus()

    def get_password(self):
        return self.password.text(), self.confirm.text() if self.confirm is not None else ""

    def clear_fields(self):
        self.password.clear()
        if self.confirm is not None:
            self.confirm.clear()

    def reject(self):
        self.clear_fields()
        super().reject()

    def closeEvent(self, event):
        self.clear_fields()
        super().closeEvent(event)


class GGUFImportWorker(QThread):
    completed = Signal(bool, str, str)

    def __init__(self, source_path: Path, model_tag: str, parent=None):
        super().__init__(parent)
        self.source_path = source_path
        self.model_tag = model_tag

    def run(self):
        try:
            if not self.source_path.is_file():
                raise FileNotFoundError(f"Файл модели не найден: {self.source_path}")
            if self.source_path.suffix.lower() != ".gguf":
                raise ValueError("Пока поддерживаются локальные модели в формате GGUF.")
            ollama = shutil.which("ollama")
            if not ollama:
                raise RuntimeError("Не найден исполняемый файл ollama.")

            import_dir = Path.home() / ".cache" / "jarvis" / "ollama-import"
            import_dir.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256(str(self.source_path.resolve()).encode()).hexdigest()[:12]
            source_link = import_dir / f"source-{digest}.gguf"
            if source_link.exists() or source_link.is_symlink():
                source_link.unlink()
            source_link.symlink_to(self.source_path.resolve())

            safe_tag = re.sub(r"[^A-Za-z0-9._:-]+", "-", self.model_tag).strip("-.:_")
            if not safe_tag:
                raise ValueError("Укажи название модели Ollama.")
            modelfile = import_dir / f"Modelfile-{digest}"
            # The symlink path is intentionally free of spaces for Modelfile parsing.
            modelfile.write_text(f"FROM {source_link}\n", encoding="utf-8")

            result = subprocess.run(
                [ollama, "create", safe_tag, "-f", str(modelfile)],
                capture_output=True, text=True, timeout=3600, check=False,
            )
            output = (result.stdout + "\n" + result.stderr).strip()
            if result.returncode != 0:
                raise RuntimeError(output[-5000:] or f"ollama create завершился с кодом {result.returncode}")
            self.completed.emit(True, safe_tag, output[-3000:] or "Модель импортирована.")
        except Exception as exc:
            log.exception("GGUF import failed")
            self.completed.emit(False, "", str(exc))


class JarvisBackend(QObject):
    moodChanged = Signal()
    captionChanged = Signal()
    speakingChanged = Signal()
    amplitudeChanged = Signal()
    mutedChanged = Signal()
    modelChanged = Signal()
    inputDevicesChanged = Signal()
    inputDeviceChanged = Signal()
    availableModelsChanged = Signal()
    settingsMessageChanged = Signal()
    importRunningChanged = Signal()
    weatherSettingsChanged = Signal()
    talkRequested = Signal()
    muteRequested = Signal(bool)
    todoChanged = Signal()
    todoOpenRequested = Signal()

    def __init__(self, bridge, cfg, config_path, todo_manager):
        super().__init__()
        self._cfg = cfg
        self._bridge = bridge
        self._todo_manager = todo_manager
        self._config_path = Path(config_path).expanduser().resolve()
        self._mood = "sleepy"
        self._caption = "Запускаю локальный интеллект…"
        self._speaking = False
        self._amplitude = 0.0
        self._muted = False
        self._model = str(cfg.get("llm", {}).get("model", "qwen3:8b"))
        self._stt = str(cfg.get("stt", {}).get("model", "small"))
        self._wake = str((cfg.get("wake", {}).get("words") or ["hey_jarvis"])[0])
        self._wake = Path(self._wake).stem.replace("_", " ").upper()
        self._ollama_url = str(cfg.get("llm", {}).get("url", "http://localhost:11434")).rstrip("/")
        self._input_devices = []
        self._input_device = "default" if cfg.get("audio", {}).get("input_device") is None else str(cfg["audio"]["input_device"])
        self._available_models = []
        self._settings_message = "Изменения применяются после перезапуска Jarvis."
        self._import_running = False
        self._import_worker = None
        weather_cfg = cfg.get("weather", {})
        self._weather_city = str(weather_cfg.get("city", ""))
        self._weather_units = str(weather_cfg.get("units", "imperial"))
        self._weather_key_configured = bool(load_api_key())

        bridge.mood.connect(self.setMood)
        bridge.caption.connect(self.setCaption)
        bridge.speaking.connect(self.setSpeaking)
        bridge.amplitude.connect(self.setAmplitude)
        bridge.todoChanged.connect(self.refreshTodoTasks)
        bridge.todoOpenRequested.connect(self.requestTodoOpen)
        self.refreshInputDevices()
        self.refreshModels()

    @Property("QVariantList", notify=todoChanged)
    def todoTasks(self):
        return self._todo_manager.list_tasks()

    @Slot()
    def refreshTodoTasks(self):
        self.todoChanged.emit()

    @Slot()
    def requestTodoOpen(self):
        self.todoOpenRequested.emit()

    @Slot(str)
    def addTodoTask(self, title):
        try:
            self._todo_manager.add_task(title)
            self.refreshTodoTasks()
        except ValueError as exc:
            self._set_message(str(exc))

    @Slot(str, bool)
    def setTodoTaskCompleted(self, task_id, completed):
        if self._todo_manager.set_completed_by_id(task_id, completed):
            self.refreshTodoTasks()

    @Slot(str)
    def removeTodoTask(self, task_id):
        if self._todo_manager.remove_by_id(task_id):
            self.refreshTodoTasks()

    @Property(str, notify=moodChanged)
    def mood(self):
        return self._mood

    @Property(str, notify=captionChanged)
    def caption(self):
        return self._caption

    @Property(bool, notify=speakingChanged)
    def speaking(self):
        return self._speaking

    @Property(float, notify=amplitudeChanged)
    def amplitude(self):
        return self._amplitude

    @Property(bool, notify=mutedChanged)
    def muted(self):
        return self._muted

    @Property(str, notify=modelChanged)
    def modelName(self):
        return self._model

    @Property(str, constant=True)
    def sttModel(self):
        return self._stt

    @Property(str, constant=True)
    def wakeName(self):
        return self._wake

    @Property("QVariantList", notify=inputDevicesChanged)
    def inputDevices(self):
        return self._input_devices

    @Property(str, notify=inputDeviceChanged)
    def inputDevice(self):
        return self._input_device

    @Property("QVariantList", notify=availableModelsChanged)
    def availableModels(self):
        return self._available_models

    @Property(str, notify=settingsMessageChanged)
    def settingsMessage(self):
        return self._settings_message

    @Property(bool, notify=importRunningChanged)
    def importRunning(self):
        return self._import_running

    @Property(str, notify=weatherSettingsChanged)
    def weatherCity(self):
        return self._weather_city

    @Property(str, notify=weatherSettingsChanged)
    def weatherUnits(self):
        return self._weather_units

    @Property(bool, notify=weatherSettingsChanged)
    def weatherKeyConfigured(self):
        return self._weather_key_configured

    def _set_message(self, message):
        if message != self._settings_message:
            self._settings_message = str(message)
            self.settingsMessageChanged.emit()


    @Slot(str, str)
    def startVaultEncryption(self, kind, requested_name):
        # Prefer an exact local match so a spoken name opens the password modal
        # immediately, without an unnecessary file-picker dialog.
        requested = Path(requested_name).expanduser()
        candidates = []
        if requested.is_absolute():
            candidates.append(requested)
        else:
            candidates.extend([
                Path.home() / "JarvisWorkspace" / requested,
                Path.home() / requested,
                Path.cwd() / requested,
            ])
        path = next((candidate for candidate in candidates if candidate.exists()), None)

        if path is None:
            start_dir = str(Path.home() / "JarvisWorkspace")
            if kind == "folder":
                selected = QFileDialog.getExistingDirectory(None, "Выбрать папку для шифрования", start_dir)
            else:
                selected, _ = QFileDialog.getOpenFileName(None, "Выбрать файл для шифрования", start_dir)
            if not selected:
                self._bridge.securityResult.emit(False, "Шифрование отменено.")
                return
            path = Path(selected)

        if kind == "folder" and not path.is_dir():
            self._bridge.securityResult.emit(False, f"Папка не найдена: {requested_name}")
            return
        if kind == "file" and not path.is_file():
            self._bridge.securityResult.emit(False, f"Файл не найден: {requested_name}")
            return
        dialog = VaultPasswordDialog(path.name, kind)
        if dialog.exec() != QDialog.Accepted:
            self._bridge.securityResult.emit(False, "Шифрование отменено.")
            return
        password, confirmation = dialog.get_password()
        dialog.clear_fields()
        if not password:
            QMessageBox.warning(None, "JARVIS SECURITY", "Пароль не должен быть пустым.")
            self._bridge.securityResult.emit(False, "Пароль не введён.")
            return
        if password != confirmation:
            QMessageBox.warning(None, "JARVIS SECURITY", "Пароли не совпадают.")
            self._bridge.securityResult.emit(False, "Пароли не совпадают. Повторите попытку.")
            return
        try:
            encrypted = encrypt_path(path, password, kind)
            self._bridge.securityResult.emit(True, f"Объект успешно зашифрован: {encrypted.name}")
        except Exception as exc:
            log.exception("Vault encryption failed")
            QMessageBox.critical(None, "JARVIS SECURITY", f"Не удалось зашифровать объект:\\n{exc}")
            self._bridge.securityResult.emit(False, f"Не удалось зашифровать объект: {exc}")

    @Slot()
    def startVaultDecryption(self):
        start_dir = str(Path.home() / "JarvisWorkspace")
        selected, _ = QFileDialog.getOpenFileName(
            None, "Выбрать хранилище Jarvis", start_dir,
            "Хранилища Jarvis (*.jvault);;Все файлы (*)"
        )
        if not selected:
            self._bridge.securityResult.emit(False, "Расшифровка отменена.")
            return
        password_dialog = VaultPasswordDialog(
            Path(selected).name, "vault", confirm_password=False
        )
        if password_dialog.exec() != QDialog.Accepted:
            self._bridge.securityResult.emit(False, "Расшифровка отменена.")
            return
        password, _ = password_dialog.get_password()
        password_dialog.clear_fields()
        if not password:
            QMessageBox.warning(None, "JARVIS SECURITY", "Пароль не должен быть пустым.")
            self._bridge.securityResult.emit(False, "Пароль не введён.")
            return
        try:
            restore_dir = Path(selected).expanduser().resolve().parent / "Jarvis Restored"
            restore_dir.mkdir(parents=True, exist_ok=True)
            restored = decrypt_vault(selected, password, output_dir=restore_dir)
            QMessageBox.information(
                None, "JARVIS SECURITY",
                f"Хранилище успешно открыто.\nВосстановлено: {restored}"
            )
            self._bridge.securityResult.emit(True, f"Хранилище успешно расшифровано: {restored.name}")
        except Exception as exc:
            log.exception("Vault decryption failed")
            QMessageBox.critical(None, "JARVIS SECURITY", f"Не удалось открыть хранилище:\n{exc}")
            self._bridge.securityResult.emit(False, f"Не удалось расшифровать хранилище: {exc}")

    def _yaml_scalar(self, value):
        if value is None:
            return "null"
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, int):
            return str(value)
        return json.dumps(str(value), ensure_ascii=False)

    def _save_config_value(self, section, key, value):
        """Update one YAML scalar while preserving unrelated comments and formatting."""
        if not self._config_path.is_file():
            raise FileNotFoundError(f"Не найден config.yaml: {self._config_path}")
        lines = self._config_path.read_text(encoding="utf-8").splitlines(keepends=True)
        section_re = re.compile(rf"^{re.escape(section)}\s*:\s*(?:#.*)?$")
        top_re = re.compile(r"^[^\s#][^:]*\s*:")
        section_index = next((i for i, line in enumerate(lines) if section_re.match(line.rstrip("\r\n"))), None)
        rendered = self._yaml_scalar(value)

        if section_index is None:
            if lines and not lines[-1].endswith("\n"):
                lines[-1] += "\n"
            lines.extend([f"{section}:\n", f"  {key}: {rendered}\n"])
        else:
            end = len(lines)
            for i in range(section_index + 1, len(lines)):
                if top_re.match(lines[i]):
                    end = i
                    break
            key_re = re.compile(rf"^(\s+{re.escape(key)}\s*:\s*)(.*?)(\s+#.*)?(\r?\n)?$")
            found = None
            for i in range(section_index + 1, end):
                match = key_re.match(lines[i])
                if match:
                    found = (i, match.group(1), match.group(3) or "", match.group(4) or "\n")
                    break
            if found:
                i, prefix, comment, newline = found
                lines[i] = f"{prefix}{rendered}{comment}{newline}"
            else:
                lines.insert(end, f"  {key}: {rendered}\n")

        temp = self._config_path.with_suffix(self._config_path.suffix + ".tmp")
        temp.write_text("".join(lines), encoding="utf-8")
        temp.replace(self._config_path)

    @Slot()
    def refreshInputDevices(self):
        devices = [{"label": "Системный микрофон по умолчанию", "value": "default"}]
        try:
            import sounddevice as sd
            for index, info in enumerate(sd.query_devices()):
                if int(info.get("max_input_channels", 0)) > 0:
                    name = str(info.get("name", f"Устройство {index}"))
                    devices.append({"label": f"{index} · {name}", "value": str(index)})
        except Exception as exc:
            log.warning("Could not enumerate audio input devices: %s", exc)
            self._set_message(f"Не удалось получить список микрофонов: {exc}")
        self._input_devices = devices
        self.inputDevicesChanged.emit()

    @Slot(str, result=bool)
    def saveInputDevice(self, device_value):
        try:
            value = None if str(device_value) == "default" else int(device_value)
            self._save_config_value("audio", "input_device", value)
            self._cfg.setdefault("audio", {})["input_device"] = value
            self._input_device = "default" if value is None else str(value)
            self.inputDeviceChanged.emit()
            self._set_message("Микрофон сохранён. Перезапусти Jarvis, чтобы применить устройство.")
            return True
        except Exception as exc:
            log.exception("Could not save microphone setting")
            self._set_message(f"Не удалось сохранить микрофон: {exc}")
            return False

    @Slot(str, str, str, result=bool)
    def saveWeatherSettings(self, api_key, city, units):
        city = str(city).strip()
        units = str(units).strip()
        api_key = str(api_key).strip()
        if not city:
            self._set_message("Укажи город для прогноза погоды.")
            return False
        if units not in {"metric", "imperial"}:
            self._set_message("Выбери корректные единицы температуры.")
            return False
        try:
            if api_key:
                save_api_key(api_key)
            elif not load_api_key():
                self._set_message("Введи API-ключ OpenWeatherMap.")
                return False
            self._save_config_value("weather", "city", city)
            self._save_config_value("weather", "units", units)
            self._cfg.setdefault("weather", {}).update({"city": city, "units": units})
            self._weather_city = city
            self._weather_units = units
            self._weather_key_configured = bool(load_api_key())
            self.weatherSettingsChanged.emit()
            self._set_message("Настройки сохранены локально. Доступность API-ключа проверится при запросе погоды.")
            return True
        except Exception as exc:
            log.exception("Could not save weather settings")
            self._set_message(f"Не удалось сохранить настройки погоды: {exc}")
            return False

    @Slot()
    def refreshModels(self):
        try:
            response = requests.get(f"{self._ollama_url}/api/tags", timeout=(1.5, 3.0))
            response.raise_for_status()
            data = response.json()
            models = sorted({str(item.get("name") or item.get("model"))
                             for item in data.get("models", [])
                             if item.get("name") or item.get("model")})
            self._available_models = models
            self.availableModelsChanged.emit()
            self._set_message(f"Подключение к Ollama успешно. Найдено моделей: {len(models)}.")
        except Exception as exc:
            log.info("Ollama model listing unavailable: %s", exc)
            self._available_models = []
            self.availableModelsChanged.emit()
            self._set_message("Ollama недоступна. Проверь, что локальный сервер запущен.")

    @Slot(str, result=bool)
    def saveModel(self, model_name):
        model_name = str(model_name).strip()
        if not re.fullmatch(r"[A-Za-z0-9._:/-]{1,120}", model_name):
            self._set_message("Некорректное имя модели Ollama.")
            return False
        if model_name not in self._available_models:
            self._set_message("Этой модели пока нет в Ollama. Обнови список или импортируй GGUF-файл ниже.")
            return False
        try:
            self._save_config_value("llm", "model", model_name)
            self._cfg.setdefault("llm", {})["model"] = model_name
            self._model = model_name
            self.modelChanged.emit()
            self._set_message(f"Модель {model_name} сохранена. Перезапусти Jarvis, чтобы переключить мозг.")
            return True
        except Exception as exc:
            log.exception("Could not save model setting")
            self._set_message(f"Не удалось сохранить модель: {exc}")
            return False

    @Slot(result=str)
    def chooseGGUFFile(self):
        path, _ = QFileDialog.getOpenFileName(
            None, "Выбрать локальную модель GGUF", str(Path.home()),
            "Модели GGUF (*.gguf);;Все файлы (*)",
        )
        return path

    @Slot(str, str, result=bool)
    def importGGUF(self, source_path, model_tag):
        if self._import_running:
            self._set_message("Импорт модели уже выполняется.")
            return False
        path = Path(str(source_path).strip()).expanduser()
        tag = str(model_tag).strip()
        if not path.is_file():
            self._set_message("Укажи существующий путь к файлу .gguf.")
            return False
        if path.suffix.lower() != ".gguf":
            self._set_message("Поддерживаются файлы моделей .gguf.")
            return False
        if not re.fullmatch(r"[A-Za-z0-9._:-]{1,64}", tag):
            self._set_message("Имя модели: латинские буквы, цифры, точка, дефис, подчёркивание или двоеточие.")
            return False
        self._import_running = True
        self.importRunningChanged.emit()
        self._set_message("Импортирую GGUF в Ollama. Это может занять несколько минут…")
        worker = GGUFImportWorker(path, tag, self)
        worker.completed.connect(self._onImportCompleted)
        worker.finished.connect(self._cleanupImportWorker)
        self._import_worker = worker
        worker.start()
        return True

    @Slot(bool, str, str)
    def _onImportCompleted(self, success, model_tag, details):
        self._import_running = False
        self.importRunningChanged.emit()
        if not success:
            self._set_message(f"Импорт не удался: {details}")
            return
        try:
            self._save_config_value("llm", "model", model_tag)
            self._cfg.setdefault("llm", {})["model"] = model_tag
            self._model = model_tag
            self.modelChanged.emit()
            self.refreshModels()
            self._set_message(f"Модель {model_tag} импортирована и выбрана. Перезапусти Jarvis для её запуска.")
        except Exception as exc:
            self._set_message(f"Модель импортирована, но config.yaml не обновлён: {exc}")

    @Slot()
    def _cleanupImportWorker(self):
        self._import_worker = None

    @Slot(str)
    def setMood(self, mood):
        if mood != self._mood:
            self._mood = mood
            self.moodChanged.emit()

    @Slot(str, float)
    def setCaption(self, caption, seconds=5.0):
        caption = " ".join(str(caption).split())
        if caption != self._caption:
            self._caption = caption
            self.captionChanged.emit()

    @Slot(bool)
    def setSpeaking(self, speaking):
        speaking = bool(speaking)
        if speaking != self._speaking:
            self._speaking = speaking
            self.speakingChanged.emit()

    @Slot(float)
    def setAmplitude(self, amplitude):
        amplitude = max(0.0, min(1.0, float(amplitude)))
        if abs(amplitude - self._amplitude) > 0.015:
            self._amplitude = amplitude
            self.amplitudeChanged.emit()

    @Slot(bool)
    def setMuted(self, muted):
        muted = bool(muted)
        if muted != self._muted:
            self._muted = muted
            self.mutedChanged.emit()
            self.muteRequested.emit(muted)

    @Slot()
    def toggleMuted(self):
        self.setMuted(not self._muted)

    @Slot()
    def talk(self):
        if self._muted:
            self.setCaption("Микрофон выключен. Включи его в панели управления.", 4.0)
            return
        self.talkRequested.emit()


def launch_qml(app, cfg, args):
    """Create the QML window, system tray and the existing Python Brain."""
    app.setApplicationName("Jarvis")
    app.setOrganizationName("Jarvis")
    app.setQuitOnLastWindowClosed(False)

    bridge = Bridge()
    bridge.shutdown.connect(app.quit)
    todo_manager = TodoManager()
    backend = JarvisBackend(bridge, cfg, args.config, todo_manager)

    bridge.securityEncryptRequested.connect(backend.startVaultEncryption)
    bridge.securityDecryptRequested.connect(backend.startVaultDecryption)
    ui_variant = getattr(args, "ui", "desktop")
    qml_file = QML_FILES.get(ui_variant, QML_FILES["desktop"])
    if not qml_file.is_file():
        log.error("QML interface file does not exist: %s", qml_file)
        return 2

    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("jarvis", backend)
    engine.load(QUrl.fromLocalFile(str(qml_file)))

    roots = engine.rootObjects()
    if not roots:
        log.error("Could not load QML interface: %s", qml_file)
        return 2
    if args.check_qml:
        log.info("QML interface loaded successfully (%s): %s", ui_variant, qml_file)
        return 0
    window = roots[0]
    # Keep the desktop edition larger than the mobile design while preserving
    # the same portrait composition. Enforce the size at the native QWindow level.
    fixed_size = QSize(520, 900) if ui_variant == "desktop" else QSize(440, 760)
    window.setMinimumSize(fixed_size)
    window.setMaximumSize(fixed_size)
    window.resize(fixed_size)
    window.show()

    tray_icon = app.style().standardIcon(QStyle.SP_ComputerIcon)
    tray = QSystemTrayIcon(QIcon(tray_icon), app)
    tray.setToolTip("Jarvis — локальный интеллектуальный помощник")
    menu = QMenu()
    show_action = menu.addAction("Показать Jarvis")
    talk_action = menu.addAction("Сказать команду")
    mute_action = menu.addAction("Отключить микрофон")
    mute_action.setCheckable(True)
    menu.addSeparator()
    quit_action = menu.addAction("Полностью выйти")

    def show_window():
        window.show()
        window.raise_()
        window.requestActivate()

    show_action.triggered.connect(show_window)
    talk_action.triggered.connect(lambda: (show_window(), backend.talk()))
    mute_action.toggled.connect(backend.setMuted)
    quit_action.triggered.connect(app.quit)
    tray.setContextMenu(menu)
    tray.activated.connect(
        lambda reason: show_window()
        if reason == QSystemTrayIcon.DoubleClick else None
    )
    tray.show()

    def sync_mute_action(muted):
        blocker = QSignalBlocker(mute_action)
        mute_action.setChecked(bool(muted))
        mute_action.setText("Включить микрофон" if muted else "Отключить микрофон")
        del blocker

    backend.mutedChanged.connect(sync_mute_action)
    brain_ref = {}
    backend.talkRequested.connect(lambda: brain_ref["brain"].talk_now.set() if "brain" in brain_ref else None)
    backend.muteRequested.connect(lambda muted: brain_ref["brain"].set_muted(muted) if "brain" in brain_ref else None)

    if not args.demo:
        brain = Brain(
            cfg,
            bridge,
            set_amp=bridge.amplitude.emit,
            base_dir=args.config.resolve().parent,
            todo_manager=todo_manager,
        )
        brain_ref["brain"] = brain
        brain.start()
    else:
        backend.setCaption("Демо интерфейса Jarvis. Голосовой движок не запущен.", 8.0)
        backend.setMood("neutral")

    return app.exec()
