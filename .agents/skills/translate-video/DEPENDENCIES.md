# Dependencies

Install everything with `bash scripts/install.sh`.

| Component | Purpose |
|-----------|---------|
| **FFmpeg** with libass, libfribidi, libharfbuzz | Audio decode, RTL subtitle rendering, MP4 encode |
| **Noto Sans Hebrew** (`fonts-noto-core`) | Subtitle font (Hebrew + Latin; Arabic via Noto Sans Arabic) |
| **Python 3.9+** | All pipeline scripts |
| **faster-whisper** | Local multilingual speech recognition (CTranslate2) |
| Whisper model `large-v3-turbo` / `large-v3` | Multilingual (100 languages). Never `.en` models |
| **sherpa-onnx** + pyannote-segmentation-3.0 + WeSpeaker ResNet34 | Offline speaker diarization (models auto-download from GitHub releases) |

## Network hosts needed on first run
- `huggingface.co` and its CDN (`us.aws.cdn.hf.co`, `cas-bridge.xethub.hf.co`) for Whisper models
- `github.com` / `objects.githubusercontent.com` for diarization models
- PyPI and apt/Homebrew for packages

## No API keys
Transcription and diarization run locally. Translation and refinement are done by Claude.

## Model choice (`--model auto`)
| Hardware | Model | Speed (approx.) |
|----------|-------|-----------------|
| NVIDIA GPU | large-v3 (float16) | ~20-50x real time |
| CPU, ≥ 7 GB RAM | large-v3-turbo (int8) | ~1x real time on 4 cores |
| CPU, 3–7 GB RAM | medium (int8) | ~1.5x real time |
| CPU, < 3 GB RAM | small (int8) | ~4x real time |
