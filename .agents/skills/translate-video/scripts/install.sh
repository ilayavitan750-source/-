#!/usr/bin/env bash
# install.sh — install everything translate-video needs (Linux / macOS).
#   FFmpeg (with libass + fribidi), Hebrew/Arabic fonts, faster-whisper (multilingual),
#   sherpa-onnx (speaker diarization), and pre-downloads the Whisper model.
# Usage: bash install.sh [model]     model: auto (default) | large-v3 | large-v3-turbo | medium | small
set -euo pipefail
MODEL="${1:-auto}"
HERE="$(cd "$(dirname "$0")" && pwd)"

if ! command -v ffmpeg >/dev/null; then
  if command -v apt-get >/dev/null; then sudo_=""; [ "$(id -u)" = 0 ] || sudo_=sudo
    $sudo_ apt-get update -q && $sudo_ apt-get install -y -q ffmpeg
  elif command -v brew >/dev/null; then brew install ffmpeg
  else echo "Install FFmpeg manually"; exit 1; fi
fi
ffmpeg -hide_banner -filters 2>/dev/null | grep -q " ass " || { echo "FFmpeg lacks libass"; exit 1; }

# Fonts with Hebrew/Arabic glyphs
if command -v apt-get >/dev/null && ! fc-list 2>/dev/null | grep -q "Noto Sans Hebrew"; then
  sudo_=""; [ "$(id -u)" = 0 ] || sudo_=sudo
  $sudo_ apt-get install -y -q fonts-noto-core >/dev/null || true
elif command -v brew >/dev/null && ! fc-list 2>/dev/null | grep -q "Noto Sans Hebrew"; then
  brew install --cask font-noto-sans-hebrew || true
fi

python3 -m pip install -q --upgrade faster-whisper sherpa-onnx numpy

# Pre-download the chosen multilingual model (+ diarization models on first run)
HERE="$HERE" python3 - "$MODEL" <<'EOF'
import os, sys
sys.path.insert(0, os.environ['HERE'])
import transcribe as T
name, device, compute = T.pick_model(sys.argv[1])
from faster_whisper import WhisperModel
m = WhisperModel(name, device=device, compute_type=compute)
assert m.model.is_multilingual, 'not a multilingual model'
print(f'model {name}: multilingual, {len(m.supported_languages)} languages')
T.ensure_diar_models(); print('diarization models ready')
EOF
echo "translate-video: install OK"
