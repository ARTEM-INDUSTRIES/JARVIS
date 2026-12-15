#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
PY="${PYTHON:-python}"
DEPLOY="$(command -v pyside6-deploy || true)"
[[ -n "$DEPLOY" ]] || { echo 'pyside6-deploy is not installed.' >&2; exit 2; }

for f in buddy.py jarvis_ui.py brain.py agent_tools.py platform_adapter.py config.yaml ui/qml/Desktop.qml ui/qml/Mobile.qml; do
  [[ -f "$f" ]] || { echo "Missing required file: $f" >&2; exit 2; }
done

# Keep the developer-maintained spec untouched: build from a temporary copy.
if [[ ! -f pysidedeploy.spec ]]; then
  "$DEPLOY" buddy.py --init
fi
BUILD_SPEC="$(mktemp "$ROOT/.pysidedeploy.appimage.XXXXXX.spec")"
cp pysidedeploy.spec "$BUILD_SPEC"
trap 'rm -f "$BUILD_SPEC"' EXIT

"$PY" - "$BUILD_SPEC" <<'PY'
from configparser import ConfigParser
from pathlib import Path
import os
import sys
p = Path(sys.argv[1])
c = ConfigParser(interpolation=None)
c.read(p, encoding="utf-8")
for section in ("app", "python", "qt", "nuitka"):
    if not c.has_section(section):
        c.add_section(section)
c["app"]["title"] = "Jarvis"
c["app"]["project_dir"] = str(Path.cwd())
c["app"]["input_file"] = "buddy.py"
c["app"]["exec_directory"] = "./dist"
c["python"]["python_path"] = str(Path(os.sys.executable).resolve())
c["qt"]["qml_files"] = "ui/qml/Desktop.qml,ui/qml/Mobile.qml"
extra = [
    "--include-data-dir=ui/qml=ui/qml",
    "--include-data-file=config.yaml=config.yaml",
]
# The configured Piper voice is a required runtime asset, not an optional
# directory that may silently disappear from a successful release build.
import yaml
config = yaml.safe_load(Path("config.yaml").read_text(encoding="utf-8")) or {}
voice = Path(str((config.get("tts") or {}).get("voice", "")))
if voice.is_absolute() or ".." in voice.parts or not voice.parts:
    raise SystemExit(f"Unsafe or missing tts.voice path in config.yaml: {voice}")
if not voice.is_file():
    raise SystemExit(f"Required Piper voice is missing: {voice}. Download it before building.")
if not Path(str(voice) + ".json").is_file():
    raise SystemExit(f"Required Piper voice config is missing: {voice}.json")
extra.append("--include-data-dir=voices=voices")
for d in ("wakewords", "assets"):
    if Path(d).is_dir():
        extra.append(f"--include-data-dir={d}={d}")
for package in ("openwakeword", "faster_whisper", "piper", "sounddevice", "ddgs", "onnxruntime"):
    extra.append(f"--include-package={package}")
old = c["nuitka"].get("extra_args", "").replace("\n", " ").split()
for item in extra:
    if item not in old:
        old.append(item)
c["nuitka"]["extra_args"] = " ".join(old)
c["nuitka"]["mode"] = "standalone"
with p.open("w", encoding="utf-8") as f:
    c.write(f)
print("Prepared pysidedeploy.spec")
PY

rm -rf dist
mkdir -p dist
"$DEPLOY" -c "$BUILD_SPEC" --force --mode standalone
DIST_DIR="$(find dist -maxdepth 3 -type d -name '*.dist' -print -quit)"
[[ -n "$DIST_DIR" && -d "$DIST_DIR" ]] || { echo 'Nuitka did not produce a *.dist directory.' >&2; exit 3; }
BIN="$(find "$DIST_DIR" -maxdepth 1 -type f -name '*.bin' -print -quit)"
[[ -n "$BIN" ]] || { echo 'Could not find the compiled Jarvis *.bin executable.' >&2; exit 3; }

APPDIR="$ROOT/dist/Jarvis.AppDir"
mkdir -p "$APPDIR/usr/lib/jarvis" "$APPDIR/usr/share/applications" "$APPDIR/usr/share/icons/hicolor/512x512/apps"
cp -a "$DIST_DIR"/. "$APPDIR/usr/lib/jarvis/"

# Persist the configured voice path so AppRun can seed the user's runtime assets.
"$PY" - <<'PYVOICE' > "$APPDIR/usr/lib/jarvis/.jarvis-voice-path"
import yaml
from pathlib import Path
config = yaml.safe_load(Path("config.yaml").read_text(encoding="utf-8")) or {}
print(config["tts"]["voice"])
PYVOICE

# Use the same simple brand mark already present in Desktop.qml's header (≋).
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
# AppImage desktop integration expects a raster icon too. Render the exact
# existing QML header mark (≋), not a newly invented replacement logo.
QT_QPA_PLATFORM=offscreen "$PY" - <<'PYICON'
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
from pathlib import Path

# QSvgRenderer/QFontDatabase need a GUI application even for headless CI rendering.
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
APP="$HERE/usr/lib/jarvis"
BIN="$(find "$APP" -maxdepth 1 -type f -name '*.bin' -print -quit)"
[[ -n "$BIN" ]] || { echo 'Jarvis executable not found inside AppImage.' >&2; exit 127; }
# AppImage contents are read-only. Keep mutable settings in the user's
# XDG config directory and seed them from the bundled template only once.
CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/jarvis"
CONFIG="$CONFIG_DIR/config.yaml"
TEMPLATE="$APP/config.yaml"
[[ -f "$TEMPLATE" ]] || { echo 'Bundled config.yaml is missing.' >&2; exit 78; }
mkdir -p "$CONFIG_DIR"
if [[ ! -f "$CONFIG" ]]; then
  TMP_CONFIG="$(mktemp "$CONFIG_DIR/.config.yaml.XXXXXX")"
  trap 'rm -f "$TMP_CONFIG"' EXIT
  cp "$TEMPLATE" "$TMP_CONFIG"
  chmod 600 "$TMP_CONFIG"
  mv -n "$TMP_CONFIG" "$CONFIG"
  rm -f "$TMP_CONFIG"
  trap - EXIT
fi
# Brain resolves relative resource paths against the config directory. Copy
# the bundled Piper model there once, so voice playback works outside the AppDir.
VOICE_REL="$(cat "$APP/.jarvis-voice-path")"
case "$VOICE_REL" in
  voices/*.onnx) ;;
  *) echo "Invalid bundled Piper voice path: $VOICE_REL" >&2; exit 78 ;;
esac
mkdir -p "$CONFIG_DIR/$(dirname "$VOICE_REL")"
if [[ ! -s "$CONFIG_DIR/$VOICE_REL" ]]; then
  cp "$APP/$VOICE_REL" "$CONFIG_DIR/$VOICE_REL"
fi
if [[ ! -s "$CONFIG_DIR/$VOICE_REL.json" ]]; then
  cp "$APP/$VOICE_REL.json" "$CONFIG_DIR/$VOICE_REL.json"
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
# Smoke-check the produced artifact itself, not just the AppDir.
EXTRACT_DIR="$(mktemp -d "$ROOT/dist/appimage-smoke.XXXXXX")"
trap 'rm -rf "$EXTRACT_DIR"; rm -f "$BUILD_SPEC"' EXIT
(
  cd "$EXTRACT_DIR"
  APPIMAGE_EXTRACT_AND_RUN=1 "$OUT" --appimage-extract >/dev/null
)
[[ -x "$EXTRACT_DIR/squashfs-root/AppRun" ]] || { echo 'AppImage extraction smoke test failed: AppRun missing.' >&2; exit 4; }
[[ -f "$EXTRACT_DIR/squashfs-root/usr/share/applications/jarvis.desktop" ]] || { echo 'AppImage extraction smoke test failed: desktop entry missing.' >&2; exit 4; }
echo "[OK] AppImage extraction smoke test passed"
echo "[OK] AppImage: $OUT"
