#!/usr/bin/env python3
"""
segment.py — Turn the word-level transcript into subtitle-sized cues (any source language).

Rules (Netflix-style pacing for --regular; --shorts keeps cues smaller):
  * a cue never spans two speakers
  * break on pauses > 0.7 s, at sentence ends once the cue is long enough,
    at commas when it is getting long, and hard-break at max duration/length
  * every word lands in exactly one cue (word-index cursor → nothing skipped)

Usage:
  python3 segment.py {base}_transcript.json [--shorts]

Outputs:
  {base}_cues.json           [{id, start, end, speaker, text, words:[i0, i1]}]
  {base}_to_translate.txt    "id<TAB>speaker<TAB>start<TAB>text" — feed this to the translator
"""
import json, sys, os, re, argparse

SENT_END = tuple('.?!…。？！')
SOFT_END = tuple(',;:،、，；')
CJK = ('zh', 'ja', 'ko', 'yue')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('transcript')
    ap.add_argument('--shorts', action='store_true')
    a = ap.parse_args()
    data = json.load(open(a.transcript, encoding='utf-8'))
    words = data['words']
    lang = data.get('language', '')
    sep = '' if lang in CJK else ' '
    # character budgets in the SOURCE language (Hebrew usually comes out shorter)
    scale = 0.45 if lang in CJK else 1.0
    max_chars = int((60 if a.shorts else 84) * scale)
    soft_chars = int((35 if a.shorts else 50) * scale)
    min_chars = int(18 * scale)
    max_dur = 4.5 if a.shorts else 6.5

    cues, cur = [], []

    def text_of(ws):
        if all('raw' in w for w in ws):
            return ''.join(w['raw'] for w in ws).strip()
        return sep.join(w['word'] for w in ws).strip()

    def close():
        if cur:
            cues.append(list(cur)); cur.clear()

    for i, w in enumerate(words):
        w['i'] = i
        if cur:
            prev = cur[-1]
            gap = w['start'] - prev['end']
            spk_change = w.get('speaker') != prev.get('speaker') or w.get('lang') != prev.get('lang')
            dur = w['end'] - cur[0]['start']
            length = len(text_of(cur + [w]))
            if (spk_change or gap > 0.7 or dur > max_dur or length > max_chars
                    or (prev['word'].endswith(SENT_END) and len(text_of(cur)) >= min_chars)
                    or (prev['word'].endswith(SOFT_END) and len(text_of(cur)) >= soft_chars)):
                close()
        cur.append(w)
    close()

    def clean(t):
        # Whisper sometimes wraps speech in stray quote marks (« … » / “ … ”) across cue boundaries
        for o, c in (('«', '»'), ('“', '”')):
            if not re.search(re.escape(o) + '[^' + c + ']+' + re.escape(c), t):   # no well-formed pair
                t = t.replace(o, '').replace(c, '')
        return re.sub(r'\s{2,}', ' ', t).strip()

    out = []
    for n, c in enumerate(cues, 1):
        out.append(dict(id=n, start=c[0]['start'], end=c[-1]['end'], speaker=c[0].get('speaker', ''), lang=c[0].get('lang', lang),
                        text=clean(text_of(c)), words=[c[0]['i'], c[-1]['i']]))
    assert sum(o['words'][1] - o['words'][0] + 1 for o in out) == len(words), 'word coverage mismatch'

    base = a.transcript.replace('_transcript.json', '')
    json.dump(out, open(base + '_cues.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    with open(base + '_to_translate.txt', 'w', encoding='utf-8') as f:
        f.write(f'# source language: {lang}   cues: {len(out)}   (id<TAB>speaker<TAB>start<TAB>text)\n')
        for o in out:
            m, s = divmod(int(o['start']), 60); h, m = divmod(m, 60)
            tag = f"[{o['lang']}] " if data.get('mixed_languages') else ''
            f.write(f"{o['id']}\t{o['speaker']}\t{h:02d}:{m:02d}:{s:02d}\t{tag}{o['text']}\n")
    print(f'{len(out)} cues from {len(words)} words → {base}_cues.json, {base}_to_translate.txt')


if __name__ == '__main__':
    main()
