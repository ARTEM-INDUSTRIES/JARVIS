#!/usr/bin/env python3
"""Jarvis: QML interface + the existing local Python voice agent."""
import argparse
import logging
import signal
import shutil
import sys
from pathlib import Path

import yaml
from PySide6.QtWidgets import QApplication

HERE = Path(__file__).resolve().parent

DEFAULTS = {
    "look": {"eye_color": "#5BE7FF", "face_plate": True, "scale": 1.0,
             "follow_cursor": True, "captions": True, "sleep_after_minutes": 10},
    "wake": {"words": ["hey_jarvis"], "threshold": 0.5, "chime": True},
    "audio": {"input_device": None, "output_device": None, "speech_level": 300,
              "silence_seconds": 0.8, "max_listen_seconds": 12, "follow_up_seconds": 4},
    "stt": {"model": "base.en", "language": "en", "device": "cpu", "compute_type": "int8"},
    "llm": {"url": "http://localhost:11434", "model": "llama3.2:3b", "temperature": 0.7,
            "keep_alive": "30m", "history_turns": 6, "think": None},
    "tts": {"voice": "voices/en_US-amy-medium.onnx", "speed": 1.0},
    "personality": "You are Pip, a small cheerful robot who lives on the user's desktop. "
                   "Keep answers short: one to three sentences.",
}


def load_config(path):
    cfg = {k: (dict(v) if isinstance(v, dict) else v) for k, v in DEFAULTS.items()}
    if path.exists():
        user = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for k, v in user.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
    else:
        logging.warning("No config at %s, using defaults", path)
    if isinstance(cfg["wake"]["words"], str):
        cfg["wake"]["words"] = [cfg["wake"]["words"]]
    return cfg



def prepare_frozen_runtime(config_path):
    """Seed mutable config/runtime models from the PyInstaller one-file payload."""
    if not getattr(sys, "frozen", False):
        return

    bundle_root = Path(getattr(sys, "_MEIPASS", HERE))
    config_path = Path(config_path).expanduser()
    config_path.parent.mkdir(parents=True, exist_ok=True)

    bundled_config = bundle_root / "config.yaml"
    if not config_path.exists():
        if not bundled_config.is_file():
            raise FileNotFoundError(f"Bundled config.yaml is missing: {bundled_config}")
        temporary = config_path.with_name(config_path.name + ".tmp")
        shutil.copy2(bundled_config, temporary)
        temporary.chmod(0o600)
        temporary.replace(config_path)

    user_config = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    tts = user_config.get("tts") or {}
    configured_voice = Path(str(tts.get("voice", "")))
    if (configured_voice.is_absolute() or not configured_voice.parts
            or ".." in configured_voice.parts or configured_voice.parts[0] != "voices"
            or configured_voice.suffix != ".onnx"):
        raise ValueError(f"Unsafe configured Piper voice path: {configured_voice}")

    # Brain resolves relative assets from the user config directory. Extract the
    # embedded voice there once, while leaving any user-managed replacement intact.
    for relative in (configured_voice, Path(str(configured_voice) + ".json")):
        source = bundle_root / relative
        target = config_path.parent / relative
        if source.is_file() and not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)

    wake = user_config.get("wake") or {}
    words = wake.get("words") or []
    if isinstance(words, str):
        words = [words]
    for word in words:
        relative = Path(str(word))
        if (relative.suffix.lower() not in {".onnx", ".tflite"}
                or relative.is_absolute() or ".." in relative.parts
                or not relative.parts or relative.parts[0] != "wakewords"):
            continue
        source = bundle_root / relative
        target = config_path.parent / relative
        if source.is_file() and not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", type=Path, default=HERE / "config.yaml")
    ap.add_argument("--demo", action="store_true", help="show the QML interface without starting voice/audio")
    ap.add_argument("--ui", choices=("desktop", "mobile"), default="desktop", help="choose desktop or mobile QML layout")
    ap.add_argument("--check-qml", action="store_true", help="load the QML window and exit; used to validate the UI")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )
    prepare_frozen_runtime(args.config)
    cfg = load_config(args.config)
    app = QApplication(sys.argv)
    signal.signal(signal.SIGINT, signal.SIG_DFL)

    from jarvis_ui import launch_qml
    sys.exit(launch_qml(app, cfg, args))


if __name__ == "__main__":
    main()
