#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$HOME/.local/share/applications"
MIME_DIR="$HOME/.local/share/mime/packages"
MIME_APPS="$HOME/.local/share/applications/mimeapps.list"
MIME_TYPE="application/x-jarvis-vault"

rm -f "$APP_DIR/jarvis-vault.desktop" "$MIME_DIR/jarvis-vault.xml"

if [[ -f "$MIME_APPS" ]]; then
  python3 - "$MIME_APPS" "$MIME_TYPE" <<'PY'
from pathlib import Path
import sys

path = Path(sys.argv[1])
mime = sys.argv[2]
lines = path.read_text(encoding="utf-8").splitlines()
out = []
for line in lines:
    if line.startswith(mime + "="):
        continue
    out.append(line)
path.write_text("\n".join(out) + ("\n" if out else ""), encoding="utf-8")
PY
fi

if command -v update-mime-database >/dev/null 2>&1 && [[ -d "$HOME/.local/share/mime" ]]; then
  update-mime-database "$HOME/.local/share/mime"
fi
if command -v update-desktop-database >/dev/null 2>&1 && [[ -d "$APP_DIR" ]]; then
  update-desktop-database "$APP_DIR" || true
fi

echo "Старая ассоциация .jvault удалена. Теперь файл не открывается двойным щелчком через JARVIS Vault."
