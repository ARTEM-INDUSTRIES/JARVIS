#!/usr/bin/env bash
set -Eeuo pipefail
REPO="https://github.com/ARTEM-INDUSTRIES/JARVIS"
INSTALL_DIR="${JARVIS_HOME:-$HOME/Jarvis}"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
say() { printf '\n==> %s\n' "$*"; }
case "$(uname -s)" in Linux|Darwin) ;; *) echo "Use install.ps1 on Windows." >&2; exit 2 ;; esac
command -v curl >/dev/null && command -v tar >/dev/null || { echo "curl and tar are required." >&2; exit 2; }
say "Downloading Jarvis source archive"
curl -fL --retry 3 "$REPO/archive/refs/heads/main.tar.gz" -o "$TMP/jarvis.tar.gz"
mkdir "$TMP/source"
tar -xzf "$TMP/jarvis.tar.gz" --strip-components=1 -C "$TMP/source"
if [[ -d "$INSTALL_DIR" ]]; then
  say "Preserving existing configuration and environment"
  [[ ! -f "$INSTALL_DIR/config.yaml" ]] || cp -p "$INSTALL_DIR/config.yaml" "$TMP/source/config.yaml"
  [[ ! -d "$INSTALL_DIR/.venv" ]] || cp -a "$INSTALL_DIR/.venv" "$TMP/source/.venv"
fi
mkdir -p "$(dirname "$INSTALL_DIR")"
OLD_DIR="$INSTALL_DIR.previous"
rm -rf "$OLD_DIR"
[[ ! -d "$INSTALL_DIR" ]] || mv "$INSTALL_DIR" "$OLD_DIR"
mv "$TMP/source" "$INSTALL_DIR"
rm -rf "$OLD_DIR"
chmod +x "$INSTALL_DIR/run.sh" "$INSTALL_DIR/setup.sh"
say "Installing dependencies and Piper voice"
"$INSTALL_DIR/setup.sh"
if [[ "$(uname -s)" == Linux ]]; then
  APP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
  mkdir -p "$APP_DIR"
  cat > "$APP_DIR/jarvis.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Jarvis
Comment=Voice assistant
Exec="$INSTALL_DIR/run.sh"
Path="$INSTALL_DIR"
Terminal=false
Categories=Utility;
DESKTOP
  chmod 644 "$APP_DIR/jarvis.desktop"
  if [[ -d "$HOME/Desktop" ]]; then cp "$APP_DIR/jarvis.desktop" "$HOME/Desktop/Jarvis.desktop"; chmod +x "$HOME/Desktop/Jarvis.desktop"; fi
else
  APP="$HOME/Applications/Jarvis.app"
  mkdir -p "$APP/Contents/MacOS"
  cat > "$APP/Contents/MacOS/Jarvis" <<'LAUNCHER'
#!/bin/bash
exec "$HOME/Jarvis/run.sh"
LAUNCHER
  chmod +x "$APP/Contents/MacOS/Jarvis"
  cat > "$APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict><key>CFBundleName</key><string>Jarvis</string><key>CFBundleIdentifier</key><string>com.artemindustries.jarvis</string><key>CFBundleExecutable</key><string>Jarvis</string><key>CFBundlePackageType</key><string>APPL</string></dict></plist>
PLIST
fi
say "Jarvis installed in $INSTALL_DIR"
echo "Use the Jarvis desktop shortcut or run: $INSTALL_DIR/run.sh"
