#!/usr/bin/env python3
"""
transcribe.py — Multilingual local transcription for translate-video.

faster-whisper (multilingual Whisper, never an English-only `.en` model) with:
  * automatic spoken-language detection, voted over several windows across the
    whole file (not just the first 30 s, which in films is often music)
  * word-level timestamps
  * a coverage pass: every stretch the VAD marks as speech that came back with
    no words is transcribed again without VAD, so nothing is skipped
  * optional speaker diarization (sherpa-onnx, offline) → speaker label per word
  * checkpointing, so a long film can resume after an interruption

Usage:
  python3 transcribe.py VIDEO_OR_AUDIO [--model auto|large-v3|large-v3-turbo|medium|small]
                        [--language auto|es|fr|...] [--speakers auto|0|N]
                        [--prompt "Names: Lucía, Martín"] [--outdir DIR]

Outputs (next to the input unless --outdir):
  {base}.srt               original-language SRT (with [SPEAKER] tags if diarized)
  {base}.md                readable transcript grouped by speaker turn
  {base}_transcript.json   {language, words:[{word,start,end,speaker}], segments:[...]}
"""
import argparse, json, os, subprocess, sys, time, math, urllib.request, tarfile

import numpy as np

SR = 16000
CACHE = os.path.expanduser(os.environ.get('TRANSLATE_VIDEO_CACHE', '~/.cache/translate-video'))

DIAR_SEG_URL = ('https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-segmentation-models/'
                'sherpa-onnx-pyannote-segmentation-3-0.tar.bz2')
DIAR_EMB_URL = ('https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/'
                'wespeaker_en_voxceleb_resnet34_LM.onnx')


def log(*a):
    print('[transcribe]', *a, file=sys.stderr, flush=True)


# ---------------------------------------------------------------- hardware / model
def total_ram_gb():
    try:
        return os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES') / 1e9
    except Exception:
        return 8.0


def pick_model(requested):
    import ctranslate2
    gpu = ctranslate2.get_cuda_device_count() > 0
    ram = total_ram_gb()
    if requested != 'auto':
        name = requested
    elif gpu:
        name = 'large-v3'                       # best accuracy, fast on GPU
    elif ram >= 7:
        name = 'large-v3-turbo'                 # ~large-v3 accuracy, ~6-8x faster on CPU
    elif ram >= 3:
        name = 'medium'
    else:
        name = 'small'
    if name.endswith('.en') or name.startswith('distil-'):
        sys.exit(f'Model "{name}" is English-only. Use a multilingual model (large-v3, large-v3-turbo, medium, small).')
    device = 'cuda' if gpu else 'cpu'
    compute = 'float16' if gpu else 'int8'
    log(f'hardware: gpu={gpu} ram={ram:.1f}GB cpus={os.cpu_count()} → model={name} ({device}/{compute})')
    return name, device, compute


# ---------------------------------------------------------------- audio
def load_audio(path):
    """Decode any audio/video to 16 kHz mono float32 with ffmpeg."""
    cmd = ['ffmpeg', '-v', 'error', '-nostdin', '-i', path, '-vn', '-ac', '1', '-ar', str(SR),
           '-f', 's16le', '-acodec', 'pcm_s16le', '-']
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0


# ---------------------------------------------------------------- language detection
def detect_language(model, audio, speech):
    """Vote over up to 8 speech-rich 30 s windows spread through the file."""
    win = 30 * SR
    starts = []
    if speech:
        # choose windows starting at speech regions spread evenly through the file
        idx = np.linspace(0, len(speech) - 1, num=min(8, len(speech))).astype(int)
        starts = sorted({max(0, speech[i]['start'] - SR // 2) for i in idx})
    if not starts:
        starts = [0]
    scores = {}
    for s in starts:
        chunk = audio[s:s + win]
        if len(chunk) < SR:
            continue
        _, _, probs = model.detect_language(chunk)
        for lang, p in probs[:5]:
            scores[lang] = scores.get(lang, 0.0) + p
    n = max(1, len(starts))
    ranked = sorted(((l, v / n) for l, v in scores.items()), key=lambda x: -x[1])
    log('language votes:', ', '.join(f'{l}={p:.2f}' for l, p in ranked[:5]), f'({len(starts)} windows)')
    return ranked[0][0], ranked[0][1], ranked[:5]


# ---------------------------------------------------------------- transcription
def run_whisper(model, audio, offset, language, prompt, vad):
    from faster_whisper.vad import VadOptions
    kw = dict(language=language, task='transcribe', beam_size=5, word_timestamps=True,
              condition_on_previous_text=False,          # avoids repetition loops in long films
              initial_prompt=prompt or None,
              hallucination_silence_threshold=2.0,
              no_speech_threshold=0.6)
    if vad:
        kw.update(vad_filter=True, vad_parameters=VadOptions(
            threshold=0.35, min_silence_duration_ms=500, speech_pad_ms=400, min_speech_duration_ms=200))
    segments, _ = model.transcribe(audio, **kw)
    for seg in segments:
        words = [dict(word=w.word.strip(), raw=w.word, start=round(w.start + offset, 3), end=round(w.end + offset, 3),
                      prob=round(w.probability, 3)) for w in (seg.words or []) if w.word.strip()]
        if not words:
            continue
        yield dict(start=round(seg.start + offset, 3), end=round(seg.end + offset, 3),
                   text=seg.text.strip(), words=words)


def speech_chunks(speech, max_len=28.0, max_gap=1.5):
    """Group VAD regions into ≤ max_len-second chunks (for per-chunk language detection)."""
    chunks = []
    for r in speech:
        a, b = r['start'] / SR, r['end'] / SR
        if chunks and b - chunks[-1][0] <= max_len and a - chunks[-1][1] <= max_gap:
            chunks[-1][1] = b
        else:
            while b - a > max_len:                      # very long region: hard split
                chunks.append([a, a + max_len]); a += max_len
            chunks.append([a, b])
    return chunks


def run_mixed(model, audio, speech, resume_at, prompt, fallback):
    """Mixed-language film: detect the language of every speech chunk, transcribe it in that language."""
    prev = fallback
    for a, b in speech_chunks(speech):
        if b <= resume_at:
            continue
        a0, b0 = max(0.0, a - 0.2), min(len(audio) / SR, b + 0.3)
        clip = audio[int(a0 * SR):int(b0 * SR)]
        lang, p, _ = model.detect_language(clip)
        if p < 0.5:                                     # unsure (short line, noise) → keep previous language
            lang = prev
        prev = lang
        for seg in run_whisper(model, clip, a0, lang, prompt, vad=False):
            seg['lang'] = lang
            for w in seg['words']:
                w['lang'] = lang
            yield seg


def fill_gaps(model, audio, speech, segments, language, prompt):
    """Re-transcribe VAD speech regions that produced no words (no-skip guarantee)."""
    words = [w for s in segments for w in s['words']]
    starts = np.array([w['start'] for w in words]) if words else np.array([])
    ends = np.array([w['end'] for w in words]) if words else np.array([])
    added = []
    for r in speech:
        a, b = r['start'] / SR, r['end'] / SR
        if b - a < 1.0:
            continue
        covered = 0.0
        if len(starts):
            m = (ends > a) & (starts < b)
            covered = float(np.sum(np.minimum(ends[m], b) - np.maximum(starts[m], a)))
        if covered / (b - a) < 0.15:
            clip = audio[int(max(0, a - 0.3) * SR):int((b + 0.3) * SR)]
            new = list(run_whisper(model, clip, max(0, a - 0.3), language, prompt, vad=False))
            if new:
                log(f'  recovered speech at {fmt(a)}–{fmt(b)}: {" ".join(s["text"] for s in new)[:60]}')
                added += new
    if added:
        segments = sorted(segments + added, key=lambda s: s['start'])
    return segments, len(added)


# ---------------------------------------------------------------- diarization
def ensure_diar_models():
    d = os.path.join(CACHE, 'diarization'); os.makedirs(d, exist_ok=True)
    seg = os.path.join(d, 'sherpa-onnx-pyannote-segmentation-3-0', 'model.onnx')
    emb = os.path.join(d, os.path.basename(DIAR_EMB_URL))
    if not os.path.exists(seg):
        tb = os.path.join(d, 'seg.tar.bz2'); log('downloading segmentation model…')
        urllib.request.urlretrieve(DIAR_SEG_URL, tb)
        with tarfile.open(tb) as t:
            t.extractall(d, filter='data')
        os.remove(tb)
    if not os.path.exists(emb):
        log('downloading speaker-embedding model…'); urllib.request.urlretrieve(DIAR_EMB_URL, emb)
    return seg, emb


def diarize(audio, n_speakers, threshold=0.4):
    import sherpa_onnx as so
    seg, emb = ensure_diar_models()
    cfg = so.OfflineSpeakerDiarizationConfig(
        segmentation=so.OfflineSpeakerSegmentationModelConfig(
            pyannote=so.OfflineSpeakerSegmentationPyannoteModelConfig(model=seg), num_threads=os.cpu_count()),
        embedding=so.SpeakerEmbeddingExtractorConfig(model=emb, num_threads=os.cpu_count()),
        clustering=so.FastClusteringConfig(num_clusters=n_speakers if n_speakers > 0 else -1, threshold=threshold),
        min_duration_on=0.3, min_duration_off=0.5)
    sd = so.OfflineSpeakerDiarization(cfg)
    res = sd.process(audio).sort_by_start_time()
    turns = [(r.start, r.end, r.speaker) for r in res]
    # relabel in order of first appearance: SPEAKER_1, SPEAKER_2, …
    order = {}
    for _, _, s in turns:
        order.setdefault(s, len(order) + 1)
    return [(a, b, f'SPEAKER_{order[s]}') for a, b, s in turns]


def assign_speakers(words, turns):
    if not turns:
        return
    for w in words:
        best, best_ov = None, 0.0
        for a, b, s in turns:
            ov = min(b, w['end']) - max(a, w['start'])
            if ov > best_ov:
                best, best_ov = s, ov
        if best is None:  # nearest turn
            mid = (w['start'] + w['end']) / 2
            best = min(turns, key=lambda t: min(abs(t[0] - mid), abs(t[1] - mid)))[2]
        w['speaker'] = best
    # sentence-level smoothing: one speaker per sentence (majority by duration),
    # so a turn boundary never cuts a sentence in two ("Por | eso necesito…")
    sent = []
    def flush():
        if not sent:
            return
        dur = {}
        for x in sent:
            dur[x['speaker']] = dur.get(x['speaker'], 0) + (x['end'] - x['start'])
        top = max(dur, key=dur.get)
        for x in sent:
            x['speaker'] = top
        sent.clear()
    for i, w in enumerate(words):
        if sent and w['start'] - sent[-1]['end'] > 0.8:
            flush()
        sent.append(w)
        if w['word'][-1:] in '.?!…。？！':
            flush()
    flush()


# ---------------------------------------------------------------- outputs
def fmt(t, srt=False):
    ms = int(round(t * 1000)); h, ms = divmod(ms, 3600000); m, ms = divmod(ms, 60000); s, ms = divmod(ms, 1000)
    return f'{h:02d}:{m:02d}:{s:02d},{ms:03d}' if srt else f'{h:02d}:{m:02d}:{s:02d}'


def join_words(ws):
    """Join Whisper word tokens using their own leading spaces (handles j'ai, Aide-moi, CJK)."""
    return ''.join(w.get('raw', ' ' + w['word']) for w in ws).strip()


def write_outputs(base, info, segments, words):
    has_spk = any('speaker' in w for w in words)
    # SRT: one entry per whisper segment, split on speaker change
    entries = []
    for s in segments:
        cur = []
        for w in s['words']:
            if cur and has_spk and w.get('speaker') != cur[-1].get('speaker'):
                entries.append(cur); cur = []
            cur.append(w)
        if cur:
            entries.append(cur)
    with open(base + '.srt', 'w', encoding='utf-8') as f:
        for i, e in enumerate(entries, 1):
            tag = f"[{e[0]['speaker']}] " if has_spk else ''
            f.write(f"{i}\n{fmt(e[0]['start'], 1)} --> {fmt(e[-1]['end'], 1)}\n{tag}{join_words(e)}\n\n")
    # Markdown: speaker turns
    with open(base + '.md', 'w', encoding='utf-8') as f:
        f.write(f"# Transcript — {os.path.basename(base)}\n\n")
        f.write(f"- Language: **{info['language']}** (p={info['language_probability']:.2f})\n")
        f.write(f"- Model: {info['model']}  ·  Duration: {fmt(info['duration'])}  ·  Words: {len(words)}\n\n")
        turn, spk = [], object()
        def flush():
            if turn:
                who = f"**{turn[0].get('speaker', '')}** " if has_spk else ''
                f.write(f"[{fmt(turn[0]['start'])}] {who}{join_words(turn)}\n\n")
        for w in words:
            gap = turn and (w['start'] - turn[-1]['end'] > 1.5)
            if turn and (w.get('speaker') != spk or gap):
                flush(); turn = []
            turn.append(w); spk = w.get('speaker')
        flush()
    with open(base + '_transcript.json', 'w', encoding='utf-8') as f:
        json.dump(dict(info, segments=segments, words=words), f, ensure_ascii=False, indent=1)


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('input')
    ap.add_argument('--model', default='auto')
    ap.add_argument('--language', default='auto',
                    help='auto = detect (switches to per-chunk detection if the film mixes languages); '
                         'mixed = always per-chunk; or a code like es')
    ap.add_argument('--speakers', default='auto', help='auto, 0 (off) or a fixed number')
    ap.add_argument('--prompt', default='', help='context/names to bias spelling, e.g. "Lucía, Martín, Don Ernesto."')
    ap.add_argument('--diar-threshold', type=float, default=0.4,
                    help='lower = more speakers (0.3-0.6); 0.4 tuned on test scenes')
    ap.add_argument('--outdir', default=None)
    ap.add_argument('--threads', type=int, default=0)
    a = ap.parse_args()

    from faster_whisper import WhisperModel
    from faster_whisper.vad import get_speech_timestamps, VadOptions

    t0 = time.time()
    outdir = a.outdir or os.path.dirname(os.path.abspath(a.input))
    os.makedirs(outdir, exist_ok=True)
    base = os.path.join(outdir, os.path.splitext(os.path.basename(a.input))[0])

    audio = load_audio(a.input)
    duration = len(audio) / SR
    log(f'audio: {fmt(duration)} ({duration:.1f}s)')

    name, device, compute = pick_model(a.model)
    model = WhisperModel(name, device=device, compute_type=compute, cpu_threads=a.threads or os.cpu_count())
    if not model.model.is_multilingual:
        sys.exit(f'{name} is not multilingual — refusing to continue.')

    speech = get_speech_timestamps(audio, VadOptions(threshold=0.35, min_silence_duration_ms=500, speech_pad_ms=200))
    log(f'VAD: {len(speech)} speech regions, {sum(r["end"] - r["start"] for r in speech) / SR:.1f}s of speech')

    mixed = a.language == 'mixed'
    if a.language in ('auto', 'mixed'):
        language, lp, top = detect_language(model, audio, speech)
        if len(top) > 1 and top[1][1] >= 0.12:
            mixed = True
    else:
        language, lp, top = a.language, 1.0, [(a.language, 1.0)]
    log(f'language: {language} (p={lp:.2f})' + ('  → MIXED-LANGUAGE mode: per-chunk detection' if mixed else ''))

    # --- transcription with checkpoint/resume
    ckpt = base + '.partial.jsonl'
    segments, resume_at = [], 0.0
    if os.path.exists(ckpt):
        with open(ckpt, encoding='utf-8') as f:
            segments = [json.loads(l) for l in f if l.strip()]
        if segments:
            resume_at = segments[-1]['end']
            log(f'resuming from checkpoint at {fmt(resume_at)} ({len(segments)} segments)')
    last_report = time.time()
    with open(ckpt, 'a', encoding='utf-8') as ck:
        gen = (run_mixed(model, audio, speech, resume_at, a.prompt, language) if mixed else
               run_whisper(model, audio[int(resume_at * SR):], resume_at, language, a.prompt, vad=True))
        for seg in gen:
            segments.append(seg); ck.write(json.dumps(seg, ensure_ascii=False) + '\n'); ck.flush()
            if time.time() - last_report > 15:
                log(f'  {fmt(seg["end"])} / {fmt(duration)}  ({100 * seg["end"] / duration:.0f}%)')
                last_report = time.time()

    segments, recovered = fill_gaps(model, audio, speech, segments, None if mixed else language, a.prompt)
    words = [w for s in segments for w in s['words']]

    turns = []
    if a.speakers != '0' and words:
        try:
            turns = diarize(audio, 0 if a.speakers == 'auto' else int(a.speakers), a.diar_threshold)
            assign_speakers(words, turns)
            log(f'diarization: {len({t[2] for t in turns})} speakers, {len(turns)} turns')
        except Exception as e:
            log(f'diarization skipped: {e}')

    langs = {}
    for w in words:
        if 'lang' in w:
            langs[w['lang']] = langs.get(w['lang'], 0) + 1
    info = dict(source=os.path.abspath(a.input), language=language, language_probability=round(lp, 3),
                mixed_languages=dict(sorted(langs.items(), key=lambda x: -x[1])) if mixed else None,
                language_candidates=[[l, round(p, 3)] for l, p in top], model=name, duration=round(duration, 3),
                speech_seconds=round(sum(r['end'] - r['start'] for r in speech) / SR, 1),
                recovered_segments=recovered, speakers=sorted({t[2] for t in turns}))
    write_outputs(base, info, segments, words)
    os.remove(ckpt)
    log(f'done in {time.time() - t0:.0f}s → {base}.srt / .md / _transcript.json  ({len(words)} words)')
    print(json.dumps({k: info[k] for k in ('language', 'language_probability', 'mixed_languages', 'model', 'speakers', 'recovered_segments')},
                     ensure_ascii=False))


if __name__ == '__main__':
    main()
