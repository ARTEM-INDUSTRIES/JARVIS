#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
PY="${PYTHON:-python}"

command -v "$PY" >/dev/null 2>&1 || { echo "Python interpreter not found: $PY" >&2; exit 2; }
"$PY" -m PyInstaller --version >/dev/null 2>&1 || {
  echo "PyInstaller is missing. Install desktop-build-requirements.txt first." >&2
  exit 2
}

for f in buddy.py jarvis_ui.py brain.py config.yaml ui/qml/Desktop.qml ui/qml/Mobile.qml; do
  [[ -f "$f" ]] || { echo "Missing required file: $f" >&2; exit 2; }
done

# The configured Piper voice is embedded in the one-file executable. It is
# copied to the user config directory on first launch by buddy.py.
VOICE_PATH="$("$PY" - <<'PY'
import yaml
from pathlib import Path
cfg = yaml.safe_load(Path("config.yaml").read_text(encoding="utf-8")) or {}
voice = Path(str((cfg.get("tts") or {}).get("voice", "")))
if voice.is_absolute() or not voice.parts or ".." in voice.parts or voice.parts[0] != "voices":
    raise SystemExit(f"Unsafe tts.voice path in config.yaml: {voice}")
if voice.suffix != ".onnx":
    raise SystemExit(f"Configured Piper voice must be an .onnx file: {voice}")
for path in (voice, Path(str(voice) + ".json")):
    if not path.is_file() or path.stat().st_size == 0:
        raise SystemExit(f"Required Piper runtime asset is missing: {path}")
print(voice.as_posix())
PY
)"

rm -rf dist/pyinstaller dist/pyinstaller-work dist/pyinstaller-spec dist/Jarvis.AppDir
mkdir -p dist/pyinstaller dist/pyinstaller-work dist/pyinstaller-spec

ARGS=(
  --noconfirm
  --clean
  --onefile
  --windowed
  --name Jarvis
  --distpath dist/pyinstaller
  --workpath dist/pyinstaller-work
  --specpath dist/pyinstaller-spec
  --paths .
  --add-data "$ROOT/config.yaml:."
  --add-data "$ROOT/ui/qml:ui/qml"
  --add-data "$ROOT/voices:voices"
  --collect-all PySide6
  --collect-all shiboken6
  --collect-all openwakeword
  --collect-all faster_whisper
  --collect-all ctranslate2
  --collect-all av
  --collect-all piper
  --collect-all onnxruntime
  --collect-all sounddevice
  --collect-all numpy
  --collect-all scipy
  --collect-all sklearn
  --collect-all tokenizers
  --collect-all ddgs
  --collect-all cryptography
  --collect-all argon2
  --collect-all keyring
  --hidden-import PySide6.QtQml
  --hidden-import PySide6.QtQuick
  --hidden-import PySide6.QtQuickControls2
  --hidden-import PySide6.QtSvg
  --hidden-import yaml
  --hidden-import rapidfuzz
  --hidden-import rapidfuzz.distance
  --hidden-import rapidfuzz.fuzz
)
for optional_dir in wakewords assets; do
  if [[ -d "$optional_dir" ]]; then
    ARGS+=(--add-data "$ROOT/$optional_dir:$optional_dir")
  fi
done

echo "[BUILD] PyInstaller onefile (configured voice: $VOICE_PATH)"
"$PY" -m PyInstaller "${ARGS[@]}" buddy.py

BINARY="$ROOT/dist/pyinstaller/Jarvis"
[[ -s "$BINARY" && -x "$BINARY" ]] || {
  echo "PyInstaller did not produce executable dist/pyinstaller/Jarvis." >&2
  find dist/pyinstaller -maxdepth 2 -type f -printf '%p (%s bytes)\n' >&2 || true
  exit 3
}
if command -v file >/dev/null 2>&1; then
  file "$BINARY" | grep -q 'ELF .*executable' || {
    echo "PyInstaller output is not a Linux ELF executable." >&2
    file "$BINARY" >&2
    exit 3
  }
fi

APPDIR="$ROOT/dist/Jarvis.AppDir"
mkdir -p "$APPDIR/usr/bin" "$APPDIR/usr/share/applications" "$APPDIR/usr/share/icons/hicolor/512x512/apps"
install -m 755 "$BINARY" "$APPDIR/usr/bin/Jarvis"

# A small SVG icon is used when the project does not ship a branded icon.
ICON_SOURCE=""
for candidate in assets/jarvis.svg assets/icon.svg icons/jarvis.svg jarvis.svg; do
  if [[ -f "$candidate" ]]; then ICON_SOURCE="$candidate"; break; fi
done
if [[ -n "$ICON_SOURCE" ]]; then
  cp "$ICON_SOURCE" "$APPDIR/usr/share/icons/hicolor/512x512/apps/jarvis.svg"
else
  cat > "$APPDIR/usr/share/icons/hicolor/512x512/apps/jarvis.svg" <<'SVG'
<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512" viewBox="0 0 512 512">
 <rect x="24" y="24" width="464" height="464" rx="112" fill="#102C3D" stroke="#28647D" stroke-width="12"/>
 <text x="256" y="328" text-anchor="middle" font-family="sans-serif" font-size="270" font-weight="700" fill="#8AF1FF">≋</text>
</svg>
SVG
fi
cp "$APPDIR/usr/share/icons/hicolor/512x512/apps/jarvis.svg" "$APPDIR/jarvis.svg"

# Render a PNG icon for AppImage desktop integration using the build venv's Qt.
QT_QPA_PLATFORM=offscreen "$PY" - <<'PYICON'
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
from pathlib import Path
app = QGuiApplication([])
src = Path("dist/Jarvis.AppDir/jarvis.svg")
out = Path("dist/Jarvis.AppDir/jarvis.png")
renderer = QSvgRenderer(str(src))
if not renderer.isValid():
    raise SystemExit("Invalid Jarvis SVG icon")
image = QImage(QSize(512, 512), QImage.Format.Format_ARGB32_Premultiplied)
image.fill(Qt.GlobalColor.transparent)
painter = QPainter(image)
renderer.render(painter)
painter.end()
if not image.save(str(out), "PNG"):
    raise SystemExit("Could not render Jarvis icon PNG")
Path("dist/Jarvis.AppDir/.DirIcon").symlink_to("jarvis.png")
Path("dist/Jarvis.AppDir/usr/share/icons/hicolor/512x512/apps/jarvis.png").write_bytes(out.read_bytes())
PYICON

cat > "$APPDIR/AppRun" <<'RUN'
#!/usr/bin/env bash
set -Eeuo pipefail
HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/jarvis"
CONFIG="$CONFIG_DIR/config.yaml"
mkdir -p "$CONFIG_DIR"
# buddy.py seeds the config and embedded voice from PyInstaller's one-file
# extraction directory before initializing the application.
exec "$HERE/usr/bin/Jarvis" --config "$CONFIG" "$@"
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

APPIMAGETOOL="$ROOT/dist/appimagetool-x86_64.AppImage"
if [[ ! -x "$APPIMAGETOOL" ]]; then
  curl -fL --retry 3 \
    https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage \
    -o "$APPIMAGETOOL"
  chmod +x "$APPIMAGETOOL"
fi

mkdir -p "$ROOT/dist/release"
OUT="$ROOT/dist/release/Jarvis-Linux-x86_64.AppImage"
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "$APPIMAGETOOL" "$APPDIR" "$OUT"
chmod +x "$OUT"
file "$OUT"

# Validate the actual AppImage and the embedded PyInstaller onefile ELF.
EXTRACT_DIR="$(mktemp -d "$ROOT/dist/appimage-smoke.XXXXXX")"
trap 'rm -rf "$EXTRACT_DIR"' EXIT
(
  cd "$EXTRACT_DIR"
  APPIMAGE_EXTRACT_AND_RUN=1 "$OUT" --appimage-extract >/dev/null
)
[[ -x "$EXTRACT_DIR/squashfs-root/AppRun" ]] || { echo "AppImage smoke test failed: AppRun missing." >&2; exit 4; }
[[ -x "$EXTRACT_DIR/squashfs-root/usr/bin/Jarvis" ]] || { echo "AppImage smoke test failed: Jarvis executable missing." >&2; exit 4; }
[[ -f "$EXTRACT_DIR/squashfs-root/usr/share/applications/jarvis.desktop" ]] || { echo "AppImage smoke test failed: desktop entry missing." >&2; exit 4; }
echo "[OK] PyInstaller onefile + AppImage extraction smoke tests passed"
echo "[OK] AppImage: $OUT"
