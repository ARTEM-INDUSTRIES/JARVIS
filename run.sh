#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PY="$ROOT/.venv/bin/python"
if [[ ! -x "$PY" ]]; then
  echo "Jarvis is not installed. Run install.sh first." >&2
  exit 2
fi
cd "$ROOT"
exec "$PY" "$ROOT/buddy.py" "$@"
