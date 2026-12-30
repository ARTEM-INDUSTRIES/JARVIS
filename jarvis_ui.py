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
from PySide6.QtCore import QObject, Property, Signal, Slot, QUrl, QThread, QSize
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtWidgets import (QFileDialog, QDialog,
                               QLineEdit, QLabel, QPushButton, QVBoxLayout, QHBoxLayout, QMessageBox, QInputDialog)

from brain import Brain
from weather import load_api_key, save_api_key
from todo_manager import TodoManager
from security_core import encrypt_path_auto, decrypt_vault_auto
from jarvis_plugins.manager import PluginManager
from jarvis_plugins.dependencies import DependencyConfirmationError
from jarvis_plugins import ui_service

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


class PluginOperationWorker(QThread):
    """Run blocking plugin manager operations outside the GUI thread.

    The worker never touches backend widgets/attributes; it only reports
    ``(ok, message, data)`` through ``done`` (queued to the GUI thread).
    """
    done = Signal(bool, str, "QVariantMap")

    def __init__(self, kind, func, *, plugin_id="", parent=None):
        super().__init__(parent)
        self.kind = str(kind)
        self.plugin_id = str(plugin_id or "")
        self._func = func

    def run(self):
        try:
            result = self._func() or {}
            ok = bool(result.get("ok", False))
            message = str(result.get("message") or "")
            data = result.get("data") if isinstance(result.get("data"), dict) else {}
            self.done.emit(ok, message, data)
        except Exception as exc:
            log.exception("Plugin operation %s failed", self.kind)
            self.done.emit(False, str(exc), {"error": exc.__class__.__name__})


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
    pluginsChanged = Signal()
    runtimesChanged = Signal()
    pluginMessageChanged = Signal()
    pluginLogsChanged = Signal()
    pluginBusyChanged = Signal()
    pluginBusyIdsChanged = Signal()
    pluginPreviewReady = Signal("QVariantMap")
    pluginPermissionPrompt = Signal("QVariantMap")
    pluginUiMessage = Signal(str)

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

        self._plugin_manager = PluginManager(
            ui_callback=self._on_plugin_ui,
            speak_callback=lambda text: self._bridge.caption.emit(str(text), 6.0),
        )
        self._runtime_registry = self._plugin_manager.runtime_registry
        self._plugins = []
        self._runtimes = []
        self._plugin_message = ""
        self._plugin_logs = []
        self._selected_plugin_id = ""
        self._plugin_workers = {}
        self._plugin_busy_ids = set()
        self._closing_plugins = False
        self._plugin_caps = ui_service.platform_capabilities()

        bridge.mood.connect(self.setMood)
        bridge.caption.connect(self.setCaption)
        bridge.speaking.connect(self.setSpeaking)
        bridge.amplitude.connect(self.setAmplitude)
        bridge.todoChanged.connect(self.refreshTodoTasks)
        bridge.todoOpenRequested.connect(self.requestTodoOpen)
        self.pluginUiMessage.connect(self._apply_plugin_ui_message)
        self.refreshInputDevices()
        self.refreshModels()
        self.refreshPlugins()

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
        # Prefer an exact local match so a spoken name selects the object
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
        try:
            encrypted = encrypt_path_auto(path, kind)
            self._bridge.securityResult.emit(True, f"Объект успешно зашифрован: {encrypted.name}")
        except Exception as exc:
            log.exception("Vault encryption failed")
            QMessageBox.critical(None, "JARVIS SECURITY", f"Не удалось зашифровать объект:\n{exc}")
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
        try:
            restore_dir = Path(selected).expanduser().resolve().parent / "Jarvis Restored"
            restore_dir.mkdir(parents=True, exist_ok=True)
            restored = decrypt_vault_auto(selected, output_dir=restore_dir)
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



    def _on_plugin_ui(self, plugin_id, payload):
        if self._closing_plugins:
            return
        msg = str(payload.get("message") or payload.get("title") or "Событие плагина")
        # May be called from a Lua runtime reader thread: forward via Qt signal.
        self.pluginUiMessage.emit(f"[{plugin_id}] {msg}")
        self._bridge.caption.emit(msg, 4.0)

    @Slot(str)
    def _apply_plugin_ui_message(self, text):
        if self._closing_plugins:
            return
        self._plugin_message = str(text)
        self.pluginMessageChanged.emit()

    @Property("QVariantList", notify=pluginsChanged)
    def plugins(self):
        return self._plugins

    @Property("QVariantList", notify=runtimesChanged)
    def runtimes(self):
        return self._runtimes

    @Property(str, notify=pluginMessageChanged)
    def pluginMessage(self):
        return self._plugin_message

    @Property("QVariantList", notify=pluginLogsChanged)
    def pluginLogs(self):
        return self._plugin_logs

    @Property(str, notify=pluginLogsChanged)
    def selectedPluginId(self):
        return self._selected_plugin_id

    @Property(bool, notify=pluginBusyChanged)
    def pluginBusy(self):
        return bool(self._plugin_workers)

    @Property("QVariantList", notify=pluginBusyIdsChanged)
    def pluginBusyIds(self):
        return sorted(self._plugin_busy_ids)

    @Property(str, constant=True)
    def pluginPlatform(self):
        return str(self._plugin_caps.get("platform", ""))

    @Property(bool, constant=True)
    def pluginAndroid(self):
        return bool(self._plugin_caps.get("is_android"))

    @Property(bool, constant=True)
    def pluginSubprocessesSupported(self):
        return bool(self._plugin_caps.get("subprocesses_supported"))

    def _set_plugin_message(self, message):
        self._plugin_message = str(message)
        self.pluginMessageChanged.emit()

    # ---------------- background worker plumbing ----------------
    def _start_plugin_worker(self, key, kind, func, *, plugin_id="", refresh_after=True):
        if self._closing_plugins:
            return False
        existing = self._plugin_workers.get(key)
        if existing is not None and existing.isRunning():
            self._set_plugin_message(f"Подождите: операция «{kind}» уже выполняется…")
            return False

        # No QObject parent: we delete workers explicitly on finished() and never
        # risk ~QThread running while backend is being destroyed on exit.
        worker = PluginOperationWorker(kind, func, plugin_id=plugin_id, parent=None)
        worker.key = str(key)
        worker.refresh_after = bool(refresh_after)
        self._plugin_workers[str(key)] = worker
        if plugin_id:
            self._plugin_busy_ids.add(str(plugin_id))
        self.pluginBusyChanged.emit()
        self.pluginBusyIdsChanged.emit()

        # Slots on self (a QObject in the GUI thread) are invoked via QueuedConnection.
        worker.done.connect(self._on_plugin_worker_done)
        worker.finished.connect(self._on_plugin_worker_finished)
        worker.start()
        return True

    @Slot(bool, str, "QVariantMap")
    def _on_plugin_worker_done(self, ok, message, data):
        if self._closing_plugins:
            return
        w = self.sender()
        kind = getattr(w, "kind", "") if w is not None else ""
        pid = getattr(w, "plugin_id", "") if w is not None else ""
        refresh_after = bool(getattr(w, "refresh_after", True)) if w is not None else True
        data = data if isinstance(data, dict) else {}

        if kind == "runtimes":
            if ok and isinstance(data.get("runtimes"), list):
                self._runtimes = data["runtimes"]
                self.runtimesChanged.emit()
            elif message:
                self._set_plugin_message(f"Не удалось проверить интерпретаторы: {message}")
            return

        if kind == "предпросмотр пакета":
            preview = data.get("preview")
            if isinstance(preview, dict):
                self.pluginPreviewReady.emit(preview)
            if message:
                self._set_plugin_message(message)
            return

        if message:
            self._set_plugin_message(message)
        if refresh_after:
            self.refreshPlugins()
            log_target = str(data.get("plugin_id") or pid or "")
            if log_target and (not self._selected_plugin_id or self._selected_plugin_id == log_target):
                self.refreshPluginLogs(log_target)
            elif self._selected_plugin_id:
                self.refreshPluginLogs(self._selected_plugin_id)

    @Slot()
    def _on_plugin_worker_finished(self):
        w = self.sender()
        if w is None:
            return
        key = getattr(w, "key", "")
        pid = getattr(w, "plugin_id", "")
        if self._plugin_workers.get(key) is w:
            self._plugin_workers.pop(key, None)
        if pid:
            other_busy = any(
                getattr(other, "plugin_id", "") == pid and other is not w and other.isRunning()
                for other in self._plugin_workers.values()
            )
            if not other_busy:
                self._plugin_busy_ids.discard(str(pid))
        if not self._closing_plugins:
            self.pluginBusyChanged.emit()
            self.pluginBusyIdsChanged.emit()
        w.deleteLater()

    @Slot()
    def refreshPlugins(self):
        if self._closing_plugins:
            return
        try:
            raw = self._plugin_manager.list_installed()
            self._plugins = ui_service.build_plugin_cards(
                raw, subprocess_supported=self.pluginSubprocessesSupported
            )
        except Exception as exc:
            log.exception("Failed to list plugins")
            self._plugins = []
            self._set_plugin_message(f"Не удалось загрузить плагины: {exc}")
        self.pluginsChanged.emit()

    @Slot()
    def refreshRuntimes(self):
        def job():
            items = self._runtime_registry.list()
            cards = ui_service.build_runtime_cards(
                items, subprocess_supported=self.pluginSubprocessesSupported
            )
            return {"ok": True, "message": "", "data": {"runtimes": cards}}

        self._start_plugin_worker("runtimes", "runtimes", job, refresh_after=False)

    @Slot(result=str)
    def choosePluginPackage(self):
        try:
            path, _ = QFileDialog.getOpenFileName(
                None, "Выбрать пакет Jarvis (.jarvis)", str(Path.home()),
                "Jarvis plugins (*.jarvis);;Все файлы (*)",
            )
            return str(path or "")
        except Exception as exc:
            self._set_plugin_message(f"Не удалось открыть диалог выбора файла: {exc}")
            return ""

    @Slot()
    def chooseAndPreviewPluginPackage(self):
        path = self.choosePluginPackage()
        if path:
            self.previewPluginPackage(path)

    @Slot(str)
    def previewPluginPackage(self, path):
        raw_path = str(path or "").strip()
        if not raw_path:
            return

        def job():
            preview = ui_service.inspect_package(raw_path, self._plugin_manager)
            err = preview.get("error") or ""
            return {
                "ok": bool(preview.get("ok")),
                "message": "" if preview.get("ok") else f"Ошибка проверки пакета: {err}",
                "data": {"preview": preview},
            }

        self._start_plugin_worker("preview", "предпросмотр пакета", job, refresh_after=False)

    @Slot(str)
    @Slot(str, "QVariantList")
    @Slot(str, "QVariantList", bool)
    def installPluginPackage(self, path, permissions=None, allow_dependencies=False):
        raw_path = str(path or "").strip()
        selected_permissions = list(permissions) if isinstance(permissions, (list, tuple)) else None
        allow_deps = bool(allow_dependencies)

        def job():
            try:
                local_path = ui_service.normalize_local_path(raw_path)
                ui_service.check_jarvis_path(local_path)
                info = self._plugin_manager.install(
                    local_path, grant_permissions=False, allow_dependencies=allow_deps
                )
            except DependencyConfirmationError as exc:
                plan = getattr(exc, "plan", None) or []
                names = ", ".join(
                    str(d.get("name") or d.get("id") or d.get("source") or "?") for d in plan
                )
                return {
                    "ok": False,
                    "message": (
                        "Пакет требует зависимости: " + (names or str(exc)) +
                        ". Установите их заранее или подтвердите установку зависимостей в диалоге предпросмотра."
                    ),
                }
            except Exception as exc:
                return {"ok": False, "message": f"Не удалось установить плагин: {exc}"}

            pid = str(info.get("id") or "")
            declared = list(info.get("permissions") or [])
            if selected_permissions is not None:
                granted = ui_service.filter_confirmable_permissions(declared, selected_permissions)
                self._plugin_manager.set_granted_permissions(pid, granted)
            else:
                granted = list(info.get("granted_permissions") or [])
            msg = f"Установлен модуль {info.get('name')} v{info.get('version')}. Выдано прав: {len(granted)} из {len(declared)}."
            if selected_permissions is None and declared:
                msg += " Разрешения не выдавались автоматически — выдайте их кнопкой «ПРАВА»."
            last_err = str(info.get("last_error") or "")
            if last_err:
                msg += f" Внимание: {last_err}"
            return {"ok": True, "message": msg, "data": {"plugin_id": pid}}

        self._start_plugin_worker("install", "установка пакета", job, refresh_after=True)

    @Slot(str)
    def uninstallPlugin(self, plugin_id):
        pid = str(plugin_id or "").strip()
        if not pid:
            return

        def job():
            try:
                ok = self._plugin_manager.uninstall(pid)
                return {
                    "ok": bool(ok),
                    "message": f"Модуль {pid} удалён." if ok else f"Модуль {pid} не найден.",
                    "data": {"plugin_id": pid},
                }
            except Exception as exc:
                return {"ok": False, "message": f"Не удалось удалить модуль: {exc}"}

        self._start_plugin_worker(f"plugin:{pid}", "удаление модуля", job, plugin_id=pid, refresh_after=True)

    def _run_lifecycle_job(self, pid, action, permissions=None):
        try:
            if permissions is not None:
                item = self._plugin_manager.get_plugin(pid)
                if not item:
                    return {"ok": False, "message": f"Модуль не найден: {pid}"}
                selected = ui_service.filter_confirmable_permissions(item.get("permissions") or [], permissions)
                self._plugin_manager.set_granted_permissions(pid, selected)
            if action == "stop":
                res = self._plugin_manager.stop(pid)
                msg = res.message or res.error or ("Модуль остановлен." if res.ok else "Ошибка остановки.")
            elif action in ("restart",):
                res = self._plugin_manager.restart(pid)
                msg = res.message or res.error or ("Модуль перезапущен." if res.ok else "Ошибка перезапуска.")
            elif action == "disable":
                self._plugin_manager.set_enabled(pid, False)
                return {"ok": True, "message": f"Модуль {pid} выключен.", "data": {"plugin_id": pid}}
            elif action == "save_permissions":
                item = self._plugin_manager.get_plugin(pid)
                declared = list((item or {}).get("permissions") or [])
                selected = ui_service.filter_confirmable_permissions(declared, permissions or [])
                self._plugin_manager.set_granted_permissions(pid, selected)
                return {
                    "ok": True,
                    "message": f"Разрешения «{pid}» обновлены ({len(selected)} из {len(declared)}). Для живого процесса действуют со следующего вызова.",
                    "data": {"plugin_id": pid},
                }
            else:  # start / enable
                res = self._plugin_manager.start(pid)
                msg = res.message or res.error or ("Модуль запущен." if res.ok else "Ошибка запуска.")
            return {"ok": bool(res.ok), "message": str(msg), "data": {"plugin_id": pid}}
        except Exception as exc:
            log.exception("Plugin lifecycle %s failed for %s", action, pid)
            return {"ok": False, "message": f"Операция «{action}» над {pid} завершилась ошибкой: {exc}"}

    def _get_plugin_safe(self, plugin_id):
        try:
            return self._plugin_manager.get_plugin(str(plugin_id or "").strip())
        except Exception as exc:
            self._set_plugin_message(f"Не удалось прочитать данные модуля {plugin_id}: {exc}")
            return None

    def _request_lifecycle(self, plugin_id, action, *, prompt_if_unconfirmed=True):
        if self._closing_plugins:
            return False
        pid = str(plugin_id or "").strip()
        if not pid:
            return False
        item = self._get_plugin_safe(pid)
        if not item:
            self._set_plugin_message(f"Модуль не найден: {pid}")
            return False
        if prompt_if_unconfirmed and action in ("start", "restart", "enable") and ui_service.needs_permission_confirmation(item):
            self._set_plugin_message(f"Требуется подтверждение разрешений для «{item.get('name') or pid}».")
            self.pluginPermissionPrompt.emit(ui_service.permission_prompt_payload(item, action))
            return False
        labels = {"start": "запуск", "restart": "перезапуск", "enable": "включение", "disable": "выключение", "stop": "остановка"}
        return self._start_plugin_worker(
            f"plugin:{pid}",
            labels.get(action, action),
            lambda: self._run_lifecycle_job(pid, action),
            plugin_id=pid,
            refresh_after=True,
        )

    @Slot(str)
    def startPlugin(self, plugin_id):
        self._request_lifecycle(plugin_id, "start")

    @Slot(str)
    def stopPlugin(self, plugin_id):
        self._request_lifecycle(plugin_id, "stop", prompt_if_unconfirmed=False)

    @Slot(str)
    def restartPlugin(self, plugin_id):
        self._request_lifecycle(plugin_id, "restart")

    @Slot(str, bool)
    def setPluginEnabled(self, plugin_id, enabled):
        self._request_lifecycle(plugin_id, "enable" if enabled else "disable", prompt_if_unconfirmed=bool(enabled))

    @Slot(str)
    def requestPermissionEditor(self, plugin_id):
        item = self._get_plugin_safe(plugin_id)
        if not item:
            self._set_plugin_message("Плагин не найден.")
            return
        self.pluginPermissionPrompt.emit(ui_service.permission_prompt_payload(item, "save"))

    @Slot(str, "QVariantList", str)
    def confirmPluginPermissions(self, plugin_id, permissions, action):
        """User explicitly confirmed a subset of permissions (possibly empty)."""
        if self._closing_plugins:
            return
        pid = str(plugin_id or "").strip()
        act = str(action or "save").strip()
        selected = list(permissions) if isinstance(permissions, (list, tuple)) else []
        if not pid:
            return
        item = self._get_plugin_safe(pid)
        if not item:
            self._set_plugin_message(f"Модуль не найден: {pid}")
            return
        internal_action = {
            "start": "start",
            "restart": "restart",
            "enable": "enable",
            "save": "save_permissions",
        }.get(act, "save_permissions")
        labels = {
            "start": "запуск после выдачи прав",
            "restart": "перезапуск после выдачи прав",
            "enable": "включение после выдачи прав",
            "save_permissions": "сохранение разрешений",
        }
        self._start_plugin_worker(
            f"plugin:{pid}",
            labels[internal_action],
            lambda: self._run_lifecycle_job(pid, internal_action, permissions=selected),
            plugin_id=pid,
            refresh_after=True,
        )

    @Slot(str, "QVariantList")
    def setPluginGrantedPermissions(self, plugin_id, permissions):
        self.confirmPluginPermissions(plugin_id, permissions, "save")

    @Slot(str)
    def refreshPluginLogs(self, plugin_id):
        self._selected_plugin_id = str(plugin_id or "").strip()
        try:
            self._plugin_logs = self._plugin_manager.get_logs(self._selected_plugin_id, limit=200)
        except Exception as exc:
            self._plugin_logs = [f"Ошибка чтения логов: {exc}"]
        self.pluginLogsChanged.emit()

    @Slot(str, result=str)
    def pluginDetails(self, plugin_id):
        item = self._get_plugin_safe(plugin_id)
        if not item:
            return "Плагин не найден."
        return ui_service.format_details_text(item)

    @Slot()
    def closePlugins(self):
        """Idempotent shutdown of plugin processes and worker threads."""
        self._closing_plugins = True
        try:
            self._plugin_manager.close()
        except Exception:
            log.exception("PluginManager.close failed during shutdown")
        workers = list(self._plugin_workers.values())
        self._plugin_workers.clear()
        self._plugin_busy_ids.clear()
        for worker in workers:
            try:
                worker.done.disconnect(self._on_plugin_worker_done)
                worker.finished.disconnect(self._on_plugin_worker_finished)
            except Exception:
                pass
        for worker in workers:
            try:
                if worker.isRunning():
                    worker.wait(2000)
                if worker.isRunning():
                    # Process is exiting anyway; make sure Qt cleans up once thread ends.
                    worker.finished.connect(worker.deleteLater)
            except Exception:
                pass
        # Stop anything a worker may have spawned right as shutdown began.
        try:
            self._plugin_manager.close()
        except Exception:
            pass

def launch_qml(app, cfg, args):
    """Create the QML window and the existing Python Brain."""
    app.setApplicationName("Jarvis")
    app.setOrganizationName("Jarvis")
    app.setQuitOnLastWindowClosed(True)

    bridge = Bridge()
    bridge.shutdown.connect(app.quit)
    todo_manager = TodoManager()
    backend = JarvisBackend(bridge, cfg, args.config, todo_manager)
    # Always release Lua runtime processes and plugin worker threads on exit,
    # including --demo (where voice Brain is not started).
    app.aboutToQuit.connect(backend.closePlugins)

    bridge.securityEncryptRequested.connect(backend.startVaultEncryption)
    bridge.securityDecryptRequested.connect(backend.startVaultDecryption)
    ui_variant = getattr(args, "ui", "desktop")
    qml_file = QML_FILES.get(ui_variant, QML_FILES["desktop"])
    if not qml_file.is_file():
        log.error("QML interface file does not exist: %s", qml_file)
        backend.closePlugins()
        return 2

    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("jarvis", backend)
    engine.load(QUrl.fromLocalFile(str(qml_file)))

    roots = engine.rootObjects()
    if not roots:
        log.error("Could not load QML interface: %s", qml_file)
        backend.closePlugins()
        return 2
    if args.check_qml:
        log.info("QML interface loaded successfully (%s): %s", ui_variant, qml_file)
        backend.closePlugins()
        return 0
    window = roots[0]
    # Keep the desktop edition larger than the mobile design while preserving
    # the same portrait composition. Enforce the size at the native QWindow level.
    fixed_size = QSize(520, 900) if ui_variant == "desktop" else QSize(440, 760)
    window.setMinimumSize(fixed_size)
    window.setMaximumSize(fixed_size)
    window.resize(fixed_size)
    window.show()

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
            plugin_manager=backend._plugin_manager,
        )
        brain_ref["brain"] = brain

        def shutdown_brain():
            brain.stop()
            if brain.is_alive():
                brain.join(timeout=3.0)
                if brain.is_alive():
                    log.warning("Voice pipeline did not stop within the shutdown timeout")

        app.aboutToQuit.connect(shutdown_brain)
        brain.start()
    else:
        backend.setCaption("Демо интерфейса Jarvis. Голосовой движок не запущен.", 8.0)
        backend.setMood("neutral")

    return app.exec()
