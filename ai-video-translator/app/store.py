"""store.py — everything is plain files under DATA_DIR (easy to back up / move to another server).

DATA_DIR/
  projects/<id>/project.json, source.<ext>, work/…, outputs/…
  dict/personal.json            your own terms (all projects)
  dict/miraculous.json          your overrides + additions to the Miraculous knowledge base
  memory/general.json           corrected lines (normalised source → Hebrew)
  memory/miraculous.json
  settings.json                 engine choice, optional LLM endpoint
  uploads/<upload_id>.part      resumable uploads
"""
import json, os, re, threading, time, uuid, copy
from mt import norm

DATA = os.path.abspath(os.environ.get('DATA_DIR', os.path.join(os.path.dirname(__file__), '..', 'data')))
os.environ['DATA_DIR'] = DATA
KB_PATH = os.path.join(os.path.dirname(__file__), 'kb', 'miraculous.json')
_lock = threading.RLock()

for d in ('projects', 'dict', 'memory', 'uploads', 'models'):
    os.makedirs(os.path.join(DATA, d), exist_ok=True)


def _read(path, default):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return copy.deepcopy(default)


def _write(path, obj):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)                                   # atomic: never a half-written file


# ------------------------------------------------------------------ settings
DEFAULT_SETTINGS = dict(engine='auto', llm_base_url='', llm_api_key='', llm_model='', whisper_model='auto')


def settings():
    return {**DEFAULT_SETTINGS, **_read(os.path.join(DATA, 'settings.json'), {})}


def save_settings(s):
    with _lock:
        _write(os.path.join(DATA, 'settings.json'), {**settings(), **s})


# ------------------------------------------------------------------ projects
def pdir(pid):
    if not re.fullmatch(r'[a-f0-9]{12}', pid or ''):
        raise KeyError(pid)
    return os.path.join(DATA, 'projects', pid)


def new_project(name, source_path, mode, dub, engine):
    pid = uuid.uuid4().hex[:12]
    d = pdir(pid); os.makedirs(os.path.join(d, 'work')); os.makedirs(os.path.join(d, 'outputs'))
    ext = os.path.splitext(source_path)[1].lower() or '.mp4'
    os.replace(source_path, os.path.join(d, 'source' + ext))
    p = dict(id=pid, name=name, created=time.time(), updated=time.time(), source='source' + ext, mode=mode,
             dub=bool(dub), engine=engine, status='queued', stage='queued', progress=0.0, stage_progress=0.0,
             language=None, error=None, log=[], speaker_voices={}, speaker_names={},
             style=dict(size=100, color='#FFFFFF', position='bottom', outline=True, box=False))
    save_project(p)
    return p


def get_project(pid):
    p = _read(os.path.join(pdir(pid), 'project.json'), None)
    if p is None:
        raise KeyError(pid)
    return p


def save_project(p):
    with _lock:
        p['updated'] = time.time()
        _write(os.path.join(pdir(p['id']), 'project.json'), p)


def update_project(pid, **kw):
    with _lock:
        p = get_project(pid); p.update(kw); save_project(p)
        return p


def list_projects():
    out = []
    for pid in os.listdir(os.path.join(DATA, 'projects')):
        try:
            out.append(get_project(pid))
        except (KeyError, OSError):
            pass
    return sorted(out, key=lambda p: -p['created'])


# ------------------------------------------------------------------ dictionaries
def kb_entries():
    return _read(KB_PATH, {'entries': []})['entries']


def dict_path(book):
    if book not in ('personal', 'miraculous'):
        raise KeyError(book)
    return os.path.join(DATA, 'dict', book + '.json')


def user_dict(book):
    """{'overrides': {kb_id: {he:[…], status}}, 'entries': [user entries]}"""
    return _read(dict_path(book), {'overrides': {}, 'entries': []})


def save_user_dict(book, d):
    with _lock:
        _write(dict_path(book), d)


def merged_entries(book):
    """Knowledge base (miraculous only) with user overrides applied, plus user entries."""
    ud = user_dict(book)
    out = []
    if book == 'miraculous':
        for e in kb_entries():
            e = dict(e, source='kb')
            o = ud['overrides'].get(e['id'])
            if o:
                e.update(o); e['source'] = 'kb+user'
            out.append(e)
    for e in ud['entries']:
        out.append(dict(e, source='user'))
    return out


def glossary_for(mode):
    """Entries used for translation: personal always; Miraculous KB in Miraculous mode. User entries first."""
    from mt import Glossary
    entries = merged_entries('personal')
    if mode == 'miraculous':
        entries = merged_entries('miraculous') + entries
    # user-made entries win when aliases collide: put them first in alias order by giving them priority
    entries.sort(key=lambda e: 0 if e.get('source') in ('user', 'kb+user') else 1)
    return Glossary(entries)


def asr_prompt(mode, max_chars=800):
    """Names the speech recogniser should spell right (Whisper's initial prompt): your own entries first, then the
    knowledge base's characters, kwamis, heroes, villains and terms, in every source language, shortest list first."""
    entries = merged_entries('personal') + (merged_entries('miraculous') if mode == 'miraculous' else [])
    rank = {'user': 0, 'kb+user': 0, 'character': 1, 'kwami': 2, 'hero': 3, 'villain': 3, 'term': 4}
    entries.sort(key=lambda e: (rank.get(e.get('source'), 9) if e.get('source') != 'kb' else rank.get(e.get('type'), 4)))
    seen, out, n = set(), [], 0
    for e in entries:
        if e.get('type') in ('phrase', 'power', 'place'):
            continue
        per_entry = 0
        for lang in ('en', 'fr', 'pt', 'es', 'heard'):
            for name in (e.get('names') or {}).get(lang, []):
                import unicodedata
                key = ''.join(ch for ch in unicodedata.normalize('NFD', name.lower()) if not unicodedata.combining(ch))
                if key in seen or len(name) > 30 or per_entry >= 2:
                    continue
                per_entry += 1
                if n + len(name) + 2 > max_chars:
                    return ', '.join(out) + '.'
                seen.add(key); out.append(name); n += len(name) + 2
    return ', '.join(out) + '.'


def upsert_entry(book, entry):
    """entry: {id?, type, names{lang:[…]}, he:[…], gender, note}. KB ids → stored as override."""
    with _lock:
        ud = user_dict(book)
        eid = entry.get('id') or ('u_' + uuid.uuid4().hex[:8])
        kb_ids = {e['id'] for e in kb_entries()} if book == 'miraculous' else set()
        if eid in kb_ids:
            keep_status = entry.get('status') == 'unverified' and set(entry) >= {'names'} and 'he' in entry and \
                entry['he'] == next(e for e in kb_entries() if e['id'] == eid)['he']
            ud['overrides'][eid] = {k: entry[k] for k in ('he', 'gender', 'note', 'names') if k in entry}
            ud['overrides'][eid]['status'] = 'unverified' if keep_status else 'user'
        else:
            entry = dict(entry, id=eid, status='user')
            entry.setdefault('names', {}); entry.setdefault('type', 'term'); entry.setdefault('he', [])
            ud['entries'] = [e for e in ud['entries'] if e['id'] != eid] + [entry]
        save_user_dict(book, ud)
        return eid


def delete_entry(book, eid):
    with _lock:
        ud = user_dict(book)
        ud['overrides'].pop(eid, None)
        ud['entries'] = [e for e in ud['entries'] if e['id'] != eid]
        save_user_dict(book, ud)


# ------------------------------------------------------------------ translation memory
def memory(book):
    return _read(os.path.join(DATA, 'memory', book + '.json'), {})


def remember(book, src, he):
    with _lock:
        m = memory(book)
        if norm(src):
            m[norm(src)] = he
        _write(os.path.join(DATA, 'memory', book + '.json'), m)
