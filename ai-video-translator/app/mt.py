"""
mt.py — translation engines (pluggable) with series glossary, translation memory and uncertainty.

Engines
  nllb    Meta NLLB-200 (open source, offline, CTranslate2 int8). Default.
          "nllb-1.3b" (fast) or "nllb-3.3b" (better, needs ~6 GB RAM).
  llm     Any OpenAI-compatible chat endpoint (Ollama on your own server, Groq, OpenRouter,
          a Claude/OpenAI key…). Optional, never required.

What wraps every engine (engine-independent)
  * translation memory: your corrections are reused verbatim (exact match)
  * glossary protection: names/terms are swapped for placeholders (X1, X2…) before MT and
    replaced with the approved Hebrew after, so the engine cannot garble them
  * source rewrites: series verbs like "akumatizou" become their meaning before MT
  * sentence splitting (NLLB drops sentences in multi-sentence input) and re-joining of
    sentences that were split across two subtitles
  * n-best alternatives, a confidence score and flags (low confidence, term lost,
    possible unknown name) for the editor
"""
import json, math, os, re, glob, threading, unicodedata, urllib.request

NLLB_CODES = {
    'pt': 'por_Latn', 'fr': 'fra_Latn', 'en': 'eng_Latn', 'es': 'spa_Latn', 'de': 'deu_Latn', 'it': 'ita_Latn',
    'ja': 'jpn_Jpan', 'ko': 'kor_Hang', 'zh': 'zho_Hans', 'ar': 'arb_Arab', 'ru': 'rus_Cyrl', 'tr': 'tur_Latn',
    'nl': 'nld_Latn', 'pl': 'pol_Latn', 'uk': 'ukr_Cyrl', 'hi': 'hin_Deva', 'fa': 'pes_Arab', 'el': 'ell_Grek',
    'sv': 'swe_Latn', 'id': 'ind_Latn', 'vi': 'vie_Latn', 'th': 'tha_Thai', 'ro': 'ron_Latn', 'cs': 'ces_Latn',
    'hu': 'hun_Latn', 'he': 'heb_Hebr', 'da': 'dan_Latn', 'fi': 'fin_Latn', 'no': 'nob_Latn', 'ca': 'cat_Latn',
    'ms': 'zsm_Latn', 'tl': 'tgl_Latn', 'bg': 'bul_Cyrl', 'sr': 'srp_Cyrl', 'hr': 'hrv_Latn', 'sk': 'slk_Latn',
    'yue': 'yue_Hant', 'bn': 'ben_Beng', 'ta': 'tam_Taml', 'ur': 'urd_Arab', 'sw': 'swh_Latn',
}
NLLB_REPOS = {'nllb-1.3b': 'OpenNMT/nllb-200-distilled-1.3B-ct2-int8', 'nllb-3.3b': 'OpenNMT/nllb-200-3.3B-ct2-int8'}
SENT_SPLIT = re.compile(r'(?<=[.!?…。！？])\s+')
TERMINAL = tuple('.!?…。！？')


def norm(t):
    t = unicodedata.normalize('NFKC', t).lower()
    t = re.sub(r'[«»“”"\'.,!?¿¡…:;\-–—()\[\]]', ' ', t)
    return ' '.join(t.split())


# =============================================================== glossary
def phon(t):
    """Rough phonetic key, so ASR spellings of names still match: Ladibug≈Ladybug, Kati Noe≈Cat Noir."""
    t = unicodedata.normalize('NFKD', t.lower())
    t = ''.join(ch for ch in t if not unicodedata.combining(ch))
    t = re.sub(r'[^a-z]', '', t)
    for a, b in (('ph', 'f'), ('ck', 'k'), ('qu', 'k'), ('c', 'k'), ('q', 'k'), ('y', 'i'), ('w', 'v'), ('h', ''),
                 ('ou', 'u'), ('oi', 'oa'), ('x', 'ks'), ('z', 's')):
        t = t.replace(a, b)
    t = re.sub(r'(.)\1+', r'\1', t)
    return re.sub(r'[aeiou]$', '', t)          # final vowels are unstable in ASR ("Marinete", "Noe")


STOP = set('''para pela pelo como mais muito nunca sempre agora aqui isso esse essa este esta você voce ainda
tudo nada quando onde porque também tambem coluna plano gigante sério serio professor coração coracao
pour avec dans mais tout tous toujours jamais encore cette comme quand avant après apres the with that this
from have they there their about would could should never always'''.split())


class Glossary:
    """Merged view of the series knowledge base + the user's personal dictionary (user wins)."""

    def __init__(self, entries):
        self.entries = entries
        pats = []
        for e in entries:
            for lang, aliases in e.get('names', {}).items():
                for a in aliases:
                    if a and len(a) >= 2:
                        pats.append((a, e))
        pats.sort(key=lambda x: -len(x[0]))                    # longest first ("Tikki, transformar" before "Tikki")
        self.pats = [(re.compile(r'(?<![\w])' + r'[\s,]+'.join(re.escape(w) for w in re.split(r'[\s,]+', a.strip(' ,'))) + r'(?![\w])', re.I), a, e)
                     for a, e in pats]
        self.fuzzy = []                                           # (phonetic key, n_words, entry)
        seen = set()
        for a, e in pats:
            if e.get('type') in ('term',) and e['id'] in ('akumatize',):
                continue
            k = phon(a)
            if len(k) >= 5 and (k, e['id']) not in seen:
                seen.add((k, e['id'])); self.fuzzy.append((k, len(a.split()), e))
        self.rewrites = {}
        for e in entries:
            for lang, rules in (e.get('rewrite') or {}).items():
                self.rewrites.setdefault(lang, []).extend((re.compile(p, re.I), r) for p, r in rules)

    def protect(self, text, lang):
        """Return (text_with_placeholders, [entries]) — applies rewrites first."""
        for rx, rep in self.rewrites.get(lang, []):
            text = rx.sub(rep, text)
        used = []
        for rx, alias, e in self.pats:
            def sub(m):
                used.append(e)
                return f'X{len(used)}'
            text = rx.sub(sub, text)
        text = self._fuzzy(text, used)
        return text, used

    def _fuzzy(self, text, used):
        import difflib
        toks = re.findall(r"X\d+|[^\W\d_]+(?:[-'][^\W\d_]+)*|[^\w\s]+|\s+", text)
        words = [(i, t) for i, t in enumerate(toks) if re.match(r'[^\W\d_]', t) and not re.fullmatch(r'X\d+', t)]
        taken = set()
        for n in (3, 2, 1):
            for wi in range(len(words) - n + 1):
                span = words[wi:wi + n]
                idx = [i for i, _ in span]
                if any(i in taken for i in idx) or idx[-1] - idx[0] > 3 * (n - 1):
                    continue
                ws = [t for _, t in span]
                if any(w.lower() in STOP for w in ws) or (n == 1 and len(ws[0]) < 5):
                    continue
                if not all(w[0].isupper() or len(w) >= 4 for w in ws) or not any(w[0].isupper() for w in ws):
                    continue
                k = phon(''.join(ws))
                if len(k) < 5:
                    continue
                best, br = None, 0.0
                for fk, fn, e in self.fuzzy:
                    if abs(fn - n) > 1:
                        continue
                    r = difflib.SequenceMatcher(None, k, fk).ratio()
                    if r > br:
                        best, br = e, r
                if best is not None and br >= (0.88 if n == 1 else 0.8):
                    used.append(dict(best, _fuzzy=' '.join(ws)))
                    toks[idx[0]] = f'X{len(used)}'
                    for i in range(idx[0] + 1, idx[-1] + 1):
                        toks[i] = ''
                    taken.update(range(idx[0], idx[-1] + 1))
        return ''.join(toks)

    @staticmethod
    def hebrew(e):
        return (e.get('he') or [''])[0]


PH_RX = re.compile(r'(?<![\u05d0-\u05ea])([ובלמהשכ]{0,3})[-־]?"?(?:X|x|אקס|איקס|Χ)\s?-?\s?(\d+)"?')


FEM = {'צריך': 'צריכה', 'יכול': 'יכולה', 'חייב': 'חייבת', 'בטוח': 'בטוחה', 'מוכן': 'מוכנה', 'יודע': 'יודעת',
       'חושב': 'חושבת', 'מבין': 'מבינה', 'עושה': 'עושה', 'בסדר': 'בסדר', 'רואה': 'רואה', 'מקשיב': 'מקשיבה',
       'מאמין': 'מאמינה', 'הולך': 'הולכת', 'מדבר': 'מדברת', 'אוהב': 'אוהבת', 'זוכר': 'זוכרת', 'עייף': 'עייפה'}


def restore(he, used):
    found = set()
    first = re.match(r'^\W*(?:X|x|אקס|איקס)\s?(\d+)\s*,', he)
    voc = used[int(first.group(1)) - 1] if first and 0 < int(first.group(1)) <= len(used) else None
    fem_subjects = []

    def sub(m):
        i = int(m.group(2)) - 1
        if 0 <= i < len(used):
            found.add(i)
            term = Glossary.hebrew(used[i])
            pre = m.group(1)
            if pre.endswith('ה') and used[i].get('type') in ('hero', 'villain', 'character', 'kwami'):
                pre = pre.rstrip('ה')                              # no article before a name: "ההוק מות'" → "הוק מות'"
            if pre and term.startswith('ה') and pre[-1] in 'בלכ' and used[i].get('type') in ('hero', 'villain', 'character', 'place'):
                term = term[1:]
            if used[i].get('gender') == 'f':
                fem_subjects.append(term)
            return pre + term
        return m.group(0)
    out = PH_RX.sub(sub, he)
    # the MT sometimes keeps the placeholder but drops its number ("את האקס"): when exactly one term is
    # still missing and exactly one numberless placeholder is left, it can only be that term
    missing = [i for i in range(len(used)) if i not in found]
    bare = list(re.finditer(r'(?<![א-ת])([ובלמהשכ]{0,3})(?:אקס|איקס|X)(?![א-ת\w])', out))
    if len(missing) == 1 and len(bare) == 1:
        i = missing[0]
        m = bare[0]
        repl = PH_RX.sub(sub, m.group(1) + 'X' + str(i + 1))
        out = out[:m.start()] + repl + out[m.end():]
    out = re.sub(r'([!?.])\1+', r'\1', out)
    out = re.sub(r'([!?])[.,]', r'\1', out)
    for t in fem_subjects:                                        # "חיפושית היה מדהים" → "חיפושית הייתה מדהימה"
        out = re.sub(re.escape(t) + r' היה(?![\u05d0-\u05ea])', t + ' הייתה', out)
        out = re.sub(re.escape(t) + r' הייתה (מדהים|נהדר|מושלם|אמיץ|חזק|מהיר)(?![\u05d0-\u05ea])',
                     lambda m: f"{t} הייתה {dict(מדהים='מדהימה', נהדר='נהדרת', מושלם='מושלמת', אמיץ='אמיצה', חזק='חזקה', מהיר='מהירה')[m.group(1)]}", out)
    out = re.sub(r'[.]([!?])', r'\1', out)
    out = re.sub(r'([,.!?])(?=[\u05d0-\u05ea])', r'\1 ', out)          # "מרינט,הוק" → "מרינט, הוק"
    # vocative to a female character ("Ladybug, você…" → "חיפושית, את…")
    if voc is not None and voc.get('gender') == 'f':
        out = re.sub(r'(?<![\u05d0-\u05ea])אתה(?![\u05d0-\u05ea])', 'את', out)
        for m_, f_ in FEM.items():                                   # "את צריך" → "את צריכה"
            out = re.sub(r'(?<![\u05d0-\u05ea])את ' + m_ + r'(?![\u05d0-\u05ea])', 'את ' + f_, out)
    return out, len(found) == len(used)


# =============================================================== engines
class NLLBEngine:
    name = 'nllb'

    def __init__(self, size='nllb-1.3b', threads=0):
        import ctranslate2
        from tokenizers import Tokenizer
        from huggingface_hub import snapshot_download
        path = snapshot_download(NLLB_REPOS[size])
        self.tok = Tokenizer.from_file(os.path.join(path, 'tokenizer.json'))
        self.tr = ctranslate2.Translator(path, device='cpu', compute_type='int8',
                                         intra_threads=threads or os.cpu_count())
        self.size = size

    def translate(self, texts, src, tgt='he', n=3):
        s, t = NLLB_CODES.get(src, 'eng_Latn'), NLLB_CODES.get(tgt, 'heb_Hebr')
        out = []
        for i in range(0, len(texts), 16):
            chunk = texts[i:i + 16]
            batch = [[s] + self.tok.encode(x, add_special_tokens=False).tokens + ['</s>'] for x in chunk]
            res = self.tr.translate_batch(batch, target_prefix=[[t]] * len(batch), beam_size=max(4, n),
                                          num_hypotheses=n, return_scores=True, max_decoding_length=256,
                                          repetition_penalty=1.15, no_repeat_ngram_size=4)
            for r in res:
                hyps = [(self.tok.decode([self.tok.token_to_id(x) for x in h[1:]]).strip(), sc)
                        for h, sc in zip(r.hypotheses, r.scores)]
                out.append(hyps)
        return out


class LLMEngine:
    """OpenAI-compatible /chat/completions. Context-aware: translates a window of cues at once."""
    name = 'llm'

    def __init__(self, base_url, api_key='', model='', series_notes=''):
        self.base_url, self.api_key, self.model, self.notes = base_url.rstrip('/'), api_key, model, series_notes

    def chat(self, messages):
        req = urllib.request.Request(self.base_url + '/chat/completions', method='POST',
                                     data=json.dumps(dict(model=self.model, messages=messages, temperature=0.2)).encode(),
                                     headers={'Content-Type': 'application/json',
                                              **({'Authorization': f'Bearer {self.api_key}'} if self.api_key else {})})
        with urllib.request.urlopen(req, timeout=300) as r:
            return json.load(r)['choices'][0]['message']['content']

    def translate_window(self, items, src, glossary_lines, context):
        sys_p = ('You are a professional subtitle translator into natural, spoken Hebrew for a children\'s animated series. '
                 'Keep meaning, emotion, jokes and each character\'s voice; use correct Hebrew gender for the speaker and addressee. '
                 'Never translate placeholders like X1, X2 — copy them exactly. Return ONLY a JSON object {"id": "hebrew", ...}.')
        if self.notes:
            sys_p += '\nSeries notes:\n' + self.notes
        if glossary_lines:
            sys_p += '\nGlossary (use exactly):\n' + '\n'.join(glossary_lines)
        user = (f'Source language: {src}. Previous lines for context:\n{context}\n\nTranslate:\n' +
                '\n'.join(f'{i}\t[{spk}] {t}' for i, spk, t in items))
        raw = self.chat([dict(role='system', content=sys_p), dict(role='user', content=user)])
        m = re.search(r'\{.*\}', raw, re.S)
        return {int(k): v for k, v in json.loads(m.group(0)).items()} if m else {}


_ENGINES, _LOCK = {}, threading.Lock()


def get_engine(cfg):
    key = json.dumps(cfg, sort_keys=True)
    with _LOCK:
        if key not in _ENGINES:
            if cfg.get('engine', 'nllb').startswith('nllb'):
                _ENGINES[key] = NLLBEngine(cfg.get('engine') if cfg.get('engine') in NLLB_REPOS else default_nllb())
            else:
                _ENGINES[key] = LLMEngine(cfg['llm_base_url'], cfg.get('llm_api_key', ''), cfg.get('llm_model', ''),
                                          cfg.get('series_notes', ''))
        return _ENGINES[key]


def release_engines():
    import gc
    with _LOCK:
        _ENGINES.clear()
    gc.collect()


def default_nllb():
    try:
        ram = os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES') / 1e9
    except Exception:
        ram = 8
    return 'nllb-3.3b' if ram >= 12 else 'nllb-1.3b'


# =============================================================== the cue translator
def group_cues(cues):
    """Join two consecutive cues only when a sentence is really cut in the middle: same speaker,
    no punctuation at all at the cut (ASR puts commas/periods at pauses) and a short gap."""
    groups, cur = [], []
    for c in cues:
        prev = cur[-1] if cur else None
        joined = (prev is not None and len(cur) < 2 and c['speaker'] == prev['speaker']
                  and re.search(r'[^\W\d_]$', prev['text'].strip()) and c['start'] - prev['end'] < 0.6
                  and len(prev['text'].split()) >= 2)
        if prev is not None and not joined:
            groups.append(cur); cur = []
        cur.append(c)
    if cur:
        groups.append(cur)
    return groups


def split_by_ratio(he, parts):
    """Split a Hebrew sentence back over N cues in proportion to the source lengths."""
    if len(parts) == 1:
        return [he]
    words, total = he.split(), sum(len(p) for p in parts)
    out, start, acc = [], 0, 0
    for i, p in enumerate(parts[:-1]):
        acc += len(p)
        cut = max(start + 1, round(len(words) * acc / total))
        cut = min(cut, len(words) - (len(parts) - 1 - i))
        out.append(' '.join(words[start:cut])); start = cut
    out.append(' '.join(words[start:]))
    return out


LATIN_NAME = re.compile(r"(?<![.!?…]\s)(?<!^)\b([A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ]{2,})\b")


def translate_cues(cues, src, cfg, glossary, memory, progress=None):
    """Returns {id: {he, alts[], conf, flags[], terms[]}}."""
    engine = get_engine(cfg)
    result, units = {}, []          # unit = (group, sentence_texts_with_ph, used_terms_per_sentence)
    groups = group_cues(cues)
    for g in groups:
        src_text = ' '.join(c['text'] for c in g)
        if norm(src_text) in memory:                       # whole group remembered
            for c, part in zip(g, split_by_ratio(memory[norm(src_text)], [c['text'] for c in g])):
                result[c['id']] = dict(he=part, alts=[], conf=1.0, flags=['memory'], terms=[])
            continue
        if len(g) == 1 and norm(g[0]['text']) in memory:
            c = g[0]; result[c['id']] = dict(he=memory[norm(c['text'])], alts=[], conf=1.0, flags=['memory'], terms=[])
            continue
        sents = [s for s in SENT_SPLIT.split(src_text) if s.strip()]
        prot = [glossary.protect(s, src) if glossary else (s, []) for s in sents]
        units.append((g, prot, src_text))

    if isinstance(engine, LLMEngine):
        _translate_llm(engine, units, src, glossary, result, progress)
        return result

    def only_ph(t):
        return re.fullmatch(r'[\s\W]*(X\d+[\s\W]*)+', t) is not None
    flat = [p[0] for _, prot, _ in units for p in prot if not only_ph(p[0])]
    raw = engine.translate(flat, src) if flat else []
    it = iter(raw)
    hyps = [([(p[0], 0.0)] if only_ph(p[0]) else next(it)) for _, prot, _ in units for p in prot]
    k = 0
    for ui, (g, prot, src_text) in enumerate(units):
        sent_out, alts_out, confs, flags, terms = [], [], [], [], []
        for text_ph, used in prot:
            cand = []
            for h, sc in hyps[k]:
                he, ok = restore(h, used)
                cand.append((he, sc, ok))
            k += 1
            good = [c for c in cand if c[2]] or cand              # prefer hypotheses that kept every term
            best = good[0]
            if not best[2]:
                flags.append('term_lost')
            src_len = max(1, len(text_ph)); ratio = len(best[0]) / src_len
            if src_len >= 15 and (ratio > 2.5 or ratio < 0.2):
                flags.append('length')
            sent_out.append(best[0]); confs.append(math.exp(best[1]))
            alts_out.append([c[0] for c in cand if c[0] != best[0]][:2])
            terms += [dict(id=e['id'], he=Glossary.hebrew(e), status=e.get('status'), heard=e.get('_fuzzy')) for e in used]
            flags += [f"fuzzy:{e['_fuzzy']}" for e in used if e.get('_fuzzy')]
            for m in LATIN_NAME.finditer(text_ph):
                if not re.fullmatch(r'X\d+', m.group(1)):
                    flags.append('name?:' + m.group(1))
        he_full = ' '.join(sent_out)
        conf = min(confs) if confs else 0
        if conf < 0.45:
            flags.append('low_confidence')
        if any(t['status'] == 'unverified' for t in terms):
            flags.append('unverified_term')
        parts = split_by_ratio(he_full, [c['text'] for c in g])
        alt_full = [' '.join(a[0] if a else s for a, s in zip(alts_out, sent_out))] if any(alts_out) else []
        for c, part in zip(g, parts):
            result[c['id']] = dict(he=part, alts=alt_full if len(g) == 1 else [], conf=round(conf, 3),
                                   flags=sorted(set(flags)), terms=terms, group=[x['id'] for x in g])
        if progress:
            progress((ui + 1) / max(1, len(units)))
    return result


def _translate_llm(engine, units, src, glossary, result, progress):
    window, ctx = 40, []
    flat = [(c, prot) for g, prot, _ in units for c in g]
    for i in range(0, len(units), window):
        chunk = units[i:i + window]
        items, gl, used_all = [], set(), {}
        for g, prot, src_text in chunk:
            text_ph = ' '.join(p[0] for p in prot)
            used = [e for p in prot for e in p[1]]
            # renumber placeholders inside the group to keep ids unique across the window
            items.append((g[0]['id'], g[0]['speaker'], text_ph)); used_all[g[0]['id']] = used
            for e in used:
                gl.add(f"{', '.join(sum(e['names'].values(), [])[:3])} → {Glossary.hebrew(e)}")
        out = engine.translate_window(items, src, sorted(gl), '\n'.join(ctx[-8:]))
        for g, prot, src_text in chunk:
            he = out.get(g[0]['id'], '')
            he, ok = restore(he, used_all[g[0]['id']])
            flags = [] if he else ['missing']
            if not ok:
                flags.append('term_lost')
            for c, part in zip(g, split_by_ratio(he, [c['text'] for c in g])):
                result[c['id']] = dict(he=part, alts=[], conf=0.9 if he else 0, flags=flags,
                                       terms=[dict(id=e['id'], he=Glossary.hebrew(e), status=e.get('status')) for e in used_all[g[0]['id']]],
                                       group=[x['id'] for x in g])
            ctx.append(f'[{g[0]["speaker"]}] {src_text} → {he}')
        if progress:
            progress(min(1.0, (i + window) / max(1, len(units))))
