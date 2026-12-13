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

# Generate/update the standard PySide deployment spec without overwriting
# unrelated settings already maintained by the project.
if [[ ! -f pysidedeploy.spec ]]; then
  "$DEPLOY" buddy.py --init
fi

"$PY" - <<'PY'
from configparser import ConfigParser
from pathlib import Path
import os
p = Path("pysidedeploy.spec")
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
# Always replace extra_args. Reusing the spec's previous value can retain
# stale paths (including the entire .venv) and incompatible Nuitka options.
extra = [
    "--include-data-dir=ui/qml=ui/qml",
    "--include-data-file=config.yaml=config.yaml",
]
for d in ("voices", "wakewords", "assets"):
    if Path(d).is_dir():
        extra.append(f"--include-data-dir={d}={d}")
for package in ("openwakeword", "faster_whisper", "piper", "sounddevice", "ddgs", "onnxruntime"):
    extra.append(f"--include-package={package}")

c["nuitka"]["extra_args"] = " ".join(extra)
c["nuitka"]["mode"] = "standalone"
with p.open("w", encoding="utf-8") as f:
    c.write(f)
print("Prepared pysidedeploy.spec")
PY

rm -rf dist deployment

# Keep the compiler's complete output so failures are diagnosable from the
# build script alone. The log lives outside dist because dist is recreated.
LOG_FILE="${TMPDIR:-/tmp}/jarvis-deploy.log"
echo "[BUILD] Running PySide6 deploy; log: $LOG_FILE"
if ! "$DEPLOY" -c pysidedeploy.spec --force --mode standalone 2>&1 | tee "$LOG_FILE"; then
  echo "[ERROR] PySide6/Nuitka compilation failed. Last 100 log lines:" >&2
  tail -n 100 "$LOG_FILE" >&2
  exit 3
fi

DIST_DIR="$(find dist -maxdepth 4 -type d -name '*.dist' -print -quit)"
[[ -n "$DIST_DIR" && -d "$DIST_DIR" ]] || {
  echo '[ERROR] Nuitka did not produce a *.dist directory.' >&2
  echo '[DEBUG] Build output directories:' >&2
  find dist deployment -maxdepth 3 -type d -print 2>/dev/null | head -n 100 >&2 || true
  echo "[DEBUG] Full deploy log: $LOG_FILE" >&2
  exit 3
}
BIN="$(find "$DIST_DIR" -maxdepth 2 -type f -name '*.bin' -executable -print -quit)"
[[ -n "$BIN" ]] || {
  echo "[ERROR] Could not find an executable *.bin in $DIST_DIR." >&2
  echo '[DEBUG] Files produced:' >&2
  find "$DIST_DIR" -maxdepth 3 -type f -print | head -n 200 >&2
  echo "[DEBUG] Full deploy log: $LOG_FILE" >&2
  exit 3
}

APPDIR="$ROOT/dist/Jarvis.AppDir"
mkdir -p "$APPDIR/usr/lib/jarvis" "$APPDIR/usr/share/applications" "$APPDIR/usr/share/icons/hicolor/512x512/apps"
cp -a "$DIST_DIR"/. "$APPDIR/usr/lib/jarvis/"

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
CONFIG="$APP/config.yaml"
[[ -f "$CONFIG" ]] || CONFIG="$HOME/.config/jarvis/config.yaml"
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
echo "[OK] AppImage: $OUT"
