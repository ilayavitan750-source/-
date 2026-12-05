#!/usr/bin/env python3
"""
tm.py — Series translation memory: keep a TV series consistent across episodes.

A series folder holds:
  glossary.tsv   source<TAB>hebrew            character names, places, catchphrases (one spelling!)
  memory.tsv     source text<TAB>hebrew       every line translated so far (grows each episode)

Commands:
  prefill  {base}_cues.json SERIES_DIR OUT.tsv
      Writes OUT.tsv with every cue whose source text is already in memory.tsv
      (exact match after normalising case/punctuation/spaces) — intro songs,
      transformation calls, repeated lines. Prints the ids still to translate and
      writes them to {base}_todo.txt (same format as _to_translate.txt).
  learn    {base}_cues.json DONE.tsv SERIES_DIR
      Adds this episode's translated lines to memory.tsv (first translation wins,
      so earlier approved wording is kept).
  check    DONE.tsv SERIES_DIR {base}_cues.json
      Warns where a glossary source term appears in a cue but its Hebrew form
      is missing from the translation (inconsistent names).
"""
import json, os, re, sys, unicodedata


def norm(t):
    t = unicodedata.normalize('NFKC', t).lower()
    t = re.sub(r'[«»“”"\'.,!?¿¡…:;\-–—()\[\]]', ' ', t)
    return ' '.join(t.split())


def read_tsv(path, key_col=0):
    out = {}
    if os.path.exists(path):
        for line in open(path, encoding='utf-8'):
            if not line.strip() or line.startswith('#'):
                continue
            p = line.rstrip('\n').split('\t')
            if len(p) >= 2:
                out[p[0]] = p[-1]
    return out


def read_translation(path):
    tr = {}
    for line in open(path, encoding='utf-8'):
        if not line.strip() or line.startswith('#'):
            continue
        p = line.rstrip('\n').split('\t')
        tr[int(p[0])] = p[-1].strip()
    return tr


def prefill(cues_path, series, out):
    cues = json.load(open(cues_path, encoding='utf-8'))
    mem = {norm(k): v for k, v in read_tsv(os.path.join(series, 'memory.tsv')).items()}
    hit, todo = [], []
    for c in cues:
        (hit if norm(c['text']) in mem else todo).append(c)
    with open(out, 'w', encoding='utf-8') as f:
        f.write('# prefilled from series memory — translate the ids listed in _todo.txt and append them here\n')
        for c in hit:
            f.write(f"{c['id']}\t{mem[norm(c['text'])]}\n")
    base = cues_path.replace('_cues.json', '')
    with open(base + '_todo.txt', 'w', encoding='utf-8') as f:
        f.write(f'# {len(todo)} cues still to translate (id<TAB>speaker<TAB>start<TAB>text)\n')
        for c in todo:
            m, s = divmod(int(c['start']), 60); h, m = divmod(m, 60)
            f.write(f"{c['id']}\t{c['speaker']}\t{h:02d}:{m:02d}:{s:02d}\t{c['text']}\n")
    print(f'prefilled {len(hit)}/{len(cues)} cues from memory; {len(todo)} to translate → {base}_todo.txt')


def learn(cues_path, done, series):
    os.makedirs(series, exist_ok=True)
    cues = {c['id']: c for c in json.load(open(cues_path, encoding='utf-8'))}
    tr = read_translation(done)
    mp = os.path.join(series, 'memory.tsv')
    known = {norm(k) for k in read_tsv(mp)}
    n = 0
    with open(mp, 'a', encoding='utf-8') as f:
        for i, he in tr.items():
            src = cues[i]['text']
            if norm(src) and norm(src) not in known:
                f.write(f'{src}\t{he}\n'); known.add(norm(src)); n += 1
    print(f'memory: +{n} lines ({len(known)} total) → {mp}')


def check(done, series, cues_path):
    cues = {c['id']: c for c in json.load(open(cues_path, encoding='utf-8'))}
    tr = read_translation(done)
    gl = read_tsv(os.path.join(series, 'glossary.tsv'))
    bad = 0
    for i, he in sorted(tr.items()):
        for src, heb in gl.items():
            if re.search(r'\b' + re.escape(src.lower()) + r'\b', cues[i]['text'].lower()) and heb not in he:
                print(f'  #{i}: "{src}" → expected "{heb}" in: {he}'); bad += 1
    print(f'glossary check: {bad} possible inconsistencies')


if __name__ == '__main__':
    cmd, *args = sys.argv[1:]
    {'prefill': prefill, 'learn': learn, 'check': check}[cmd](*args)
