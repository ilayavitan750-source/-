"""server.py — FastAPI app: API + static Hebrew UI.

Run:  DATA_DIR=/data APP_PASSWORD=secret uvicorn server:app --host 0.0.0.0 --port 8000
"""
import hashlib, hmac, json, os, re, shutil, subprocess, time, uuid
from fastapi import FastAPI, HTTPException, Request, Response, Body
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
import store, pipeline, mt

app = FastAPI(title='AI Video Translator')
STATIC = os.path.join(os.path.dirname(__file__), 'static')
PASSWORD = os.environ.get('APP_PASSWORD', '')
MAX_UPLOAD_GB = float(os.environ.get('MAX_UPLOAD_GB', '8'))
VIDEO_EXT = {'.mp4', '.mov', '.m4v', '.mkv', '.webm', '.avi', '.3gp', '.ts', '.mpg', '.mpeg', '.wmv', '.flv',
             '.mp3', '.m4a', '.wav', '.aac', '.ogg', '.opus'}


def token():
    return hmac.new(PASSWORD.encode(), b'avt-session', hashlib.sha256).hexdigest()


@app.middleware('http')
async def auth(request: Request, call_next):
    path = request.url.path
    if PASSWORD and path.startswith('/api/') and path not in ('/api/login', '/api/health'):
        if not hmac.compare_digest(request.cookies.get('avt', ''), token()):
            return JSONResponse({'error': 'login'}, status_code=401)
    return await call_next(request)


@app.on_event('startup')
def _start():
    pipeline.start()


@app.get('/api/health')
def health():
    return {'ok': True, 'auth': bool(PASSWORD)}


@app.post('/api/login')
def login(data: dict = Body(...)):
    if not PASSWORD or hmac.compare_digest(data.get('password', ''), PASSWORD):
        r = JSONResponse({'ok': True})
        r.set_cookie('avt', token(), httponly=True, samesite='lax', max_age=60 * 60 * 24 * 365)
        return r
    raise HTTPException(401, 'סיסמה שגויה')


# ------------------------------------------------------------------ system / limits
@app.get('/api/system')
def system():
    import ctranslate2
    du = shutil.disk_usage(store.DATA)
    ram = os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES') / 1e9
    gpu = ctranslate2.get_cuda_device_count() > 0
    cpus = os.cpu_count()
    s = store.settings()
    # measured on 4 CPU cores, no GPU (see README): transcription ≈ 0.4 × duration, translation ≈ 0.15 ×,
    # dubbing ≈ 0.7 ×, render ≈ 0.15 ×. Scales roughly with core count.
    k = 4 / max(1, cpus) if not gpu else 0.15
    return dict(cpus=cpus, ram_gb=round(ram, 1), gpu=gpu, disk_free_gb=round(du.free / 1e9, 1),
                disk_total_gb=round(du.total / 1e9, 1), max_upload_gb=MAX_UPLOAD_GB,
                engine=s['engine'] if s['engine'] != 'auto' else mt.default_nllb(),
                llm_configured=bool(s['llm_base_url']),
                minutes_per_10min_video=dict(subtitles=round(10 * (0.4 + 0.15 + 0.15) * k, 1),
                                             with_dub=round(10 * (0.4 + 0.15 + 0.7 + 0.25) * k, 1)),
                queue=pipeline.Q.qsize(), running=pipeline._current['pid'])


@app.get('/api/settings')
def get_settings():
    s = store.settings(); s['llm_api_key'] = '••••' if s.get('llm_api_key') else ''
    return s


@app.put('/api/settings')
def put_settings(data: dict = Body(...)):
    allowed = {k: v for k, v in data.items() if k in store.DEFAULT_SETTINGS}
    if allowed.get('llm_api_key') == '••••':
        allowed.pop('llm_api_key')
    if allowed.get('engine') not in (None, 'auto', 'nllb-1.3b', 'nllb-3.3b', 'llm'):
        raise HTTPException(400, 'מנוע לא מוכר')
    store.save_settings(allowed)
    mt._ENGINES.clear()
    return get_settings()


# ------------------------------------------------------------------ resumable upload
def up_path(uid):
    if not re.fullmatch(r'[a-f0-9]{16}', uid):
        raise HTTPException(404)
    return os.path.join(store.DATA, 'uploads', uid)


@app.post('/api/uploads')
def upload_start(data: dict = Body(...)):
    size = int(data.get('size', 0))
    name = os.path.basename(data.get('name', 'video.mp4'))
    if os.path.splitext(name)[1].lower() not in VIDEO_EXT:
        raise HTTPException(400, 'סוג קובץ לא נתמך')
    if size > MAX_UPLOAD_GB * 1e9:
        raise HTTPException(400, f'הקובץ גדול מ-{MAX_UPLOAD_GB:g}GB')
    if shutil.disk_usage(store.DATA).free < size * 3:
        raise HTTPException(507, 'אין מספיק מקום בשרת')
    uid = uuid.uuid4().hex[:16]
    json.dump(dict(name=name, size=size, created=time.time()), open(up_path(uid) + '.json', 'w'))
    open(up_path(uid) + '.part', 'wb').close()
    return {'id': uid, 'received': 0}


@app.get('/api/uploads/{uid}')
def upload_status(uid: str):
    meta = json.load(open(up_path(uid) + '.json'))
    return {'id': uid, 'received': os.path.getsize(up_path(uid) + '.part'), 'size': meta['size']}


@app.put('/api/uploads/{uid}')
async def upload_chunk(uid: str, request: Request, offset: int):
    part = up_path(uid) + '.part'
    if not os.path.exists(part):
        raise HTTPException(404)
    have = os.path.getsize(part)
    if offset != have:                                       # client resumes from what we really have
        return JSONResponse({'received': have}, status_code=409)
    meta = json.load(open(up_path(uid) + '.json'))
    with open(part, 'ab') as f:
        async for chunk in request.stream():
            f.write(chunk)
            if f.tell() > meta['size']:
                raise HTTPException(400, 'יותר נתונים מהגודל שהוצהר')
    return {'received': os.path.getsize(part)}


@app.post('/api/uploads/{uid}/finish')
def upload_finish(uid: str, data: dict = Body(...)):
    meta = json.load(open(up_path(uid) + '.json'))
    part = up_path(uid) + '.part'
    if os.path.getsize(part) != meta['size']:
        raise HTTPException(400, 'ההעלאה לא הושלמה')
    ext = os.path.splitext(meta['name'])[1].lower()
    src = part + ext
    os.replace(part, src)
    if not pipeline.probe_duration(src):
        os.remove(src)
        raise HTTPException(400, 'הקובץ לא נקרא כווידאו/אודיו תקין')
    mode = 'miraculous' if data.get('mode') == 'miraculous' else 'general'
    p = store.new_project(data.get('name') or os.path.splitext(meta['name'])[0], src, mode, data.get('dub'),
                          data.get('engine', 'auto'))
    if data.get('voice_clone'):
        p = store.update_project(p['id'], voice_clone=True, dub=True)
    os.remove(up_path(uid) + '.json')
    pipeline.enqueue(p['id'])
    return p


# ------------------------------------------------------------------ projects
def pub(p):
    p = dict(p); p['duration'] = p.get('duration')
    return p


@app.get('/api/projects')
def projects():
    return [pub(p) for p in store.list_projects()]


def proj(pid):
    try:
        return store.get_project(pid)
    except KeyError:
        raise HTTPException(404, 'פרויקט לא נמצא')


@app.get('/api/projects/{pid}')
def project(pid: str):
    p = proj(pid)
    if not p.get('duration'):
        p['duration'] = pipeline.probe_duration(pipeline.paths(pid)['src'])
        store.save_project(p)
    return pub(p)


@app.patch('/api/projects/{pid}')
def patch_project(pid: str, data: dict = Body(...)):
    proj(pid)
    allowed = {k: v for k, v in data.items() if k in ('name', 'style', 'speaker_voices', 'speaker_names', 'dub', 'mode', 'voice_clone')}
    return store.update_project(pid, **allowed)


@app.delete('/api/projects/{pid}')
def delete_project(pid: str):
    proj(pid)
    if pipeline._current['pid'] == pid:
        raise HTTPException(409, 'הפרויקט מעובד כרגע — עצור אותו קודם')
    shutil.rmtree(store.pdir(pid))
    return {'ok': True}


@app.post('/api/projects/{pid}/resume')
def resume(pid: str):
    p = proj(pid)
    if p['status'] in ('queued', 'running') and pipeline._current['pid'] == pid:
        return p
    pipeline.enqueue(pid)
    return store.get_project(pid)


@app.post('/api/projects/{pid}/pause')
def pause(pid: str):
    proj(pid)
    return store.update_project(pid, status='paused')


@app.post('/api/projects/{pid}/render')
def render(pid: str, data: dict = Body(default={})):
    """Rebuild subtitles (+dub) + video after edits / style change."""
    proj(pid)
    upd = {k: v for k, v in data.items() if k in ('style', 'dub', 'speaker_voices', 'voice_clone')}
    if upd:
        store.update_project(pid, **upd)
    stages = ['subtitles', 'render'] + (['dub'] if data.get('redub', True) else [])
    pipeline.unmark(pid, *stages)
    pipeline.enqueue(pid)
    return store.get_project(pid)


@app.post('/api/projects/{pid}/retranslate')
def retranslate(pid: str, data: dict = Body(default={})):
    """Retranslate lines you did not edit (e.g. after adding names to the dictionary)."""
    P = pipeline.paths(pid)
    tr = json.load(open(P['tr'], encoding='utf-8')) if os.path.exists(P['tr']) else {}
    keep = {k: v for k, v in tr.items() if v.get('edited')}
    json.dump(keep, open(P['tr'], 'w', encoding='utf-8'), ensure_ascii=False)
    pipeline.unmark(pid, 'translate', 'subtitles', 'dub', 'render')
    pipeline.enqueue(pid)
    return {'kept_edited': len(keep)}


@app.get('/api/projects/{pid}/cues')
def cues(pid: str):
    P = pipeline.paths(pid)
    if not os.path.exists(P['cues']):
        return []
    cs = json.load(open(P['cues'], encoding='utf-8'))
    tr = json.load(open(P['tr'], encoding='utf-8')) if os.path.exists(P['tr']) else {}
    names = proj(pid).get('speaker_names') or {}
    return [dict(id=c['id'], start=c['start'], end=c['end'], speaker=c['speaker'],
                 speaker_name=names.get(c['speaker'], ''), lang=c.get('lang'), text=c['text'],
                 **{k: tr.get(str(c['id']), {}).get(k) for k in ('he', 'alts', 'conf', 'flags', 'terms', 'edited')})
            for c in cs]


@app.put('/api/projects/{pid}/cues/{cid}')
def edit_cue(pid: str, cid: int, data: dict = Body(...)):
    """Save a correction. remember=True (default) stores it in the translation memory, so the same
    line in the next episode comes out exactly like this."""
    p = proj(pid); P = pipeline.paths(pid)
    tr = json.load(open(P['tr'], encoding='utf-8'))
    cs = {c['id']: c for c in json.load(open(P['cues'], encoding='utf-8'))}
    if cid not in cs:
        raise HTTPException(404)
    he = (data.get('he') or '').strip()
    entry = tr.get(str(cid), {})
    entry.update(he=he, edited=True, flags=[f for f in entry.get('flags', []) if f == 'memory'])
    tr[str(cid)] = entry
    json.dump(tr, open(P['tr'], 'w', encoding='utf-8'), ensure_ascii=False)
    if data.get('remember', True) and he:
        store.remember('miraculous' if p['mode'] == 'miraculous' else 'general', cs[cid]['text'], he)
    pipeline.unmark(pid, 'subtitles', 'dub', 'render')
    return entry


FILES = {'source', 'subtitles_he.srt', 'subtitles_he.vtt', 'video_he_subtitles.mp4', 'video_he_dub.mp4',
         'video_he_dub_nosubs.mp4', 'source.srt', 'source.md'}


@app.get('/api/projects/{pid}/file/{name}')
def file(pid: str, name: str, download: int = 0):
    p = proj(pid); P = pipeline.paths(pid)
    if name not in FILES:
        raise HTTPException(404)
    path = (P['src'] if name == 'source' else
            os.path.join(P['work'], name) if name.startswith('source.') else os.path.join(P['out'], name))
    if not os.path.exists(path):
        raise HTTPException(404, 'הקובץ עדיין לא נוצר')
    nice = re.sub(r'[^\w֐-׿\- ]', '', p['name'])[:60] or 'video'
    fname = f"{nice}_{name}" if name != 'source' else nice + os.path.splitext(path)[1]
    mt_ = 'text/vtt' if name.endswith('.vtt') else None
    return FileResponse(path, media_type=mt_, filename=fname if download else None,
                        content_disposition_type='attachment' if download else 'inline')


# ------------------------------------------------------------------ dictionaries
@app.get('/api/dict/{book}')
def get_dict(book: str):
    try:
        return store.merged_entries(book)
    except KeyError:
        raise HTTPException(404)


@app.post('/api/dict/{book}')
def upsert(book: str, entry: dict = Body(...)):
    if not entry.get('he') or not any(entry.get('names', {}).values()):
        raise HTTPException(400, 'צריך לפחות שם מקור אחד ותרגום עברי')
    entry['he'] = [h.strip() for h in entry['he'] if h and h.strip()]
    entry['names'] = {k: [x.strip() for x in v if x and x.strip()] for k, v in entry['names'].items()}
    return {'id': store.upsert_entry(book, entry)}


@app.post('/api/dict/{book}/alias')
def add_alias(book: str, data: dict = Body(...)):
    """Confirm that a mis-heard spelling (e.g. 'Ladibug') means an existing entry → exact match next time."""
    alias, eid = (data.get('alias') or '').strip(), data.get('id')
    e = next((x for x in store.merged_entries(book) if x['id'] == eid), None)
    if not alias or not e:
        raise HTTPException(400)
    names = dict(e.get('names') or {}); names['heard'] = sorted(set(names.get('heard', []) + [alias]))
    store.upsert_entry(book, dict(e, names=names, status=e.get('status')))
    return {'ok': True}


@app.delete('/api/dict/{book}/{eid}')
def delete(book: str, eid: str):
    store.delete_entry(book, eid)
    return {'ok': True}


@app.get('/api/dict/{book}/export')
def export(book: str):
    return {'dict': store.user_dict(book), 'memory': store.memory('miraculous' if book == 'miraculous' else 'general')}


@app.post('/api/dict/{book}/import')
def import_(book: str, data: dict = Body(...)):
    ud = store.user_dict(book)
    inc = data.get('dict', {})
    ud['overrides'].update(inc.get('overrides', {}))
    ids = {e['id'] for e in ud['entries']}
    ud['entries'] += [e for e in inc.get('entries', []) if e['id'] not in ids]
    store.save_user_dict(book, ud)
    for k, v in (data.get('memory') or {}).items():
        store.remember('miraculous' if book == 'miraculous' else 'general', k, v)
    return {'ok': True}


@app.get('/api/memory/{book}')
def get_memory(book: str):
    return store.memory(book)


# ------------------------------------------------------------------ UI
app.mount('/static', StaticFiles(directory=STATIC), name='static')


@app.get('/{path:path}')
def index(path: str):
    return FileResponse(os.path.join(STATIC, 'index.html'), headers={'Cache-Control': 'no-cache'})
