#!/usr/bin/env python3
"""Jarvis Mobile companion client for Android (PySide6 + QML)."""
import faulthandler
import logging
import os
import sys
import traceback
from pathlib import Path

# Configure file logging before creating Qt objects. Android's logcat is not
# readily available to end users, so preserve startup failures in app storage.
_LOGGER = logging.getLogger("jarvis.startup")
_FAULT_FILE = None


def _configure_startup_logging(data_dir: Path) -> Path | None:
    global _FAULT_FILE
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        log_path = data_dir / "startup.log"
        handler = logging.FileHandler(log_path, encoding="utf-8")
        handler.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)s %(name)s: %(message)s"
        ))
        root = logging.getLogger()
        root.setLevel(logging.INFO)
        root.addHandler(handler)
        _FAULT_FILE = open(data_dir / "python-fault.log", "a", buffering=1)
        faulthandler.enable(file=_FAULT_FILE)
        _LOGGER.info("=== JARVIS STARTUP ===")
        _LOGGER.info("Python: %s", sys.version)
        _LOGGER.info("Executable: %s", sys.executable)
        _LOGGER.info("Working directory: %s", os.getcwd())
        _LOGGER.info("Log file: %s", log_path)
        return log_path
    except Exception:
        # Keep startup possible even if app-private storage is unavailable.
        logging.basicConfig(level=logging.INFO)
        logging.exception("Could not initialize persistent startup logging")
        return None


def main() -> int:
    try:
        from PySide6.QtCore import QStandardPaths
        data_dir = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation))
    except BaseException:
        data_dir = Path(os.environ.get("HOME", "/tmp")) / ".jarvis"
    log_path = _configure_startup_logging(data_dir)

    def _uncaught_exception(exc_type, exc_value, exc_tb):
        _LOGGER.critical("Uncaught Python exception", exc_info=(exc_type, exc_value, exc_tb))

    sys.excepthook = _uncaught_exception

    try:
        import PySide6
        from PySide6 import QtNetwork  # Include Qt Network support in Android deployment.
        from PySide6.QtCore import QUrl, QtMsgType, qInstallMessageHandler
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQml import QQmlApplicationEngine
        from android_backend import AndroidBackend
    except BaseException:
        _LOGGER.exception("Fatal error importing PySide6 or Android backend")
        raise

    def _qt_message_handler(mode, context, message):
        level = logging.ERROR if mode in (QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg) else logging.WARNING
        _LOGGER.log(level, "Qt: %s (file=%s line=%s)", message, context.file, context.line)

    qInstallMessageHandler(_qt_message_handler)
    _LOGGER.info("Creating QGuiApplication")
    app = QGuiApplication(sys.argv)
    app.setApplicationName("Jarvis")
    app.setOrganizationName("Jarvis")
    engine = QQmlApplicationEngine()

    qml_import_path = Path(PySide6.__file__).resolve().parent / "Qt" / "qml"
    if qml_import_path.is_dir():
        engine.addImportPath(str(qml_import_path))
        _LOGGER.info("Added PySide6 QML import path: %s", qml_import_path)
    else:
        _LOGGER.error("PySide6 QML import directory is missing: %s", qml_import_path)

    def log_qml_warnings(warnings):
        for warning in warnings:
            _LOGGER.error("QML load warning: %s", warning.toString())

    engine.warnings.connect(log_qml_warnings)
    backend = AndroidBackend()
    engine.rootContext().setContextProperty("jarvis", backend)
    qml_path = Path(__file__).resolve().parent / "ui" / "qml" / "Android.qml"
    if not qml_path.is_file():
        _LOGGER.critical("Android QML was not found: %s", qml_path)
        return 2

    _LOGGER.info("Loading Android QML: %s", qml_path)
    _LOGGER.info("Qt QML import paths: %s", engine.importPathList())
    engine.load(QUrl.fromLocalFile(str(qml_path)))
    if not engine.rootObjects():
        _LOGGER.critical("Failed to load Android QML; app data log: %s", log_path)
        return 3

    _LOGGER.info("Android QML loaded successfully (%d root object(s))", len(engine.rootObjects()))
    backend.connectServer()
    _LOGGER.info("Entering Qt event loop")
    return app.exec()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BaseException:
        _LOGGER.critical("Fatal startup failure", exc_info=True)
        raise
