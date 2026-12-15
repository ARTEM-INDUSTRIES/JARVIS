#!/usr/bin/env python3
"""Jarvis Mobile companion client for Android (PySide6 + QML)."""
import logging
import sys
from pathlib import Path

import PySide6
from PySide6 import QtNetwork  # Include Qt Network support in Android deployment.
from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine

from android_backend import AndroidBackend


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    app = QGuiApplication(sys.argv)
    app.setApplicationName("Jarvis")
    app.setOrganizationName("Jarvis")
    engine = QQmlApplicationEngine()

    # On Android, the Qt libraries and QML imports are unpacked into the
    # PySide6 wheel inside python-for-android's private Python bundle. Do not
    # rely on Qt's build-time QML import prefix pointing at that runtime path.
    qml_import_path = Path(PySide6.__file__).resolve().parent / "Qt" / "qml"
    if qml_import_path.is_dir():
        engine.addImportPath(str(qml_import_path))
        logging.info("Added PySide6 QML import path: %s", qml_import_path)
    else:
        logging.error("PySide6 QML import directory is missing: %s", qml_import_path)

    def log_qml_warnings(warnings):
        for warning in warnings:
            logging.error("QML load warning: %s", warning.toString())

    engine.warnings.connect(log_qml_warnings)

    backend = AndroidBackend()
    engine.rootContext().setContextProperty("jarvis", backend)
    qml_path = Path(__file__).resolve().parent / "ui" / "qml" / "Android.qml"
    if not qml_path.is_file():
        logging.error("Android QML was not found: %s", qml_path)
        return 2
    logging.info("Loading Android QML: %s", qml_path)
    logging.info("Qt QML import paths: %s", engine.importPathList())
    engine.load(QUrl.fromLocalFile(str(qml_path)))
    if not engine.rootObjects():
        logging.error("Failed to load Android QML: %s", qml_path)
        return 3
    logging.info("Android QML loaded successfully (%d root object(s))", len(engine.rootObjects()))
    backend.connectServer()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
