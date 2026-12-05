"""Download all open-source models once (≈7 GB). Safe to re-run: skips what is already there."""
import os, sys, urllib.request
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'app'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'app', 'engine'))
from huggingface_hub import snapshot_download
import mt, dub, transcribe
name, device, compute = transcribe.pick_model('auto')
from faster_whisper import WhisperModel
WhisperModel(name, device=device, compute_type=compute); print('whisper:', name)
snapshot_download(mt.NLLB_REPOS[mt.default_nllb()]); print('translation:', mt.default_nllb())
dub.ensure_models(); print('dubbing: UVR + Piper Hebrew')
transcribe.ensure_diar_models(); print('speaker diarization models')
