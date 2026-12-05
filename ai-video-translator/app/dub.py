"""
dub.py — Hebrew dubbing, fully offline.

1. Separate the original soundtrack into voice + background (UVR-MDX via sherpa-onnx).
2. Speak each Hebrew subtitle with Piper TTS (he_IL saspeech, Hebrew phonemizer built in).
   Each source speaker gets its own voice preset (pitch / speed), so characters stay distinct.
3. Fit every line into its time slot (speed up to 1.45x, never earlier than the cue start).
4. Mix: background (ducked a further 8 dB under speech to hide voice bleed) + Hebrew voices.
"""
import json, os, subprocess, sys, wave, urllib.request
import numpy as np

SR = 44100
UVR_URL = 'https://github.com/k2-fsa/sherpa-onnx/releases/download/source-separation-models/UVR_MDXNET_Main.onnx'
PIPER_REPO, PIPER_FILE = 'rhasspy/piper-voices', 'he/he_IL/saspeech/medium/he_IL-saspeech-medium.onnx'

# voice presets: name -> (pitch factor, speed factor). Pitch is shifted with formants preserved.
VOICES = {
    'woman':      (1.22, 1.00),
    'man':        (0.90, 1.00),
    'girl':       (1.38, 1.05),
    'boy':        (1.12, 1.05),
    'deep':       (0.78, 0.95),
    'tiny':       (1.60, 1.12),   # kwami-like
    'narrator':   (1.00, 0.97),
}
DEFAULT_CYCLE = ['woman', 'man', 'girl', 'boy', 'deep', 'tiny', 'narrator']


def models_dir():
    d = os.path.join(os.environ.get('DATA_DIR', 'data'), 'models'); os.makedirs(d, exist_ok=True)
    return d


def ensure_models():
    uvr = os.path.join(models_dir(), 'UVR_MDXNET_Main.onnx')
    if not os.path.exists(uvr):
        urllib.request.urlretrieve(UVR_URL, uvr + '.part'); os.rename(uvr + '.part', uvr)
    from huggingface_hub import hf_hub_download
    voice = hf_hub_download(PIPER_REPO, PIPER_FILE)
    hf_hub_download(PIPER_REPO, PIPER_FILE + '.json')
    return uvr, voice


def read_audio(path, sr=SR, ch=2):
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-i', path, '-vn', '-ac', str(ch), '-ar', str(sr),
                          '-f', 'f32le', '-'], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, ch).T.copy()


def write_wav(path, x, sr=SR):
    x = np.clip(x, -1, 1)
    if x.ndim == 1:
        x = x[None]
    with wave.open(path, 'wb') as w:
        w.setnchannels(x.shape[0]); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((x.T * 32767).astype(np.int16).tobytes())


def separate(video, out_dir, progress=None):
    """Returns path of background (no-vocals) wav, cached."""
    bg = os.path.join(out_dir, 'background.wav')
    vo = os.path.join(out_dir, 'vocals.wav')
    if os.path.exists(bg) and os.path.exists(vo):
        return bg
    import sherpa_onnx as so
    uvr, _ = ensure_models()
    sep = so.OfflineSourceSeparation(so.OfflineSourceSeparationConfig(model=so.OfflineSourceSeparationModelConfig(
        uvr=so.OfflineSourceSeparationUvrModelConfig(model=uvr), num_threads=os.cpu_count())))
    x = read_audio(video)
    chunk = 60 * SR
    parts, vparts = [], []
    for i in range(0, x.shape[1], chunk):                   # 60 s chunks keep memory flat for long episodes
        out = sep.process(SR, np.ascontiguousarray(x[:, i:i + chunk]))
        stems = [np.array(s.data) for s in out.stems]
        rms = [float(np.sqrt((s ** 2).mean())) for s in stems]
        # the instrumental is the stem that is NOT the vocals; vocals stem is index 0 for UVR-MDX Main
        parts.append(stems[1] if len(stems) > 1 else x[:, i:i + chunk] - stems[0])
        vparts.append(stems[0])
        if progress:
            progress(min(1.0, (i + chunk) / x.shape[1]))
    write_wav(vo + '.part.wav', np.concatenate(vparts, axis=1)); os.rename(vo + '.part.wav', vo)
    write_wav(bg + '.part.wav', np.concatenate(parts, axis=1)); os.rename(bg + '.part.wav', bg)
    return bg


def separate_isolated(video, out_dir, progress=None):
    """Run separate() in a child process: the UVR model needs ~7 GB while it runs, and a separate
    process gives all of it back to the system when it exits (the web server stays small)."""
    bg = os.path.join(out_dir, 'background.wav')
    if os.path.exists(bg) and os.path.exists(os.path.join(out_dir, 'vocals.wav')):
        return bg
    code = ('import sys, dub; dub.separate(sys.argv[1], sys.argv[2], '
            'lambda f: print("P", round(f, 3), flush=True))')
    proc = subprocess.Popen([sys.executable, '-c', code, video, out_dir], cwd=os.path.dirname(os.path.abspath(__file__)),
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    for line in proc.stdout:
        if line.startswith('P ') and progress:
            progress(float(line.split()[1]))
    err = proc.stderr.read()
    if proc.wait() != 0 or not os.path.exists(bg):
        raise RuntimeError('הפרדת קול נכשלה' + (' (חסר זיכרון: צריך כ-8GB פנויים)' if proc.returncode in (-9, 137) else '') +
                           ': ' + err.strip()[-400:])
    return bg


_VOICE = None


def tts(text, preset):
    """Hebrew speech for one line → mono float32 at SR."""
    global _VOICE
    from piper import PiperVoice
    if _VOICE is None:
        _VOICE = PiperVoice.load(ensure_models()[1])
    chunks = list(_VOICE.synthesize(text))
    if not chunks:
        return np.zeros(0, np.float32)
    sr0 = chunks[0].sample_rate
    pcm = b''.join(c.audio_int16_bytes for c in chunks)
    pitch, speed = VOICES.get(preset, (1.0, 1.0))
    af = f'rubberband=pitch={pitch}:tempo={speed}:formant=preserved,' if (pitch, speed) != (1.0, 1.0) else ''
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-f', 's16le', '-ar', str(sr0), '-ac', '1', '-i', '-',
                          '-af', af + f'aresample={SR}', '-f', 'f32le', '-ac', '1', '-'],
                         input=pcm, capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32)


# ---------------------------------------------------------------- voice cloning (optional)
PIPER_F0 = 141.0                     # median pitch of the Piper Hebrew voice


def clone_python():
    """The Python that has chatterbox-tts installed (VC_PYTHON), or None when cloning is not installed."""
    for py in (os.environ.get('VC_PYTHON'), sys.executable):
        if py and os.path.exists(py) and subprocess.run([py, '-c', 'import chatterbox.vc'],
                                                        capture_output=True).returncode == 0:
            return py
    return None


def median_f0(x, sr=SR):
    """Rough median pitch (autocorrelation) of voiced frames; None if nothing voiced."""
    y = x[::max(1, sr // 16000)].astype(np.float64); fs = sr / max(1, sr // 16000)
    n, hop, out = int(0.04 * fs), int(0.02 * fs), []
    lo, hi = int(fs / 500), int(fs / 70)
    for i in range(0, len(y) - n, hop):
        fr = y[i:i + n] - y[i:i + n].mean()
        if np.sqrt((fr ** 2).mean()) < 0.02:
            continue
        ac = np.correlate(fr, fr, 'full')[n - 1:]
        k = lo + int(np.argmax(ac[lo:hi]))
        if ac[k] > 0.4 * ac[0]:
            out.append(fs / k)
    return float(np.median(out)) if len(out) > 10 else None


def build_references(cues, vocals, out_dir, max_sec=14.0):
    """One clean voice sample per speaker, cut from the separated vocals: their longest lines that do not
    overlap anyone else. Returns {speaker: (ref_wav_path, median_f0)}."""
    refs = {}
    for spk in sorted({c['speaker'] for c in cues}):
        mine = [c for c in cues if c['speaker'] == spk and c['end'] - c['start'] >= 1.0]
        clean = [c for c in mine if not any(o['speaker'] != spk and o['start'] < c['end'] and o['end'] > c['start']
                                            for o in cues)]
        pieces, tot = [], 0.0
        for c in sorted(clean or mine, key=lambda c: -(c['end'] - c['start'])):
            seg = vocals[int(c['start'] * SR):int(c['end'] * SR)]
            if len(seg) < SR * 0.8:
                continue
            pieces += [seg, np.zeros(int(0.2 * SR), np.float32)]; tot += len(seg) / SR
            if tot >= max_sec:
                break
        if not pieces:
            continue
        ref = np.concatenate(pieces)
        ref = ref / (np.abs(ref).max() or 1) * 0.9
        path = os.path.join(out_dir, f'ref_{spk}.wav'); write_wav(path, ref)
        refs[spk] = (path, median_f0(ref))
    return refs


def clone_lines(cues, he, vocals, out_dir, py, progress=None):
    """Hebrew line → Piper speech pitched to the character → Chatterbox VC with the character's own voice.
    Returns {cue_id: mono float32 at SR}."""
    d = os.path.join(out_dir, 'clone'); os.makedirs(d, exist_ok=True)
    refs = build_references(cues, vocals, d)
    jobs = []
    for c in cues:
        text = (he.get(c['id']) or '').strip()
        if not text or c['speaker'] not in refs:
            continue
        import hashlib                                    # text in the name: an edited line is spoken again
        h = hashlib.md5((text + '|' + refs[c['speaker']][0]).encode()).hexdigest()[:8]
        src = os.path.join(d, f"in_{c['id']}_{h}.wav"); out = os.path.join(d, f"out_{c['id']}_{h}.wav")
        if not os.path.exists(src) and not os.path.exists(out):
            f0 = refs[c['speaker']][1]
            pitch = min(1.9, max(0.75, (f0 or PIPER_F0) / PIPER_F0))
            VOICES['_clone'] = (pitch, 1.0)
            write_wav(src, tts(text, '_clone'))
        jobs.append({'in': src, 'ref': refs[c['speaker']][0], 'out': out, 'id': c['id']})
    jobs.sort(key=lambda j: j['ref'])                       # group by speaker: one embedding per speaker
    jf = os.path.join(d, 'jobs.json'); json.dump(jobs, open(jf, 'w'))
    worker = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'engine', 'vc_worker.py')
    proc = subprocess.Popen([py, worker, jf], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    for line in proc.stdout:
        if line.startswith('P ') and progress:
            progress(float(line.split()[1]))
    err = proc.stderr.read()
    if proc.wait() != 0:
        raise RuntimeError('שיבוט קול נכשל: ' + err.strip()[-400:])
    return {j['id']: read_audio(j['out'], ch=1)[0] for j in jobs if os.path.exists(j['out'])}


def fit(x, slot):
    """Speed a line up (max 1.45x) so it fits its slot."""
    dur = len(x) / SR
    if dur <= slot or slot <= 0.2:
        return x
    tempo = min(1.45, dur / slot)
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-f', 'f32le', '-ar', str(SR), '-ac', '1', '-i', '-',
                          '-af', f'rubberband=tempo={tempo:.3f}', '-f', 'f32le', '-'],
                         input=x.astype(np.float32).tobytes(), capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32)


def dub(video, cues, he, speaker_voices, out_dir, progress=None, clone=False):
    """cues: [{id,start,end,speaker}] ; he: {id: text}. Returns path to dubbed audio (m4a).
    clone=True: every character speaks Hebrew in their own original voice (needs chatterbox-tts)."""
    os.makedirs(out_dir, exist_ok=True)
    py = clone_python() if clone else None
    if clone and not py:
        raise RuntimeError('שיבוט קולות לא מותקן (pip install chatterbox-tts, ראו README)')
    share = 0.35 if py else 0.5
    bg_path = separate_isolated(video, out_dir, (lambda p: progress(share * p)) if progress else None)
    bg = read_audio(bg_path)
    cloned = {}
    if py:
        vocals = read_audio(os.path.join(out_dir, 'vocals.wav'), ch=1)[0]
        cloned = clone_lines(cues, he, vocals, out_dir, py, (lambda p: progress(share + 0.55 * p)) if progress else None)
        del vocals
    n = bg.shape[1]
    voice = np.zeros(n, np.float32)
    duck = np.ones(n, np.float32)
    speakers = sorted({c['speaker'] for c in cues})
    auto = {s: DEFAULT_CYCLE[i % len(DEFAULT_CYCLE)] for i, s in enumerate(speakers)}
    for k, c in enumerate(cues):
        text = (he.get(c['id']) or '').strip()
        if not text:
            continue
        nxt = cues[k + 1]['start'] if k + 1 < len(cues) else c['end'] + 1.0
        slot = max(c['end'], min(nxt - 0.05, c['end'] + 0.6)) - c['start']
        x = cloned.get(c['id'])
        if x is None:
            x = tts(text, speaker_voices.get(c['speaker']) or auto[c['speaker']])
        x = fit(x, slot)
        i = int(c['start'] * SR); j = min(n, i + len(x))
        voice[i:j] += x[:j - i] * 0.95
        a, b = max(0, i - int(0.15 * SR)), min(n, j + int(0.25 * SR))
        duck[a:b] = 0.4                                       # extra -8 dB on the background under speech
        if progress:
            progress((0.9 if py else 0.5) + (0.1 if py else 0.5) * (k + 1) / len(cues))
    # smooth the ducking envelope (50 ms) so it does not click
    w = int(0.05 * SR); kern = np.ones(w) / w
    duck = np.convolve(duck, kern, mode='same').astype(np.float32)
    mix = bg * duck[None] + voice[None] * 1.0
    peak = np.abs(mix).max() or 1
    if peak > 0.98:
        mix *= 0.98 / peak
    wav = os.path.join(out_dir, 'dub_he.wav'); write_wav(wav, mix)
    m4a = os.path.join(out_dir, 'dub_he.m4a')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', wav, '-c:a', 'aac', '-b:a', '192k', m4a], check=True)
    os.remove(wav)
    json.dump(dict(auto_voices=auto, overrides=speaker_voices), open(os.path.join(out_dir, 'dub_voices.json'), 'w'))
    return m4a
