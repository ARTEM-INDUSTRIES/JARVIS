# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller build for the JARVIS desktop application.

Use onedir for Qt/QML and native audio/ML libraries: it is more reliable than
onefile for plugin discovery and gives faster startup.
"""
from pathlib import Path
from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH)

datas = [
    (str(ROOT / "config.yaml"), "."),
    (str(ROOT / "ui" / "qml"), "ui/qml"),
    (str(ROOT / "commands"), "commands"),
]
for directory in ("voices", "wakewords", "assets"):
    source = ROOT / directory
    if source.is_dir():
        datas.append((str(source), directory))

binaries = []
hiddenimports = [
    "openwakeword.model",
    "openwakeword.utils",
    "piper",
    "piper.voice",
    "sounddevice",
    "ddgs",
]

# Qt's QML runtime, platform plugins and translations must travel with the app.
for package in (
    "PySide6",
    "shiboken6",
    "openwakeword",
    "faster_whisper",
    "ctranslate2",
    "onnxruntime",
    "piper",
    "sounddevice",
    "av",
    "ddgs",
):
    package_datas, package_binaries, package_hidden = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_hidden

a = Analysis(
    ["buddy.py"],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=sorted(set(hiddenimports)),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Jarvis",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Jarvis",
)
