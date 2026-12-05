"""pipeline.py — resumable job runner. Stages (each is skipped if already done):

  transcribe → segment → translate → subtitles → [separate+dub] → render

A single worker thread processes the queue (one heavy job at a time keeps a small server stable).
On server start every project left 'queued' or 'running' is put back in the queue, so a crash or
restart continues where it stopped (transcription and translation also checkpoint internally).
"""
import json, os, queue, re, subprocess, sys, threading, time, traceback
import store, mt

ENGINE_DIR = os.path.join(os.path.dirname(__file__), 'engine')
STAGES = ['transcribe', 'segment', 'translate', 'subtitles', 'dub', 'render']
WEIGHTS = dict(transcribe=0.45, segment=0.01, translate=0.25, subtitles=0.01, dub=0.18, render=0.10)
Q = queue.Queue()
_current = {'pid': None}


def log(pid, msg):
    p = store.get_project(pid)
    p['log'] = (p.get('log') or [])[-60:] + [f"{time.strftime('%H:%M:%S')} {msg}"]
    store.save_project(p)


def set_stage(pid, stage, frac):
    p = store.get_project(pid)
    active = [s for s in STAGES if s != 'dub' or p.get('dub')]
    total = sum(WEIGHTS[s] for s in active)
    before = sum(WEIGHTS[s] for s in active[:active.index(stage)]) if stage in active else 0
    p.update(stage=stage, stage_progress=round(frac, 3),
             progress=round(min(1.0, (before + WEIGHTS.get(stage, 0) * frac) / total), 3))
    store.save_project(p)


def paths(pid):
    d = store.pdir(pid); w = os.path.join(d, 'work'); o = os.path.join(d, 'outputs')
    p = store.get_project(pid)
    return dict(dir=d, work=w, out=o, src=os.path.join(d, p['source']), base=os.path.join(w, 'source'),
                tr=os.path.join(w, 'translations.json'), cues=os.path.join(w, 'source_cues.json'))


def done(pid, stage):
    return stage in (store.get_project(pid).get('done') or [])


def mark(pid, stage):
    p = store.get_project(pid); p['done'] = sorted(set((p.get('done') or []) + [stage]), key=STAGES.index)
    store.save_project(p)


def unmark(pid, *stages):
    p = store.get_project(pid); p['done'] = [s for s in (p.get('done') or []) if s not in stages]
    store.save_project(p)


# ------------------------------------------------------------------ stages
def st_transcribe(pid, P):
    s = store.settings()
    cmd = [sys.executable, os.path.join(ENGINE_DIR, 'transcribe.py'), P['src'], '--outdir', P['work'],
           '--model', s.get('whisper_model') or 'auto']
    p = store.get_project(pid)
    if p['mode'] == 'miraculous':
        cmd += ['--prompt', store.asr_prompt('miraculous')]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    for line in proc.stdout:
        line = line.strip()
        m = re.search(r'\((\d+)%\)', line)
        if m:
            set_stage(pid, 'transcribe', int(m.group(1)) / 100)
        elif line.startswith('[transcribe]'):
            log(pid, line.replace('[transcribe] ', ''))
        elif line.startswith('{'):
            info = json.loads(line)
            store.update_project(pid, language=info['language'], mixed_languages=info.get('mixed_languages'),
                                 speakers=info.get('speakers'))
    if proc.wait() != 0:
        raise RuntimeError('תמלול נכשל')


def st_segment(pid, P):
    subprocess.run([sys.executable, os.path.join(ENGINE_DIR, 'segment.py'), P['base'] + '_transcript.json'],
                   check=True, capture_output=True)


def st_translate(pid, P):
    p = store.get_project(pid)
    cues = json.load(open(P['cues'], encoding='utf-8'))
    tr = json.load(open(P['tr'], encoding='utf-8')) if os.path.exists(P['tr']) else {}
    s = store.settings()
    cfg = dict(engine=s['engine'] if s['engine'] != 'auto' else mt.default_nllb())
    if cfg['engine'] == 'llm':
        cfg.update(llm_base_url=s['llm_base_url'], llm_api_key=s['llm_api_key'], llm_model=s['llm_model'])
    if p.get('engine') and p['engine'] != 'auto':
        cfg['engine'] = p['engine'] if p['engine'] != 'llm' or s['llm_base_url'] else cfg['engine']
    book = 'miraculous' if p['mode'] == 'miraculous' else 'general'
    gl = store.glossary_for(p['mode'])
    mem = store.memory(book)
    todo = [c for c in cues if str(c['id']) not in tr]
    log(pid, f"מתרגם {len(todo)} כתוביות ({cfg['engine']}), שפת מקור: {p.get('language')}")
    batch = 40
    for i in range(0, len(todo), batch):
        chunk = todo[i:i + batch]
        # extend to whole sentence groups so a split sentence is translated together
        while i + len(chunk) < len(todo) and not chunk[-1]['text'].rstrip().endswith(mt.TERMINAL):
            chunk.append(todo[i + len(chunk)])
        langs = {c.get('lang') or p.get('language') or 'en' for c in chunk}
        for lang in langs:
            part = [c for c in chunk if (c.get('lang') or p.get('language') or 'en') == lang]
            res = mt.translate_cues(part, lang, cfg, gl, mem)
            for k, v in res.items():
                tr[str(k)] = v
        json.dump(tr, open(P['tr'] + '.tmp', 'w', encoding='utf-8'), ensure_ascii=False)
        os.replace(P['tr'] + '.tmp', P['tr'])                 # checkpoint after every batch
        set_stage(pid, 'translate', len([c for c in cues if str(c['id']) in tr]) / len(cues))
        todo_left = [c for c in todo if str(c['id']) not in tr]
        if not todo_left:
            break
    # consistency report
    flags = sum(1 for v in tr.values() if any(f in v.get('flags', []) for f in ('low_confidence', 'term_lost')))
    log(pid, f'תרגום הושלם. {flags} שורות מסומנות לבדיקה.')
    mt.release_engines()                                  # give the translation model's RAM back before dubbing


def st_subtitles(pid, P):
    tr = json.load(open(P['tr'], encoding='utf-8'))
    tsv = os.path.join(P['work'], 'he.tsv')
    p = store.get_project(pid)
    with open(tsv, 'w', encoding='utf-8') as f:
        for k in sorted(tr, key=int):
            f.write(f"{k}\t{(tr[k].get('he') or '…').replace(chr(9), ' ').replace(chr(10), ' ')}\n")
    srt = os.path.join(P['out'], 'subtitles_he.srt')
    shots = os.path.join(P['work'], 'shots.json')
    if not os.path.exists(shots):
        log(pid, 'מאתר מעברי סצנות כדי לתזמן כתוביות לחיתוכים')
        try:
            json.dump(shot_changes(P['src']), open(shots, 'w'))
        except Exception as ex:                                # timing to cuts is a refinement, never a blocker
            log(pid, f'איתור מעברי סצנות נכשל ({ex}); ממשיך בלי'); json.dump([], open(shots, 'w'))
    subprocess.run([sys.executable, os.path.join(ENGINE_DIR, 'build_srt.py'), P['cues'], tsv, srt, '--lang', 'he',
                    '--shots', shots], check=True, capture_output=True)
    open(os.path.join(P['out'], 'subtitles_he.vtt'), 'w', encoding='utf-8').write(srt_to_vtt(open(srt, encoding='utf-8').read()))


def shot_changes(video, threshold=0.3):
    """Times (s) of camera cuts, from ffmpeg's scene score on a small, low-frame-rate copy of the picture."""
    out = subprocess.run(['ffmpeg', '-nostdin', '-v', 'info', '-i', video, '-an', '-sn',
                          '-vf', f"scale=320:-2,select='gt(scene,{threshold})',showinfo", '-f', 'null', '-'],
                         capture_output=True, text=True).stderr
    return [round(float(t), 3) for t in re.findall(r'pts_time:([\d.]+)', out)]


def srt_to_vtt(srt):
    body = re.sub(r'(\d{2}:\d{2}:\d{2}),(\d{3})', r'\1.\2', srt)
    return 'WEBVTT\n\n' + body


def st_dub(pid, P):
    import dub
    p = store.get_project(pid)
    cues = json.load(open(P['cues'], encoding='utf-8'))
    tr = json.load(open(P['tr'], encoding='utf-8'))
    out = dub.dub(P['src'], cues, {c['id']: tr.get(str(c['id']), {}).get('he', '') for c in cues},
                  p.get('speaker_voices') or {}, P['work'], progress=lambda f: set_stage(pid, 'dub', f),
                  clone=bool(p.get('voice_clone')))
    log(pid, 'דיבוב עברי מוכן' + (' (בקולות המקוריים של הדמויות)' if p.get('voice_clone') else ''))
    return out


def st_render(pid, P):
    p = store.get_project(pid)
    srt = os.path.join(P['out'], 'subtitles_he.srt')
    style = p.get('style') or {}
    args = ['--size-pct', str(style.get('size', 100)), '--color', style.get('color', '#FFFFFF'),
            '--position', style.get('position', 'bottom')] + (['--box'] if style.get('box') else [])
    outs = {}
    sub_mp4 = os.path.join(P['out'], 'video_he_subtitles.mp4')
    run_embed(pid, P['src'], srt, sub_mp4, args, None)
    outs['subtitles'] = os.path.basename(sub_mp4)
    dub_audio = os.path.join(P['work'], 'dub_he.m4a')
    if p.get('dub') and os.path.exists(dub_audio):
        dub_mp4 = os.path.join(P['out'], 'video_he_dub.mp4')
        run_embed(pid, P['src'], srt, dub_mp4, args, dub_audio)
        outs['dub'] = os.path.basename(dub_mp4)
        clean = os.path.join(P['out'], 'video_he_dub_nosubs.mp4')
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', P['src'], '-i', dub_audio, '-map', '0:v', '-map', '1:a',
                        '-c:v', 'copy', '-c:a', 'copy', '-shortest', '-movflags', '+faststart', clean], check=True)
        outs['dub_nosubs'] = os.path.basename(clean)
    store.update_project(pid, outputs=outs)


def run_embed(pid, src, srt, out, args, audio):
    cmd = [sys.executable, os.path.join(ENGINE_DIR, 'embed.py'), src, srt, out] + args + (['--audio', audio] if audio else [])
    dur = probe_duration(src)
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    buf = ''
    while True:
        ch = proc.stdout.read(256)
        if not ch:
            break
        buf = (buf + ch)[-400:]
        m = re.findall(r'time=(\d+):(\d+):(\d+\.\d+)', buf)
        if m and dur:
            h, mi, s = m[-1]; set_stage(pid, 'render', min(1, (int(h) * 3600 + int(mi) * 60 + float(s)) / dur))
    if proc.wait() != 0:
        raise RuntimeError('יצירת הווידאו נכשלה: ' + buf[-200:])


def probe_duration(path):
    try:
        return float(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                                              '-of', 'csv=p=0', path], text=True))
    except Exception:
        return 0


RUN = dict(transcribe=st_transcribe, segment=st_segment, translate=st_translate, subtitles=st_subtitles,
           dub=st_dub, render=st_render)


def run(pid):
    P = paths(pid)
    store.update_project(pid, status='running', error=None)
    for stage in STAGES:
        p = store.get_project(pid)
        if p.get('status') == 'paused':
            log(pid, 'הושהה'); return
        if stage == 'dub' and not p.get('dub'):
            continue
        if done(pid, stage):
            continue
        set_stage(pid, stage, 0); log(pid, f'שלב: {stage}')
        t = time.time()
        RUN[stage](pid, P)
        mark(pid, stage); set_stage(pid, stage, 1)
        log(pid, f'{stage} הסתיים ({time.time() - t:.0f} שנ׳)')
    store.update_project(pid, status='done', stage='done', progress=1.0)


def worker():
    while True:
        pid = Q.get()
        _current['pid'] = pid
        try:
            run(pid)
        except Exception as e:
            traceback.print_exc()
            try:
                store.update_project(pid, status='error', error=str(e)[:500])
                log(pid, 'שגיאה: ' + str(e)[:300])
            except Exception:
                pass
        finally:
            _current['pid'] = None


def enqueue(pid):
    store.update_project(pid, status='queued')
    Q.put(pid)


def start():
    threading.Thread(target=worker, daemon=True).start()
    for p in sorted(store.list_projects(), key=lambda p: p['created']):
        if p.get('status') in ('queued', 'running'):
            Q.put(p['id'])                                       # resume after a restart
