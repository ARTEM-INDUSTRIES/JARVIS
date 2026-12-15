#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
PYTHON="$ROOT/.venv/bin/python"
if [[ ! -x "$PYTHON" ]]; then
  echo "Не найдено виртуальное окружение: $PYTHON" >&2
  exit 1
fi
if ! ldconfig -p 2>/dev/null | grep -q 'libfuse.so.2'; then
  echo "Не найдена libfuse.so.2. На Arch Linux установи: sudo pacman -S fuse2" >&2
  exit 1
fi
if ! command -v update-mime-database >/dev/null 2>&1; then
  echo "Не найдена update-mime-database (пакет shared-mime-info)." >&2
  exit 1
fi
APP_DIR="$HOME/.local/share/applications"
MIME_DIR="$HOME/.local/share/mime/packages"
mkdir -p "$APP_DIR" "$MIME_DIR"
cat > "$MIME_DIR/jarvis-vault.xml" <<'XML'
<?xml version="1.0"?>
<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">
  <mime-type type="application/x-jarvis-vault">
    <comment>JARVIS encrypted vault</comment>
    <glob pattern="*.jvault"/>
  </mime-type>
</mime-info>
XML
cat > "$APP_DIR/jarvis-vault.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=JARVIS Vault
Comment=Unlock and mount a JARVIS encrypted folder
Exec="$PYTHON" "$ROOT/vault_open.py" %f
Terminal=false
NoDisplay=true
MimeType=application/x-jarvis-vault;
DESKTOP
update-mime-database "$HOME/.local/share/mime"
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$APP_DIR" || true
fi
xdg-mime default jarvis-vault.desktop application/x-jarvis-vault
echo "Готово: двойной щелчок по .jvault запускает JARVIS Vault."
