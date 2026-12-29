#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="${JARVIS_PROJECT_DIR:-$HOME/desktop-ai-buddy}"
APP_DIR="$HOME/.local/share/applications"
BIN_DIR="$HOME/.local/bin"
ICON_ROOT="$HOME/.local/share/icons/hicolor"
DESKTOP_FILE="$APP_DIR/jarvis.desktop"
LAUNCHER="$BIN_DIR/jarvis-open"
STAMP="$(date +%Y%m%d-%H%M%S)"
PYTHON="$PROJECT_DIR/.venv/bin/python"

mkdir -p "$APP_DIR" "$BIN_DIR"

# First use an actual existing PNG/SVG brand asset if the project has one.
find_brand_icon() {
  local candidate
  local candidates=(
    "${JARVIS_ICON:-}"
    "$PROJECT_DIR/assets/jarvis.svg"
    "$PROJECT_DIR/assets/jarvis.png"
    "$PROJECT_DIR/assets/jarvis-logo.svg"
    "$PROJECT_DIR/assets/jarvis-logo.png"
    "$PROJECT_DIR/assets/logo-jarvis.svg"
    "$PROJECT_DIR/assets/logo-jarvis.png"
    "$PROJECT_DIR/assets/logo.svg"
    "$PROJECT_DIR/assets/logo.png"
    "$PROJECT_DIR/assets/icon.svg"
    "$PROJECT_DIR/assets/icon.png"
    "$PROJECT_DIR/jarvis.svg"
    "$PROJECT_DIR/jarvis.png"
    "$PROJECT_DIR/logo.svg"
    "$PROJECT_DIR/logo.png"
    "$PROJECT_DIR/icon.svg"
    "$PROJECT_DIR/icon.png"
    "$PROJECT_DIR/ui/assets/jarvis.svg"
    "$PROJECT_DIR/ui/assets/jarvis.png"
    "$PROJECT_DIR/assets/icons/jarvis.svg"
    "$PROJECT_DIR/assets/icons/jarvis.png"
    "$PROJECT_DIR/assets/branding/logo.svg"
    "$PROJECT_DIR/assets/branding/logo.png"
    "$PROJECT_DIR/branding/logo.svg"
    "$PROJECT_DIR/branding/logo.png"
  )
  for candidate in "${candidates[@]}"; do
    [[ -n "$candidate" && -f "$candidate" ]] || continue
    printf '%s\n' "$candidate"
    return 0
  done

  if [[ -d "$PROJECT_DIR" ]]; then
    candidate="$(find "$PROJECT_DIR" -maxdepth 6 -type f \
      \( -iname '*jarvis*.svg' -o -iname '*jarvis*.png' -o -iname '*jarvis*.webp' -o -iname '*jarvis*.ico' -o -iname '*logo*.svg' -o -iname '*logo*.png' -o -iname '*logo*.webp' -o -iname '*logo*.ico' \) \
      ! -path '*/.venv/*' ! -path '*/.git/*' ! -path '*/backups/*' \
      ! -path '*/__pycache__/*' ! -path '*/dist/*' -print -quit 2>/dev/null || true)"
    if [[ -n "$candidate" ]]; then
      printf '%s\n' "$candidate"
      return 0
    fi
  fi
  return 1
}

ICON_SOURCE=""
ICON_TMP=""
if ! ICON_SOURCE="$(find_brand_icon)"; then
  # In the current GUI version, the corporate mark is drawn directly in QML
  # (the small wave mark in the header), not stored as a separate image file.
  # Export that exact existing QML item rather than inventing/substituting art.
  QML_FILE="$PROJECT_DIR/ui/qml/Desktop.qml"
  EXPORTER="$PROJECT_DIR/export_qml_brand.py"
  if [[ ! -x "$PYTHON" ]]; then
    echo "Не найден Python-окружение проекта: $PYTHON" >&2
    exit 1
  fi
  if [[ ! -f "$EXPORTER" || ! -f "$QML_FILE" ]]; then
    echo "Не найден экспортёр QML-логотипа или Desktop.qml." >&2
    echo "Скопируй оба файла из архива jarvis_menu_installer_v2 в $PROJECT_DIR." >&2
    exit 1
  fi

  # Mark the exact 40x40 header brand element so the exporter can capture it.
  "$PYTHON" - "$QML_FILE" <<'PYMARK'
from pathlib import Path
import re
import sys
p = Path(sys.argv[1])
s = p.read_text(encoding="utf-8")
if 'objectName: "jarvisBrandMark"' not in s:
    pattern = re.compile(r'(Rectangle\s*\{\s*\n)(\s*Layout\.preferredWidth:\s*40\s*\n\s*Layout\.preferredHeight:\s*40)', re.M)
    updated, count = pattern.subn(r'\1                    objectName: "jarvisBrandMark"\n\2', s, count=1)
    if count != 1:
        raise SystemExit("Не нашёл исходный элемент фирменного знака в хедере Desktop.qml; исходник не изменён.")
    backup = p.with_name(p.name + ".before-menu-icon." + __import__("time").strftime("%Y%m%d-%H%M%S"))
    backup.write_text(s, encoding="utf-8")
    p.write_text(updated, encoding="utf-8")
PYMARK

  ICON_TMP="$(mktemp --suffix=.png)"
  if ! QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software QSG_RHI_BACKEND=software \
       "$PYTHON" "$EXPORTER" "$QML_FILE" "$ICON_TMP"; then
    rm -f "$ICON_TMP"
    echo "Не удалось экспортировать существующий знак Jarvis из Desktop.qml." >&2
    exit 1
  fi
  ICON_SOURCE="$ICON_TMP"
  echo "Для меню использован существующий фирменный знак из хедера QML (не новая графика)."
fi

ext="${ICON_SOURCE##*.}"
ext="${ext,,}"
if [[ "$ext" == "svg" ]]; then
  install -Dm644 "$ICON_SOURCE" "$ICON_ROOT/scalable/apps/jarvis.svg"
else
  mkdir -p "$ICON_ROOT/512x512/apps"
  if [[ "$ICON_SOURCE" == "$ICON_TMP" ]]; then
    install -Dm644 "$ICON_SOURCE" "$ICON_ROOT/512x512/apps/jarvis.png"
  else
    "$PYTHON" - "$ICON_SOURCE" "$ICON_ROOT/512x512/apps/jarvis.png" <<'PYICON'
import sys
from PySide6.QtGui import QImage, QPainter
from PySide6.QtCore import Qt
src, dst = sys.argv[1:]
image = QImage(src)
if image.isNull():
    raise SystemExit(f"Не удалось прочитать логотип: {src}")
scaled = image.scaled(480, 480, Qt.KeepAspectRatio, Qt.SmoothTransformation)
canvas = QImage(512, 512, QImage.Format_ARGB32)
canvas.fill(Qt.transparent)
painter = QPainter(canvas)
painter.drawImage((512 - scaled.width()) // 2, (512 - scaled.height()) // 2, scaled)
painter.end()
if not canvas.save(dst, "PNG"):
    raise SystemExit(f"Не удалось сохранить иконку: {dst}")
PYICON
  fi
  ICON_ROOT_FILE="$ICON_ROOT/512x512/apps/jarvis.png"
  # Also provide a standard 128px icon for panels/menus that request small sizes.
  "$PYTHON" - "$ICON_ROOT_FILE" "$ICON_ROOT/128x128/apps/jarvis.png" <<'PYSMALL'
import sys
from PySide6.QtGui import QImage
from PySide6.QtCore import Qt
src, dst = sys.argv[1:]
im = QImage(src).scaled(128, 128, Qt.KeepAspectRatio, Qt.SmoothTransformation)
if im.isNull() or not im.save(dst, "PNG"):
    raise SystemExit("Не удалось создать 128px вариант иконки.")
PYSMALL
fi

cat > "$LAUNCHER" <<'LAUNCH'
#!/usr/bin/env bash
set -euo pipefail
if systemctl --user is-active --quiet jarvis.service; then
  systemctl --user restart jarvis.service
else
  systemctl --user start jarvis.service
fi
LAUNCH
chmod 755 "$LAUNCHER"

if [[ -f "$DESKTOP_FILE" ]]; then
  cp -a "$DESKTOP_FILE" "$DESKTOP_FILE.bak.$STAMP"
fi
cat > "$DESKTOP_FILE" <<EOF
[Desktop Entry]
Version=1.0
Type=Application
Name=Jarvis
GenericName=Local AI Assistant
Comment=Локальный интеллектуальный голосовой помощник
Exec=$LAUNCHER
TryExec=/usr/bin/systemctl
Icon=jarvis
Terminal=false
StartupNotify=true
StartupWMClass=Jarvis
Categories=Utility;AudioVideo;ArtificialIntelligence;
Keywords=Jarvis;AI;Assistant;Voice;Local;Ollama;
EOF
chmod 644 "$DESKTOP_FILE"

# Install the same branded launcher directly on the user's desktop.
if command -v xdg-user-dir >/dev/null 2>&1; then
  DESKTOP_DIR="$(xdg-user-dir DESKTOP 2>/dev/null || true)"
else
  DESKTOP_DIR=""
fi
DESKTOP_DIR="${DESKTOP_DIR:-$HOME/Desktop}"
mkdir -p "$DESKTOP_DIR"
DESKTOP_SHORTCUT="$DESKTOP_DIR/JARVIS.desktop"
install -m 755 "$DESKTOP_FILE" "$DESKTOP_SHORTCUT"
# GNOME may require the desktop launcher to be marked as trusted.
if command -v gio >/dev/null 2>&1; then
  gio set "$DESKTOP_SHORTCUT" metadata::trusted true >/dev/null 2>&1 || true
fi
printf 'Desktop shortcut: %s\\n' "$DESKTOP_SHORTCUT"

if command -v desktop-file-validate >/dev/null 2>&1; then
  desktop-file-validate "$DESKTOP_FILE"
fi
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$APP_DIR" || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f -t "$ICON_ROOT" >/dev/null 2>&1 || true
fi
if command -v xdg-desktop-menu >/dev/null 2>&1; then
  xdg-desktop-menu forceupdate >/dev/null 2>&1 || true
fi
[[ -n "$ICON_TMP" ]] && rm -f "$ICON_TMP"

printf '\nJarvis добавлен в меню приложений.\n'
printf 'Desktop entry: %s\n' "$DESKTOP_FILE"
printf 'Launcher:      %s\n' "$LAUNCHER"
printf 'Icon:          %s\n' "$ICON_ROOT/512x512/apps/jarvis.png"
