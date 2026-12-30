#!/usr/bin/env bash
set -Eeuo pipefail
REPO="https://github.com/ARTEM-INDUSTRIES/JARVIS"
INSTALL_DIR="${JARVIS_HOME:-$HOME/Jarvis}"
PRE_RELEASE=0
for arg in "$@"; do
  case "$arg" in
    --pre-release) PRE_RELEASE=1 ;;
    -h|--help)
      echo "Usage: $0 [--pre-release]"
      exit 0
      ;;
    *)
      echo "Unknown option: $arg" >&2
      echo "Usage: $0 [--pre-release]" >&2
      exit 2
      ;;
  esac
done
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
say() { printf '\n==> %s\n' "$*"; }
case "$(uname -s)" in Linux|Darwin) ;; *) echo "Use install.ps1 on Windows." >&2; exit 2 ;; esac
command -v curl >/dev/null && command -v tar >/dev/null || { echo "curl and tar are required." >&2; exit 2; }
if [[ "$PRE_RELEASE" == 1 ]]; then
  command -v python3 >/dev/null || { echo "python3 is required to resolve the latest pre-release." >&2; exit 2; }
  say "Finding the latest Jarvis pre-release"
  RELEASE_URL="$(curl -fsSL --retry 3 \
    -H "Accept: application/vnd.github+json" \
    -H "X-GitHub-Api-Version: 2022-11-28" \
    "https://api.github.com/repos/ARTEM-INDUSTRIES/JARVIS/releases?per_page=100" |
    python3 -c 'import json,sys; releases=json.load(sys.stdin); release=next((r for r in releases if r.get("prerelease") and not r.get("draft")), None); print(release["tarball_url"] if release else "")') )"
  if [[ -z "$RELEASE_URL" ]]; then
    echo "No published Jarvis pre-release was found." >&2
    exit 1
  fi
  say "Downloading latest Jarvis pre-release source"
  curl -fL --retry 3 "$RELEASE_URL" -o "$TMP/jarvis.tar.gz"
else
  say "Downloading Jarvis source archive (main)"
  curl -fL --retry 3 "$REPO/archive/refs/heads/main.tar.gz" -o "$TMP/jarvis.tar.gz"
fi
mkdir "$TMP/source"
tar -xzf "$TMP/jarvis.tar.gz" --strip-components=1 -C "$TMP/source"
if [[ -d "$INSTALL_DIR" ]]; then
  say "Preserving existing configuration (Python environments are recreated at the new path)"
  [[ ! -f "$INSTALL_DIR/config.yaml" ]] || cp -p "$INSTALL_DIR/config.yaml" "$TMP/source/config.yaml"
  [[ ! -d "$INSTALL_DIR/.venv" ]] || cp -a "$INSTALL_DIR/.venv" "$TMP/source/.venv"
fi
mkdir -p "$(dirname "$INSTALL_DIR")"
OLD_DIR="$INSTALL_DIR.previous"
rm -rf "$OLD_DIR"
HAD_OLD=0
if [[ -d "$INSTALL_DIR" ]]; then mv "$INSTALL_DIR" "$OLD_DIR"; HAD_OLD=1; fi
mv "$TMP/source" "$INSTALL_DIR"
chmod +x "$INSTALL_DIR/run.sh" "$INSTALL_DIR/setup.sh" "$INSTALL_DIR/launch-desktop.sh"
say "Installing dependencies and Piper voice"
if ! "$INSTALL_DIR/setup.sh"; then
  echo "Installation failed; restoring the previous Jarvis installation." >&2
  rm -rf "$INSTALL_DIR"
  if [[ "$HAD_OLD" == 1 ]]; then mv "$OLD_DIR" "$INSTALL_DIR"; fi
  exit 1
fi
# Copy the canonical JARVIS icon shipped in the repository.
BRAND_ICON="$INSTALL_DIR/jarvis-icon.svg"
if [[ ! -f "$INSTALL_DIR/docs/jarvis-icon.svg" ]]; then
  echo "The repository JARVIS icon is missing: docs/jarvis-icon.svg" >&2
  exit 1
fi
install -m 644 "$INSTALL_DIR/docs/jarvis-icon.svg" "$BRAND_ICON"
rm -rf "$OLD_DIR"
if [[ "$(uname -s)" == Linux ]]; then
  APP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
  ICON_PATH="$BRAND_ICON"
  if command -v xdg-user-dir >/dev/null 2>&1; then
    DESKTOP_DIR="$(xdg-user-dir DESKTOP 2>/dev/null || true)"
  else
    DESKTOP_DIR=""
  fi
  DESKTOP_DIR="${DESKTOP_DIR:-$HOME/Desktop}"
  mkdir -p "$APP_DIR" "$DESKTOP_DIR"
  cat > "$APP_DIR/jarvis.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Jarvis
Comment=Voice assistant
Exec=$INSTALL_DIR/launch-desktop.sh
Path=$INSTALL_DIR
Icon=$ICON_PATH
Terminal=false
StartupNotify=true
DBusActivatable=false
Categories=Utility;AudioVideo;
DESKTOP
  chmod 644 "$APP_DIR/jarvis.desktop"
  install -m 755 "$APP_DIR/jarvis.desktop" "$DESKTOP_DIR/Jarvis.desktop"
  if command -v gio >/dev/null 2>&1; then
    gio set "$DESKTOP_DIR/Jarvis.desktop" metadata::trusted true >/dev/null 2>&1 || true
  fi
  if command -v desktop-file-validate >/dev/null 2>&1; then
    desktop-file-validate "$APP_DIR/jarvis.desktop"
  fi
  if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APP_DIR"
  fi
else
  APP="$HOME/Applications/Jarvis.app"
  mkdir -p "$APP/Contents/MacOS"
  printf '#!/bin/bash\nexec "%s/run.sh"\n' "$INSTALL_DIR" > "$APP/Contents/MacOS/Jarvis"
  chmod +x "$APP/Contents/MacOS/Jarvis"
  cat > "$APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict><key>CFBundleName</key><string>Jarvis</string><key>CFBundleIdentifier</key><string>com.artemindustries.jarvis</string><key>CFBundleExecutable</key><string>Jarvis</string><key>CFBundlePackageType</key><string>APPL</string></dict></plist>
PLIST
fi
say "Jarvis installed in $INSTALL_DIR"
echo "Use the Jarvis desktop shortcut or run: $INSTALL_DIR/run.sh"
