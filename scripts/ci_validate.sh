#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
REPORT="$ROOT/ci-report.txt"
: > "$REPORT"
pass() { printf '[PASS] %s\n' "$1" | tee -a "$REPORT"; }
fail() { printf '[FAIL] %s\n' "$1" | tee -a "$REPORT" >&2; exit 1; }

required=(install.sh install.ps1 run.sh run.ps1 setup.sh buddy.py jarvis_ui.py brain.py plugin_runtime.py weather.py eyes.py agent_tools.py platform_adapter.py todo_manager.py desktop/jarvis_remote_api.py config.yaml ui/qml/Desktop.qml ui/qml/Mobile.qml)
for file in "${required[@]}"; do
  [[ -f "$file" ]] || fail "Missing project file: $file"
done
pass 'Desktop project source tree'

bash -n install.sh setup.sh run.sh || fail 'Shell installer/launcher syntax'
pass 'Shell installer and launcher syntax'

python -m py_compile buddy.py jarvis_ui.py brain.py plugin_runtime.py weather.py eyes.py agent_tools.py platform_adapter.py todo_manager.py desktop/jarvis_remote_api.py || fail 'Python syntax'
pass 'Python syntax'

if [[ -d tests ]]; then
  python -m unittest discover -s tests -p 'test_*.py' -v 2>&1 | tee -a "$REPORT" || fail 'Unit tests'
  pass 'Unit tests'
else
  printf '[WARN] tests/ directory not found; no unit tests discovered\n' | tee -a "$REPORT"
fi

export QT_QPA_PLATFORM=offscreen
for variant in desktop mobile; do
  python buddy.py --config config.yaml --demo --check-qml --ui "$variant" 2>&1 | tee -a "$REPORT" \
    || fail "QML load: $variant"
  pass "QML load: $variant"
done

python - <<'PY' | tee -a "$REPORT"
from platform_adapter import PLATFORM
print(f"Platform adapter: {PLATFORM.system}")
print("Capabilities:", PLATFORM.capabilities())
PY
pass 'Platform adapter import'

echo 'CI_VALIDATION=PASS' | tee -a "$REPORT"
