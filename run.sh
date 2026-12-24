#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PY="$ROOT/.venv/bin/python"
if [[ ! -x "$PY" ]]; then
  echo "Jarvis Python environment is missing. Run: $ROOT/setup.sh" >&2
  exit 2
fi
if ! "$PY" -c "import PySide6, sounddevice, numpy, yaml, requests" >/dev/null 2>&1; then
  echo "Jarvis dependencies are incomplete or the virtual environment is stale. Run: $ROOT/setup.sh" >&2
  exit 2
fi
cd "$ROOT"
exec "$PY" "$ROOT/buddy.py" "$@"
