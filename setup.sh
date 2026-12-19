#!/usr/bin/env bash
# Install Jarvis runtime dependencies and the configured Piper voice.
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"
say() { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }
PYTHON="${PYTHON:-python3}"
command -v "$PYTHON" >/dev/null 2>&1 || { echo "Python 3 is required." >&2; exit 2; }
say "Creating/updating Python virtual environment"
"$PYTHON" -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
say "Installing Jarvis dependencies (including Piper TTS)"
python -m pip install -r requirements.txt
say "Installing openWakeWord"
if ! python -m pip install "openwakeword>=0.6" 2>/dev/null; then
  python -m pip install --no-deps "openwakeword>=0.6"
  python -m pip install tqdm scipy scikit-learn
fi
python -c "import openwakeword.utils as u; u.download_models()"
say "Downloading Russian Piper voice"
VOICE_DIR="$ROOT/voices"
mkdir -p "$VOICE_DIR"
BASE="https://huggingface.co/rhasspy/piper-voices/resolve/main/ru/ru_RU/ruslan/medium"
curl -fL --retry 3 "$BASE/ru_RU-ruslan-medium.onnx" -o "$VOICE_DIR/ru_RU-ruslan-medium.onnx"
curl -fL --retry 3 "$BASE/ru_RU-ruslan-medium.onnx.json" -o "$VOICE_DIR/ru_RU-ruslan-medium.onnx.json"
say "Checking native PortAudio library"
if ! python -c "import sounddevice" 2>/dev/null; then
  case "$(uname -s)" in
    Linux)
      if command -v pacman >/dev/null 2>&1; then
        sudo pacman -S --needed portaudio
      elif command -v apt-get >/dev/null 2>&1; then
        sudo apt-get update
        sudo apt-get install -y libportaudio2
      elif command -v dnf >/dev/null 2>&1; then
        sudo dnf install -y portaudio
      else
        echo "Install the PortAudio system library using your distribution's package manager." >&2
        exit 1
      fi
      ;;
    Darwin)
      if command -v brew >/dev/null 2>&1; then brew install portaudio; else echo "Install Homebrew and run: brew install portaudio" >&2; exit 1; fi
      ;;
  esac
  python -c "import sounddevice" || { echo "PortAudio is still unavailable." >&2; exit 1; }
fi
say "Checking Ollama"
MODEL=$(python -c "import yaml; print(yaml.safe_load(open('config.yaml', encoding='utf-8'))['llm']['model'])")
if command -v ollama >/dev/null 2>&1; then
  if ! ollama list 2>/dev/null | awk '{print $1}' | grep -qx "$MODEL"; then
    echo "Pulling Ollama model $MODEL"
    ollama pull "$MODEL" || echo "Ollama model download skipped; ensure Ollama is running and pull it later."
  fi
else
  echo "Ollama is not installed. Install it from https://ollama.com and pull: $MODEL"
fi
chmod +x "$ROOT/run.sh"
say "Dependencies and Piper voice are ready."
