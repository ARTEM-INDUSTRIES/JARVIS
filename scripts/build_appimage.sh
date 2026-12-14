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

for file in buddy.py jarvis_ui.py brain.py agent_tools.py platform_adapter.py config.yaml JARVIS.spec ui/qml/Desktop.qml ui/qml/Mobile.qml; do
  [[ -f "$file" ]] || { echo "[ERROR] Missing required file: $file" >&2; exit 2; }
done

"$PY" -m py_compile buddy.py jarvis_ui.py brain.py weather.py eyes.py agent_tools.py platform_adapter.py todo_manager.py
rm -rf -- dist build

echo "[BUILD] Creating Linux onedir bundle with PyInstaller"
"$PY" -m PyInstaller --clean --noconfirm --distpath dist --workpath build JARVIS.spec

BUNDLE="$ROOT/dist/Jarvis"
[[ -x "$BUNDLE/Jarvis" ]] || {
  echo "[ERROR] PyInstaller executable missing: $BUNDLE/Jarvis" >&2
  find "$ROOT/dist" -maxdepth 4 -type f -print | head -n 150 >&2 || true
  exit 3
}
[[ -f "$BUNDLE/_internal/config.yaml" ]] || { echo "[ERROR] config.yaml missing from bundle" >&2; exit 3; }
[[ -f "$BUNDLE/_internal/ui/qml/Desktop.qml" ]] || { echo "[ERROR] Desktop.qml missing from bundle" >&2; exit 3; }

echo "[TEST] Loading the frozen QML application offscreen"
QT_QPA_PLATFORM=offscreen "$BUNDLE/Jarvis" --config "$BUNDLE/_internal/config.yaml" --demo --check-qml

APPDIR="$ROOT/dist/Jarvis.AppDir"
mkdir -p "$APPDIR/usr/lib/jarvis" "$APPDIR/usr/share/applications" "$APPDIR/usr/share/icons/hicolor/scalable/apps"
cp -a "$BUNDLE/." "$APPDIR/usr/lib/jarvis/"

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
cp "$APPDIR/jarvis.svg" "$APPDIR/.DirIcon"
cp "$APPDIR/jarvis.svg" "$APPDIR/usr/share/icons/hicolor/scalable/apps/jarvis.svg"

cat > "$APPDIR/AppRun" <<'RUN'
#!/usr/bin/env bash
set -Eeuo pipefail
HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
APP="$HERE/usr/lib/jarvis"
CONFIG_ROOT="${XDG_CONFIG_HOME:-$HOME/.config}"
CONFIG_DIR="$CONFIG_ROOT/jarvis"
CONFIG="$CONFIG_DIR/config.yaml"
if [[ ! -f "$CONFIG" ]]; then
  mkdir -p "$CONFIG_DIR"
  cp "$APP/_internal/config.yaml" "$CONFIG"
fi
if [[ -d "$APP/_internal/commands" && ! -d "$CONFIG_DIR/commands" ]]; then
  cp -a "$APP/_internal/commands" "$CONFIG_DIR/commands"
fi
if [[ -d "$APP/_internal/voices" && ! -d "$CONFIG_DIR/voices" ]]; then
  cp -a "$APP/_internal/voices" "$CONFIG_DIR/voices"
fi
exec "$APP/Jarvis" --config "$CONFIG" "$@"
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
