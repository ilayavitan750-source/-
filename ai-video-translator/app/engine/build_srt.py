#!/usr/bin/env python3
"""
build_srt.py — Build a professional translated SRT (Netflix-style) from cues + translations.

Inputs:
  {base}_cues.json             from segment.py (timing, speaker)
  TRANSLATION                  .tsv ("id<TAB>translated text") or .json ({"id": "text"})

Applies:
  * completeness check — every cue id must be translated (nothing skipped)
  * dual-speaker events: two short consecutive lines of different speakers are joined
    as one subtitle with a leading hyphen per speaker (Netflix dialogue convention)
  * line breaking: max 2 lines × MAX chars, balanced, preferring punctuation, never
    leaving a short function word dangling at the end of line 1
  * cues longer than two lines are split into two events, time divided by length
  * timing: min 5/6 s, max 7 s, reading speed ≤ CPS where gaps allow, 2-frame minimum
    gap, gaps under 0.5 s closed (chaining), no overlaps
  * RTL markers for he/ar/fa/ur/yi (RLM + RLE per line, as libass/FriBidi needs)

Usage:
  python3 build_srt.py {base}_cues.json TRANSLATION OUT.srt [--lang he] [--max-chars 42] [--cps 17] [--fps 24]
"""
import json, re, sys, argparse

RTL = {'he', 'ar', 'fa', 'ur', 'yi'}
# words that should not end line 1 (Hebrew + generic)
WEAK = {'של', 'את', 'על', 'עם', 'אל', 'כי', 'אם', 'גם', 'רק', 'לא', 'זה', 'זו', 'מה', 'מי', 'כל', 'אבל', 'או',
        'ש', 'אני', 'אתה', 'הוא', 'היא', 'יום', 'ביום', 'בשעה', 'אדון', 'דון', 'מר', 'גברת', 'the', 'a', 'an', 'of', 'to', 'and', 'or', 'de', 'la', 'el', 'le'}
STRIP = '‪‫‬‭‮‎‏'


def ts(t):
    ms = max(0, int(round(t * 1000))); h, ms = divmod(ms, 3600000); m, ms = divmod(ms, 60000); s, ms = divmod(ms, 1000)
    return f'{h:02d}:{m:02d}:{s:02d},{ms:03d}'


def load_translation(path):
    """Returns ({id: text}, {id: speaker_override}).
    TSV lines: "id<TAB>text" or "id<TAB>SPEAKER_x<TAB>text" (fixes a diarization mistake)."""
    if path.endswith('.json'):
        return {int(k): v for k, v in json.load(open(path, encoding='utf-8')).items()}, {}
    out, spk = {}, {}
    for line in open(path, encoding='utf-8'):
        line = line.rstrip('\n')
        if not line.strip() or line.startswith('#'):
            continue
        parts = line.split('\t')
        k = int(parts[0].strip())
        if len(parts) >= 3:
            spk[k] = parts[1].strip(); out[k] = '\t'.join(parts[2:]).strip()
        else:
            out[k] = parts[1].strip() if len(parts) > 1 else ''
    return out, spk


def break_lines(text, max_chars):
    """Return 1–2 lines, or None if it does not fit in two lines."""
    text = ' '.join(text.split())
    if len(text) <= max_chars:
        return [text]
    words = text.split(' ')
    best, best_score = None, None
    for i in range(1, len(words)):
        l1, l2 = ' '.join(words[:i]), ' '.join(words[i:])
        if len(l1) > max_chars or len(l2) > max_chars:
            continue
        score = abs(len(l1) - len(l2))
        if l1[-1] in '.?!…,;:':
            score -= 18 if l1[-1] in '.?!…' else 14
        if words[i - 1].strip('"\'') in WEAK:
            score += 15
        if len(l1) > len(l2):           # slight preference for bottom-heavy (pyramid) layout
            score += 2
        if best_score is None or score < best_score:
            best, best_score = [l1, l2], score
    return best


def split_text(text, max_chars):
    """Split text that needs > 2 lines into two halves at the best point near the middle."""
    words = text.split(' ')
    mid = len(text) / 2
    best, best_score = None, None
    for i in range(1, len(words)):
        a = ' '.join(words[:i])
        score = abs(len(a) - mid)
        if a[-1] in '.?!…':
            score -= 25
        elif a[-1] in ',;:':
            score -= 12
        if best_score is None or score < best_score:
            best, best_score = i, score
    return ' '.join(words[:best]), ' '.join(words[best:])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cues'); ap.add_argument('translation'); ap.add_argument('out')
    ap.add_argument('--lang', default='he'); ap.add_argument('--max-chars', type=int, default=42)
    ap.add_argument('--cps', type=float, default=17.0); ap.add_argument('--fps', type=float, default=24.0)
    ap.add_argument('--shots', default=None, help='JSON list of shot-change times (s): starts/ends snap to cuts')
    a = ap.parse_args()

    cues = json.load(open(a.cues, encoding='utf-8'))
    tr, spk_fix = load_translation(a.translation)
    for c in cues:
        c['speaker'] = spk_fix.get(c['id'], c['speaker'])
    missing = [c['id'] for c in cues if not tr.get(c['id'], '').strip()]
    extra = sorted(set(tr) - {c['id'] for c in cues})
    if missing:
        sys.exit(f'ERROR: {len(missing)} cues not translated: {missing[:30]}')
    if extra:
        print(f'WARNING: translation has unknown ids {extra[:20]}')

    gap = 2 / a.fps
    ev = []
    for c in cues:
        text = ' '.join(tr[c['id']].strip(STRIP).split())
        ital = bool(re.fullmatch(r'<i>.*</i>', text))           # songs / voices from a TV, phone or off screen
        ev.append(dict(start=c['start'], end=c['end'], speaker=c['speaker'], italic=ital,
                       text=re.sub(r'</?i>', '', text) if ital else text))

    # 1) dual-speaker merge
    merged, i = [], 0
    while i < len(ev):
        e = ev[i]
        if i + 1 < len(ev):
            n = ev[i + 1]
            if (e['speaker'] and n['speaker'] and e['speaker'] != n['speaker']
                    and len(e['text']) <= a.max_chars - 1 and len(n['text']) <= a.max_chars - 1
                    and n['start'] - e['end'] < 0.6 and (e['end'] - e['start'] < 1.3 or n['end'] - n['start'] < 1.3)
                    and n['end'] - e['start'] <= 6.0):
                merged.append(dict(start=e['start'], end=n['end'], speaker='*', lines=['-' + e['text'], '-' + n['text']]))
                i += 2; continue
        merged.append(e); i += 1

    # 2) line breaking / splitting
    final = []
    for e in merged:
        if 'lines' in e:
            final.append(e); continue
        # a speaker change inside one line, written "first speaker. -second speaker" → Netflix dialogue layout
        parts = [p.strip() for p in re.split(r'\s+-(?=\S)', e['text']) if p.strip()]
        if len(parts) == 2 and all(len(p) <= a.max_chars - 1 for p in parts):
            final.append(dict(start=e['start'], end=e['end'], lines=['-' + parts[0], '-' + parts[1]], italic=e.get('italic'))); continue
        if len(parts) >= 2:                                    # too long for one screen: one subtitle per speaker
            tot = sum(len(p) for p in parts); s = e['start']; queue = []
            for p in parts:
                t = s + (e['end'] - e['start']) * len(p) / tot
                queue.append((s, t, p)); s = t
        else:
            queue = [(e['start'], e['end'], e['text'])]
        while queue:
            s, t, txt = queue.pop(0)
            lines = break_lines(txt, a.max_chars)
            if lines:
                final.append(dict(start=s, end=t, lines=lines, italic=e.get('italic'))); continue
            p1, p2 = split_text(txt, a.max_chars)
            cut = s + (t - s) * len(p1) / max(1, len(p1) + len(p2))
            queue[:0] = [(s, cut, p1), (cut, t, p2)]

    # 3) timing
    for k, e in enumerate(final):
        nxt = final[k + 1]['start'] if k + 1 < len(final) else e['end'] + 10
        chars = sum(len(l) for l in e['lines'])
        want = max(5 / 6, chars / a.cps)
        end = max(e['end'] + 0.25, e['start'] + want)          # linger a little, respect reading speed
        end = min(end, e['start'] + 7.0, nxt - gap)
        if nxt - end < 0.5:                                     # close small gaps (chaining)
            end = nxt - gap
        e['end'] = max(end, min(e['end'], nxt - gap))

    # 3b) snap to shot changes (professional practice: a subtitle that starts or ends within ~half a second of a cut
    #     starts exactly on the cut / ends 2 frames before it, so it does not flash across the cut)
    cuts = sorted(json.load(open(a.shots))) if a.shots else []
    if cuts:
        import bisect
        near = lambda t, lo, hi: [c for c in cuts[max(0, bisect.bisect_left(cuts, t - lo) - 1):bisect.bisect_right(cuts, t + hi) + 1]
                                  if t - lo <= c <= t + hi]
        snapped = 0
        for k, e in enumerate(final):
            prev_end = final[k - 1]['end'] if k else 0.0
            nxt = final[k + 1]['start'] if k + 1 < len(final) else e['end'] + 10
            c = near(e['start'], 0.5, 0.3)                      # start a little early/late of a cut → on the cut
            if c and c[0] >= prev_end + gap and e['end'] - c[0] >= 5 / 6:
                e['start'] = c[0]; snapped += 1
            c = near(e['end'], 0.5, 0.5)                        # end close to a cut → 2 frames before it
            if c:
                new_end = c[-1] - gap
                if new_end - e['start'] >= max(5 / 6, 0.6 * sum(len(l) for l in e['lines']) / a.cps) and new_end <= nxt - gap:
                    e['end'] = new_end; snapped += 1
        print(f'{len(cuts)} shot changes, {snapped} subtitle edges snapped to cuts')

    # 3c) italics back on, per line, after all length checks were done on the plain text
    for e in final:
        if e.get('italic'):
            e['lines'] = [f'<i>{l}</i>' for l in e['lines']]

    # 4) write
    rtl = a.lang in RTL
    with open(a.out, 'w', encoding='utf-8') as f:
        for n, e in enumerate(final, 1):
            lines = ['‏‫' + l if rtl else l for l in e['lines']]
            f.write(f"{n}\n{ts(e['start'])} --> {ts(e['end'])}\n" + '\n'.join(lines) + '\n\n')

    maxlen = max(len(re.sub(r'</?i>', '', l)) for e in final for l in e['lines'])
    plain = lambda e: sum(len(re.sub(r'</?i>', '', l)) for l in e['lines'])
    fast_list = [e for e in final if plain(e) / max(0.01, e['end'] - e['start']) > a.cps + 3]
    fast = len(fast_list)
    for e in fast_list:                                       # tell the reviewer which ones to shorten
        print(f"  too fast to read ({plain(e) / max(0.01, e['end'] - e['start']):.0f} chars/s) at {ts(e['start'])}: "
              + ' / '.join(re.sub(r'</?i>', '', l) for l in e['lines']))
    print(f'{len(cues)} cues → {len(final)} subtitles, max {maxlen} chars/line, '
          f'{sum(1 for e in final if len(e["lines"]) == 2 and e["lines"][0].startswith("-"))} dialogue events, '
          f'{fast} above {a.cps + 3:.0f} cps → {a.out}')


if __name__ == '__main__':
    main()
