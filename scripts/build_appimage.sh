#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PY="${PYTHON:-python3}"
PY="$(command -v "$PY" 2>/dev/null || true)"
[[ -n "$PY" && -x "$PY" ]] || {
  echo "[ERROR] Python interpreter not found. Set PYTHON=/path/to/python." >&2
  exit 2
}
PY="$(cd -- "$(dirname -- "$PY")" && pwd)/$(basename -- "$PY")"

DEPLOY="$(command -v pyside6-deploy || true)"
[[ -n "$DEPLOY" ]] || {
  echo "[ERROR] pyside6-deploy is not installed in PATH." >&2
  echo "        Install PySide6 in the active environment: $PY -m pip install PySide6" >&2
  exit 2
}
[[ -x "$DEPLOY" ]] || {
  echo "[ERROR] pyside6-deploy is not executable: $DEPLOY" >&2
  exit 2
}

DEPLOY="$DEPLOY" "$PY" - <<'PYCHECK'
import os
import shlex
import shutil
import sys
from pathlib import Path

try:
    import PySide6
    from PySide6.QtSvg import QSvgRenderer
except Exception as exc:
    raise SystemExit(f"PySide6 (including QtSvg) is unavailable: {exc}")

# Console scripts normally carry an absolute Python shebang. Catch the common
# case where PATH points to a pyside6-deploy from a different environment.
deploy = Path(os.environ["DEPLOY"])
try:
    first_line = deploy.open(encoding="utf-8").readline().strip()
except OSError as exc:
    raise SystemExit(f"Cannot inspect pyside6-deploy launcher: {exc}")
if first_line.startswith("#!"):
    command = shlex.split(first_line[2:])
    if command:
        interpreter = command[0]
        if Path(interpreter).name == "env" and len(command) > 1:
            interpreter = shutil.which(command[1]) or command[1]
        if Path(interpreter).name.startswith("python"):
            if Path(interpreter).resolve() != Path(sys.executable).resolve():
                raise SystemExit(
                    "pyside6-deploy belongs to a different Python environment. "
                    f"Selected Python: {sys.executable}; deploy shebang: {first_line}. "
                    "Activate the matching environment or set PATH/PYTHON consistently."
                )
PYCHECK

for f in buddy.py jarvis_ui.py brain.py agent_tools.py platform_adapter.py config.yaml ui/qml/Desktop.qml ui/qml/Mobile.qml; do
  [[ -f "$f" ]] || { echo "[ERROR] Missing required file: $f" >&2; exit 2; }
done

# AppRun uses a per-user config.yaml, but the voice model is a read-only
# application resource. Download the configured voice before collecting Nuitka
# data files so every AppImage contains its ONNX model and JSON metadata.
VOICE_NAME="$("$PY" - <<'PYVOICE'
from pathlib import Path
import yaml

config = yaml.safe_load(Path("config.yaml").read_text(encoding="utf-8")) or {}
voice = str(config.get("tts", {}).get("voice") or "").strip()
if not voice:
    raise SystemExit("config.yaml does not define tts.voice")
path = Path(voice).expanduser()
if path.suffix.lower() != ".onnx":
    raise SystemExit(f"Expected a Piper .onnx voice path, got: {voice}")
print(path.stem)
PYVOICE
)"
VOICE_MODEL="$ROOT/voices/$VOICE_NAME.onnx"
VOICE_CONFIG="$VOICE_MODEL.json"
if [[ ! -s "$VOICE_MODEL" || ! -s "$VOICE_CONFIG" ]]; then
  echo "[BUILD] Downloading configured Piper voice: $VOICE_NAME"
  mkdir -p "$ROOT/voices"
  "$PY" -m piper.download_voices "$VOICE_NAME" --download-dir "$ROOT/voices"
fi
[[ -s "$VOICE_MODEL" && -s "$VOICE_CONFIG" ]] || {
  echo "[ERROR] Piper voice download did not produce both files:" >&2
  echo "        $VOICE_MODEL" >&2
  echo "        $VOICE_CONFIG" >&2
  exit 2
}

if [[ ! -f pysidedeploy.spec ]]; then
  "$DEPLOY" buddy.py --init
fi
[[ -f pysidedeploy.spec ]] || {
  echo "[ERROR] pyside6-deploy --init did not create pysidedeploy.spec." >&2
  exit 2
}

"$PY" - <<'PYSPEC'
from configparser import ConfigParser
from pathlib import Path
import sys

spec = Path("pysidedeploy.spec")
config = ConfigParser(interpolation=None)
if not config.read(spec, encoding="utf-8"):
    raise SystemExit(f"Could not read deployment spec: {spec}")
for section in ("app", "python", "qt", "nuitka"):
    if not config.has_section(section):
        config.add_section(section)

config["app"]["title"] = "Jarvis"
config["app"]["project_dir"] = str(Path.cwd())
config["app"]["input_file"] = "buddy.py"
config["app"]["exec_directory"] = "./dist"
config["python"]["python_path"] = str(Path(sys.executable).resolve())
config["qt"]["qml_files"] = "ui/qml/Desktop.qml,ui/qml/Mobile.qml"

extra = [
    "--include-data-dir=ui/qml=ui/qml",
    "--include-data-file=config.yaml=config.yaml",
]
for directory in ("voices", "wakewords", "assets"):
    if Path(directory).is_dir():
        extra.append(f"--include-data-dir={directory}={directory}")
for package in ("openwakeword", "faster_whisper", "av", "piper", "sounddevice", "onnxruntime"):
    extra.append(f"--include-package={package}")

config["nuitka"]["extra_args"] = " ".join(extra)
config["nuitka"]["mode"] = "standalone"
with spec.open("w", encoding="utf-8") as stream:
    config.write(stream)
print(f"[BUILD] Prepared {spec} with Python {sys.executable}")
PYSPEC

LOG_FILE="$(mktemp "${TMPDIR:-/tmp}/jarvis-deploy.XXXXXX.log")"
echo "[BUILD] Deployment log: $LOG_FILE"
rm -rf -- dist deployment

if ! "$DEPLOY" -c pysidedeploy.spec --force --mode standalone 2>&1 | tee "$LOG_FILE"; then
  echo "[ERROR] PySide6/Nuitka compilation failed. Last 100 log lines:" >&2
  tail -n 100 "$LOG_FILE" >&2
  echo "[ERROR] Full log: $LOG_FILE" >&2
  exit 3
fi

DIST_DIR="$(find dist -type d -name '*.dist' -print -quit)"
[[ -n "$DIST_DIR" && -d "$DIST_DIR" ]] || {
  echo "[ERROR] Nuitka did not produce a *.dist directory." >&2
  find dist deployment -maxdepth 4 -print 2>/dev/null | head -n 150 >&2 || true
  echo "[ERROR] Full deploy log: $LOG_FILE" >&2
  exit 3
}
BIN="$(find "$DIST_DIR" -type f -name '*.bin' -executable -print -quit)"
[[ -n "$BIN" ]] || {
  echo "[ERROR] No executable *.bin found in $DIST_DIR." >&2
  find "$DIST_DIR" -maxdepth 4 -type f -print | head -n 200 >&2
  echo "[ERROR] Full deploy log: $LOG_FILE" >&2
  exit 3
}

APPDIR="$ROOT/dist/Jarvis.AppDir"
mkdir -p "$APPDIR/usr/lib/jarvis" "$APPDIR/usr/share/applications" "$APPDIR/usr/share/icons/hicolor/512x512/apps"
cp -a "$DIST_DIR/." "$APPDIR/usr/lib/jarvis/"

ICON_SOURCE=""
for candidate in assets/jarvis.svg assets/icon.svg icons/jarvis.svg jarvis.svg; do
  if [[ -f "$candidate" ]]; then ICON_SOURCE="$candidate"; break; fi
done
if [[ -n "$ICON_SOURCE" ]]; then
  cp "$ICON_SOURCE" "$APPDIR/jarvis.svg"
else
  cat > "$APPDIR/jarvis.svg" <<'SVG'
<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512" viewBox="0 0 512 512">
 <rect x="24" y="24" width="464" height="464" rx="112" fill="#102C3D" stroke="#28647D" stroke-width="12"/>
 <text x="256" y="328" text-anchor="middle" font-family="sans-serif" font-size="270" font-weight="700" fill="#8AF1FF">≋</text>
</svg>
SVG
fi
cp "$APPDIR/jarvis.svg" "$APPDIR/usr/share/icons/hicolor/512x512/apps/jarvis.svg"

QT_QPA_PLATFORM=offscreen "$PY" - <<'PYICON'
from pathlib import Path
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

app = QGuiApplication([])
source = Path("dist/Jarvis.AppDir/jarvis.svg")
target = Path("dist/Jarvis.AppDir/jarvis.png")
renderer = QSvgRenderer(str(source))
if not renderer.isValid():
    raise SystemExit(f"Invalid SVG application icon: {source}")
image = QImage(QSize(512, 512), QImage.Format.Format_ARGB32_Premultiplied)
image.fill(Qt.GlobalColor.transparent)
painter = QPainter(image)
renderer.render(painter)
painter.end()
if not image.save(str(target), "PNG"):
    raise SystemExit(f"Could not write PNG icon: {target}")
Path("dist/Jarvis.AppDir/.DirIcon").symlink_to("jarvis.png")
Path("dist/Jarvis.AppDir/usr/share/icons/hicolor/512x512/apps/jarvis.png").write_bytes(target.read_bytes())
PYICON

cat > "$APPDIR/AppRun" <<'RUN'
#!/usr/bin/env bash
set -Eeuo pipefail
HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
APP="$HERE/usr/lib/jarvis"
BIN="$(find "$APP" -type f -name '*.bin' -executable -print -quit)"
[[ -n "$BIN" ]] || { echo "Jarvis executable not found inside AppImage." >&2; exit 127; }

CONFIG_ROOT="${XDG_CONFIG_HOME:-$HOME/.config}"
CONFIG_DIR="$CONFIG_ROOT/jarvis"
CONFIG="$CONFIG_DIR/config.yaml"
if [[ ! -f "$CONFIG" ]]; then
  mkdir -p "$CONFIG_DIR"
  cp "$APP/config.yaml" "$CONFIG"
fi
exec "$BIN" --config "$CONFIG" "$@"
RUN
chmod +x "$APPDIR/AppRun"

cat > "$APPDIR/usr/share/applications/jarvis.desktop" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=Jarvis
GenericName=Local AI Assistant
Comment=Your local intelligent assistant
Exec=AppRun
Icon=jarvis
Terminal=false
Categories=Utility;AudioVideo;
StartupNotify=true
DESKTOP
cp "$APPDIR/usr/share/applications/jarvis.desktop" "$APPDIR/jarvis.desktop"

TOOL_CACHE="${XDG_CACHE_HOME:-$HOME/.cache}/jarvis"
mkdir -p "$TOOL_CACHE"
APPIMAGETOOL="$TOOL_CACHE/appimagetool-x86_64.AppImage"
if [[ ! -x "$APPIMAGETOOL" ]]; then
  APPIMAGETOOL_URL="${APPIMAGETOOL_URL:-https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage}"
  DOWNLOAD_TMP="$(mktemp "${TMPDIR:-/tmp}/appimagetool.XXXXXX")"
  trap 'rm -f -- "$DOWNLOAD_TMP"' EXIT
  curl -fL --retry 3 "$APPIMAGETOOL_URL" -o "$DOWNLOAD_TMP"
  chmod +x "$DOWNLOAD_TMP"
  if [[ -n "${APPIMAGETOOL_SHA256:-}" ]]; then
    echo "${APPIMAGETOOL_SHA256}  $DOWNLOAD_TMP" | sha256sum --check --status || {
      echo "[ERROR] appimagetool SHA256 verification failed." >&2
      exit 4
    }
  else
    echo "[WARN] APPIMAGETOOL_SHA256 is unset; downloaded appimagetool is not checksum-verified." >&2
  fi
  mv "$DOWNLOAD_TMP" "$APPIMAGETOOL"
  trap - EXIT
fi

mkdir -p "$ROOT/dist/release"
OUT="$ROOT/dist/release/Jarvis-Linux-x86_64.AppImage"
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "$APPIMAGETOOL" "$APPDIR" "$OUT"
chmod +x "$OUT"
file "$OUT"
echo "[OK] AppImage: $OUT"
echo "[INFO] Deployment log: $LOG_FILE"
