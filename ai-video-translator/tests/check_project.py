"""Verify a finished project against ground truth.
  * sync: for every spoken line, distance between when it is spoken and when its subtitle appears
  * consistency: every series term is rendered with ONE Hebrew form throughout the episode
  * completeness: every cue has a Hebrew translation
Usage: check_project.py BASE PROJECT_ID [groundtruth.json]"""
import json, re, sys, urllib.request, statistics
base, pid = sys.argv[1], sys.argv[2]
gt = json.load(open(sys.argv[3])) if len(sys.argv) > 3 else None
get = lambda u: json.load(urllib.request.urlopen(base + u))
cues = get(f'/api/projects/{pid}/cues')
srt = urllib.request.urlopen(base + f'/api/projects/{pid}/file/subtitles_he.srt').read().decode()

def secs(t):
    h, m, s = t.replace(',', '.').split(':'); return int(h) * 3600 + int(m) * 60 + float(s)
subs = [(secs(a), secs(b)) for a, b in re.findall(r'(\d\d:\d\d:\d\d,\d\d\d) --> (\d\d:\d\d:\d\d,\d\d\d)', srt)]

missing = [c['id'] for c in cues if not (c.get('he') or '').strip()]
print(f'cues: {len(cues)}  subtitles: {len(subs)}  untranslated: {len(missing)}')

if gt:
    offs, uncovered = [], 0
    for g in gt:
        ov = [s for s in subs if s[0] < g['end'] and s[1] > g['start']]
        if not ov:
            uncovered += 1; continue
        offs.append(abs(min(s[0] for s in ov) - g['start']))
    print(f'sync: {len(gt)} spoken lines, {uncovered} without a subtitle on screen; start offset median '
          f'{statistics.median(offs) * 1000:.0f} ms, 90th pct {sorted(offs)[int(len(offs) * .9) - 1] * 1000:.0f} ms, max {max(offs) * 1000:.0f} ms')

forms = {}
for c in cues:
    for t in c.get('terms') or []:
        forms.setdefault(t['id'], set()).add(t['he'])
        if t['he'] not in (c.get('he') or '') and not c.get('edited'):
            forms[t['id']].add('(missing in line %d)' % c['id'])
bad = {k: v for k, v in forms.items() if len(v) > 1}
print(f'terms used: {len(forms)}  ->  ' + ', '.join(f"{k}={next(iter(v))}" for k, v in sorted(forms.items()) if k not in bad))
print('consistency:', 'OK — one Hebrew form per term' if not bad else f'INCONSISTENT {bad}')
