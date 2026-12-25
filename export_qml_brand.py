#!/usr/bin/env python3
"""Export the existing Jarvis header brand mark directly from the QML UI."""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen") 
os.environ.setdefault("QT_QUICK_BACKEND", "software")
os.environ.setdefault("QSG_RHI_BACKEND", "software")

from PySide6.QtCore import Property, QSize, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickItem
from PySide6.QtCore import QObject


class DummyJarvis(QObject):
    """Minimal view model: enough properties for Desktop.qml to render offline."""

    @Property(bool, constant=True)
    def muted(self):
        return False

    @Property(str, constant=True)
    def mood(self):
        return "neutral"

    @Property(bool, constant=True)
    def speaking(self):
        return False

    @Property(float, constant=True)
    def amplitude(self):
        return 0.0

    @Property(str, constant=True)
    def caption(self):
        return ""

    @Property(str, constant=True)
    def modelName(self):
        return "qwen3:8b"

    @Property("QVariantList", constant=True)
    def inputDevices(self):
        return ["Default"]

    @Property(str, constant=True)
    def inputDevice(self):
        return "default"

    @Property("QVariantList", constant=True)
    def availableModels(self):
        return ["qwen3:8b"]

    @Property(str, constant=True)
    def settingsMessage(self):
        return ""

    @Property(bool, constant=True)
    def importRunning(self):
        return False

    @Property(str, constant=True)
    def wakeName(self):
        return "HEY JARVIS"

    @Slot()
    def refreshInputDevices(self):
        pass

    @Slot()
    def refreshModels(self):
        pass

    @Slot()
    def talk(self):
        pass

    @Slot()
    def toggleMuted(self):
        pass

    @Slot(bool)
    def setMuted(self, _muted):
        pass

    @Slot(str)
    def saveInputDevice(self, _device):
        pass

    @Slot(str)
    def saveModel(self, _model):
        pass

    @Slot(result=str)
    def chooseGGUFFile(self):
        return ""

    @Slot(str, str)
    def importGGUF(self, _path, _tag):
        pass

    @Property("QVariantList", constant=True)
    def todoTasks(self):
        return []

    @Property(str, constant=True)
    def weatherCity(self):
        return ""

    @Property(bool, constant=True)
    def weatherKeyConfigured(self):
        return False

    @Property(str, constant=True)
    def weatherUnits(self):
        return "metric"

    todoOpenRequested = Signal()

    @Slot()
    def refreshTodoTasks(self):
        pass

    @Slot(str)
    def addTodoTask(self, _title):
        pass

    @Slot(str)
    def removeTodoTask(self, _task_id):
        pass

    @Slot(str, bool)
    def setTodoTaskCompleted(self, _task_id, _completed):
        pass

    @Slot(str, str, str, result=bool)
    def saveWeatherSettings(self, _api_key, _city, _units):
        return False


def main() -> int:
    if len(sys.argv) != 3:
        print("Usage: export_qml_brand.py Desktop.qml output.png", file=sys.stderr)
        return 2

    qml_path = Path(sys.argv[1]).expanduser().resolve()
    output_path = Path(sys.argv[2]).expanduser().resolve()
    if not qml_path.is_file():
        print(f"QML file not found: {qml_path}", file=sys.stderr)
        return 2

    app = QGuiApplication(sys.argv[:1])
    engine = QQmlApplicationEngine()
    backend = DummyJarvis()
    engine.rootContext().setContextProperty("jarvis", backend)
    engine.load(QUrl.fromLocalFile(str(qml_path)))

    roots = engine.rootObjects()
    if not roots:
        print("Could not load Desktop.qml to export the existing brand mark.", file=sys.stderr)
        return 3

    window = roots[0]
    window.show()
    app.processEvents()

    brand = window.findChild(QQuickItem, "jarvisBrandMark")
    if brand is None:
        print("QML item 'jarvisBrandMark' was not found. The QML installer patch may be missing.", file=sys.stderr)
        return 4

    result_holder = {"ok": False, "error": None}

    def on_ready(result):
        try:
            image = result.image()
            if image.isNull():
                raise RuntimeError("Qt returned an empty image for the existing header logo.")
            output_path.parent.mkdir(parents=True, exist_ok=True)
            if not image.save(str(output_path), "PNG"):
                raise RuntimeError(f"Could not write {output_path}")
            result_holder["ok"] = True
        except Exception as exc:  # noqa: BLE001
            result_holder["error"] = str(exc)
        app.exit(0)

    grab = brand.grabToImage(QSize(512, 512))
    if grab is None:
        print("Qt could not capture the existing QML logo.", file=sys.stderr)
        return 5
    grab.ready.connect(lambda: on_ready(grab))
    QTimer.singleShot(10000, lambda: app.exit(0))
    app.exec()

    if not result_holder["ok"]:
        print(result_holder["error"] or "Timed out while rendering the QML logo.", file=sys.stderr)
        return 6

    print(f"Exported existing Jarvis header logo from QML: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
