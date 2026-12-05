---
name: translate-video
description: "Translate videos and full-length films from ANY spoken language (auto-detected) into Hebrew or another target language, with Netflix-style RTL-safe subtitles. Full pipeline: local multilingual Whisper transcription → speaker diarization → Claude translation → professional SRT → burned-in MP4. Use for: translate video, translate movie, תרגם סרטון, תרגום סרט, כתוביות בעברית, Hebrew subtitles, foreign subtitles."
argument-hint: "[video-path] [target-language] [--shorts|--regular]"
---

# Translate Video (multilingual → Hebrew)

`/translate-video /path/to/film.mp4 he --regular`

- `$1` video path (required) · `$2` target language (default `he`, see [references/languages.md](references/languages.md))
- `$3` `--regular` (films, series, YouTube; default for anything over 3 min) or `--shorts` (Reels/TikTok)

The **source language is detected automatically** (100 Whisper languages: Spanish, French, German,
Arabic, Japanese, Korean, Chinese, Russian, Italian, Portuguese, Hebrew, English, …). Never ask the user for it.

`S=~/.claude/skills/translate-video/scripts` (or `.agents/skills/translate-video/scripts` in a project install).

---

## Step 0: Install (once)

```bash
bash $S/install.sh            # ffmpeg+libass, Noto Hebrew fonts, faster-whisper, sherpa-onnx, model download
```

The model is chosen from the hardware (`--model auto`): GPU → `large-v3`; CPU with ≥7 GB RAM →
`large-v3-turbo` (multilingual, ≈ large-v3 accuracy, much faster on CPU); less RAM → `medium`/`small`.
English-only models (`*.en`, `distil-*`) are refused. Model files come from huggingface.co.

## Step 1: Transcribe (any language, auto-detected)

```bash
python3 $S/transcribe.py "$VIDEO" --outdir "$OUT" [--prompt "Lucía, Martín, Don Ernesto."] [--speakers auto|0|N]
```

- Language vote over 8 speech windows across the whole film (not just the opening music).
- Word timestamps, VAD, and a **coverage pass** that re-transcribes any speech region left without
  words, so nothing is skipped. `recovered_segments` in the output reports how many were rescued.
- Speaker diarization (offline) labels each word `SPEAKER_n`; one speaker per sentence.
- **Long films:** progress is checkpointed to `{base}.partial.jsonl`; rerun the same command to resume.
  CPU speed with large-v3-turbo is about real time (a 2 h film ≈ 2 h on 4 cores); run it in the background.
- `--prompt` with character names / terms improves spelling of names (add them if you know them).

Produces `{base}_transcript.json` (words + language + speakers), `{base}.srt`, `{base}.md`.

## Step 2: Segment into subtitle cues

```bash
python3 $S/segment.py "$OUT/{base}_transcript.json" [--shorts]
```

Writes `{base}_cues.json` and `{base}_to_translate.txt` (`id  speaker  time  text`). Every word is in
exactly one cue; cues never span two speakers.

## Step 3: Translate (Claude does this, no API needed)

1. Read `{base}.md` first to learn the plot, the characters and who `SPEAKER_n` is (names are
   spoken in the dialogue). Write a short character sheet at the top of the translation file as `#` comments.
2. Translate `{base}_to_translate.txt` **in order, in chunks of ~150 cues**, keeping the previous
   chunk in mind. Write `{base}_{lang}.tsv`, one line per cue: `id<TAB>translation`.
   - If diarization got a speaker wrong, fix it: `id<TAB>SPEAKER_n<TAB>translation`.
3. Translation rules:
   - Natural, spoken Hebrew (or target language), not word-for-word. Keep register: formal or slang,
     respect titles (Don/Señor → דון/אדון/מר), the way characters address each other.
   - Keep names consistent for the whole film (one Hebrew spelling per character, per the sheet).
   - Jokes, wordplay, idioms: keep the *effect* (adapt the joke if a literal one dies in Hebrew).
   - Fix obvious ASR mistakes from context (e.g. *dato*→*gato*, *dripe*→*gripe*), never invent content.
   - A sentence split across two cues stays split in the same place (the end of cue A plus the start of cue B).
   - Keep each cue ≤ ~80 Hebrew characters; condense filler, keep meaning.
   - Numbers as people say them in subtitles (בתשע, עשרים דקות).
4. Every id must be present. `build_srt.py` refuses to build if any cue is missing.

### TV series: keep every episode consistent (`tm.py`)

Keep one folder per series (e.g. `series/<show>/`) with `glossary.tsv` (names, places,
catchphrases → one Hebrew spelling) and `memory.tsv` (every translated line so far).

```bash
python3 $S/tm.py prefill "$OUT/{base}_cues.json" series/<show> "$OUT/{base}_he.tsv"   # reuse known lines
#   → translate only the ids in {base}_todo.txt and append them to {base}_he.tsv
python3 $S/tm.py check  "$OUT/{base}_he.tsv" series/<show> "$OUT/{base}_cues.json"   # name consistency
python3 $S/tm.py learn  "$OUT/{base}_cues.json" "$OUT/{base}_he.tsv" series/<show>  # after approval
```

Read `glossary.tsv` before translating any episode. Opening songs, transformation calls and
recurring lines come out identical in every episode.

### Long episodes and films (30 min – 3 h)

- Run `transcribe.py` in the background. On 4 CPU cores a 32-min episode takes ~20-25 min. RAM stays
  under ~3 GB regardless of length (tested 32 min).
- Translate `_to_translate.txt` / `_todo.txt` in chunks of ~150 cues; after each chunk append to the
  TSV, so an interrupted session can continue from the last id.

## Step 4: Build the professional SRT

```bash
python3 $S/build_srt.py "$OUT/{base}_cues.json" "$OUT/{base}_he.tsv" "$OUT/{base}_he.srt" --lang he
#   --max-chars 42 (regular) / 38 (shorts)   --cps 17   --fps 24
```

Netflix-style rules: ≤ 2 lines × 42 chars, balanced breaks at punctuation, min 5/6 s, max 7 s,
reading speed 17 cps where gaps allow, 2-frame gaps, small gaps chained, and dialogue
events (`-line` / `-line`) for quick exchanges. RTL markers are added for he/ar/fa/ur/yi.

## Step 5: Burn in and deliver

```bash
python3 $S/embed.py "$VIDEO" "$OUT/{base}_he.srt" "$OUT/{base}_he_subtitled.mp4" [--soft]
```

White Noto Sans Hebrew, thin black outline and soft shadow, no box, bottom-centre, scaled to
the video height. libass auto-detects RTL (Encoding -1). `--soft` also writes a version with a
selectable subtitle track. Then check 3–4 frames (`ffmpeg -ss T -i OUT -frames:v 1 f.png`) and confirm
punctuation sits on the **left** of Hebrew lines.

## Outputs

| File | Description |
|------|-------------|
| `{base}_transcript.json` / `.srt` / `.md` | Source-language transcript (words, speakers, language) |
| `{base}_cues.json`, `{base}_to_translate.txt` | Subtitle cues to translate |
| `{base}_he.tsv` | Translation (with character sheet) |
| `{base}_he.srt` | Final Hebrew SRT |
| `{base}_he_subtitled.mp4` | Video with burned-in Hebrew subtitles |

## Supporting files

| File | Purpose |
|------|---------|
| [scripts/install.sh](scripts/install.sh) | Install all dependencies and models |
| [scripts/transcribe.py](scripts/transcribe.py) | Multilingual transcription, language detection, diarization, resume |
| [scripts/segment.py](scripts/segment.py) | Words → subtitle cues |
| [scripts/build_srt.py](scripts/build_srt.py) | Translation → Netflix-style RTL SRT |
| [scripts/embed.py](scripts/embed.py) | SRT → styled ASS → burned MP4 |
| [references/modes.md](references/modes.md) | `--shorts` vs `--regular` rules |
| `scripts/postprocess.py`, `rtl-fix.py`, `build-timestamps.py` | Legacy manual tools (still work) |
