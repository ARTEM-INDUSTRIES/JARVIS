#!/usr/bin/env bash
# Install Jarvis runtime dependencies and validate the Linux audio stack.
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"
say() { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }
fail() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

PYTHON="${PYTHON:-python3}"
command -v "$PYTHON" >/dev/null 2>&1 || fail "Python 3.11 is required (python3 was not found)."
PY_VERSION="$("$PYTHON" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
"$PYTHON" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' \
  || fail "Unsupported Python $PY_VERSION. JARVIS requires Python 3.11 or newer. Install a newer Python alongside your system Python; do not downgrade or replace the system Python."
command -v curl >/dev/null 2>&1 || fail "curl is required."
command -v awk >/dev/null 2>&1 || fail "awk is required."

# PortAudio is a native system dependency on Linux. Check/install it before
# creating the venv so the Python binding can load the system library.
if [[ "$(uname -s)" == Linux ]]; then
  say "Checking system audio dependencies"
  if command -v pacman >/dev/null 2>&1; then
    if ! pacman -Q portaudio >/dev/null 2>&1; then sudo pacman -S --needed --noconfirm portaudio; fi
  elif command -v apt-get >/dev/null 2>&1; then
    if ! dpkg-query -W -f='${Status}' libportaudio2 2>/dev/null | grep -q 'install ok installed'; then
      sudo apt-get update
      sudo apt-get install -y libportaudio2
    fi
  elif command -v dnf >/dev/null 2>&1; then
    if ! rpm -q portaudio >/dev/null 2>&1; then sudo dnf install -y portaudio; fi
  else
    echo "WARNING: install PortAudio with your distribution package manager before using audio." >&2
  fi
fi

say "Creating/updating Python virtual environment (Python $PY_VERSION)"
if [[ -x .venv/bin/python ]]; then
  VENV_PY="$("$ROOT/.venv/bin/python" -c 'import sys; print(sys.executable)')"
  if [[ "$VENV_PY" != "$ROOT/.venv/"* ]]; then
    echo "Recreating relocated virtual environment."
    rm -rf .venv
  fi
fi
"$PYTHON" -m venv .venv || fail "Could not create .venv. On Debian/Ubuntu install python3-venv."
. .venv/bin/activate
python -m pip install --upgrade pip
say "Installing Jarvis dependencies"
python -m pip install -r requirements.txt
say "Installing openWakeWord"
if ! python -m pip install "openwakeword>=0.6"; then
  python -m pip install --no-deps "openwakeword>=0.6"
  python -m pip install tqdm scipy scikit-learn
fi
python -c "import openwakeword.utils as u; u.download_models()"

say "Downloading Russian and English Piper voices"
VOICE_DIR="$ROOT/voices"
mkdir -p "$VOICE_DIR"
RU_BASE="https://huggingface.co/rhasspy/piper-voices/resolve/main/ru/ru_RU/ruslan/medium"
EN_BASE="https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium"
curl -fL --retry 3 "$RU_BASE/ru_RU-ruslan-medium.onnx" -o "$VOICE_DIR/ru_RU-ruslan-medium.onnx"
curl -fL --retry 3 "$RU_BASE/ru_RU-ruslan-medium.onnx.json" -o "$VOICE_DIR/ru_RU-ruslan-medium.onnx.json"
curl -fL --retry 3 "$EN_BASE/en_US-lessac-medium.onnx" -o "$VOICE_DIR/en_US-lessac-medium.onnx"
curl -fL --retry 3 "$EN_BASE/en_US-lessac-medium.onnx.json" -o "$VOICE_DIR/en_US-lessac-medium.onnx.json"

say "Validating Python audio backend"
python - <<'PY'
import sys
try:
    import sounddevice as sd
    print("PortAudio:", sd.get_portaudio_version())
    devices = sd.query_devices()
    inputs = [(i, d) for i, d in enumerate(devices) if d.get("max_input_channels", 0) > 0]
    outputs = [(i, d) for i, d in enumerate(devices) if d.get("max_output_channels", 0) > 0]
    print(f"Detected audio devices: {len(devices)} total, {len(inputs)} input, {len(outputs)} output")
    for i, d in inputs:
        print(f"  INPUT  {i}: {d['name']} ({d['default_samplerate']} Hz)")
    for i, d in outputs:
        print(f"  OUTPUT {i}: {d['name']} ({d['default_samplerate']} Hz)")
    if not inputs:
        print("WARNING: no microphone is visible to PortAudio. Check PipeWire/PulseAudio permissions/session.", file=sys.stderr)
    if not outputs:
        print("WARNING: no speaker is visible to PortAudio. TTS playback will not work.", file=sys.stderr)
except Exception as exc:
    print(f"ERROR: sounddevice/PortAudio check failed: {exc}", file=sys.stderr)
    sys.exit(1)
PY

say "Checking Ollama"
MODEL="$(python -c "import yaml; print(yaml.safe_load(open('config.yaml', encoding='utf-8'))['llm']['model'])")"
if command -v ollama >/dev/null 2>&1; then
  if ! ollama list 2>/dev/null | awk 'NR>1 {print $1}' | grep -Fxq "$MODEL"; then
    echo "Ollama model $MODEL is not downloaded. Jarvis will report this at startup."
    echo "To download it: ollama pull $MODEL"
  fi
else
  echo "Ollama is not installed. Install it from https://ollama.com; Jarvis cannot run its local LLM without it."
fi

say "Validating Piper voice"
python - <<'PY'
from pathlib import Path
from piper import PiperVoice
voices = [
    Path("voices/ru_RU-ruslan-medium.onnx"),
    Path("voices/en_US-lessac-medium.onnx"),
]
for voice in voices:
    if not voice.is_file():
        raise SystemExit(f"Missing Piper voice: {voice}")
    PiperVoice.load(str(voice))
    print(f"Piper voice OK: {voice}")
PY
chmod +x "$ROOT/run.sh"
say "Dependencies and voice are ready."
