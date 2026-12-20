#!/usr/bin/env bash
# Desktop entry point: preserve the graphical session, but never hide startup errors.
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/jarvis"
LOG="$STATE_DIR/desktop-launch.log"
mkdir -p "$STATE_DIR"
chmod 700 "$STATE_DIR" 2>/dev/null || true
umask 077

# GUI launchers may inherit a shorter PATH than an interactive shell.
export PATH="$HOME/.local/bin:$HOME/.ollama/bin:/usr/local/bin:/usr/bin:/bin:$PATH"

{
  printf '\n===== Jarvis launch: %s =====\n' "$(date --iso-8601=seconds 2>/dev/null || date)"
  printf 'Install: %s\n' "$ROOT"
  printf 'Desktop: %s\n' "${XDG_CURRENT_DESKTOP:-unknown}"
  printf 'Audio session: %s\n' "${XDG_SESSION_TYPE:-unknown}"
} >> "$LOG"

set +e
"$ROOT/run.sh" --verbose >> "$LOG" 2>&1
STATUS=$?
set -e

if (( STATUS != 0 )); then
  MESSAGE="Jarvis завершился с ошибкой (код $STATUS). Лог: $LOG"
  if command -v notify-send >/dev/null 2>&1; then
    notify-send --urgency=critical "Jarvis: ошибка запуска" "$MESSAGE" || true
  fi
  if command -v zenity >/dev/null 2>&1; then
    zenity --error --title="Jarvis: ошибка запуска" --text="$MESSAGE" 2>/dev/null || true
  fi
fi
exit "$STATUS"
