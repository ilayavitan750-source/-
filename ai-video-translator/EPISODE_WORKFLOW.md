# Translating a new Miraculous episode — working like a human subtitler

The user sends a TikTok link and wants the whole episode with Hebrew subtitles only (original audio, no dub)
unless they ask for dubbing. The bar is a real fan-subtitler's work: every line reviewed by hand against the picture,
correct masculine/feminine forms, the **official Hebrew-dub names**, natural Hebrew, timing on the cuts, nothing skipped.
A Hebrew-speaking fan who translates the show herself looked at the first episode and judged it "AI, not good" —
the points below are what a human subtitler does that the first pass did not.

## 1. Set up (fresh container only)
`pip install -r requirements.txt yt-dlp`; system `ffmpeg`. Start the site:
`cd app && DATA_DIR=../data python3 -m uvicorn server:app --host 127.0.0.1 --port 8000`.

## 2. Get the best source
- Download: `yt-dlp --no-playlist -o ep.mp4 <link>` (needs vt.tiktok.com, www.tiktok.com and the CDN host `yt-dlp -j` names).
- A TikTok title can be in another language than the audio: trust the language detection.
- **The show is French.** A Brazilian/other dub is already a translation. If the user can send the French or the
  official English version of the same episode, translate from that (ask once; carry on with what you have).

## 3. Machine pass
`python3 tests/upload_cli.py http://localhost:8000 ep.mp4 miraculous 0`
(transcription ≈ 10 min with the lexicon's names as a spelling prompt, machine translation ≈ 4 min, 24-min episode, 4 CPUs).

## 4. Watch it: contact sheets
`python3 tools/contact_sheets.py data/projects/<id>/source.mp4 data/projects/<id>/work/source_cues.json <dir>`
→ one frame per line, labelled `#cue speaker time`, 12 per sheet (≈ 30 sheets, ≈ 1 min). Look at every sheet while
reviewing: who is on screen, who talks to whom (gender of speaker AND addressee), groups (plural forms), gestures,
on-screen text (signs, phone screens, TV captions — translate them in a subtitle when they matter to the story).
The `speaker` labels from diarization are a hint only; the picture decides.

## 5. Review every line by hand (look at ALL contact sheets, not a sample)
Read the whole episode first for the plot, then rewrite each line from the source:
- **Names:** exactly as in `app/kb/miraculous.json`, first Hebrew form. Entries marked `verified` are the official
  Hebrew dub (Disney+ Israel): חיפושית, חתול שחור, עש לילה, מונרך, כריסאליס, מאיורה, רינה רוז', מלכת הדבורים,
  ויפריון, ריוקו, פגסוס, באניקס, אב זאב, צ'ילין, טסורוגי, all kwamis. **Miraculous = "מופלא", plural "המופלאים"**
  ("המופלא של הפרפר", "נושאי המופלאים") — never "מירקולוס". New recurring names → add them to the knowledge base.
- **Gender** of speaker and addressee from the sheets; feminine: Marinette, Alya, Nathalie, Tomoe, Kagami, Lila/Chrysalis,
  Tikki, Trixx, Pollen, Duusu… Plural addressee → plural forms.
- **Natural Hebrew, not translated Hebrew:** short, spoken, the way Israeli teens talk on TV. Drop filler the eye does not
  need ("bem", "então", "né"), prefer a short idiom over a literal phrase, keep jokes working in Hebrew (rewrite the pun,
  do not explain it), keep exclamations short ("אוי לא!", "מה?!", "קדימה!").
- **Character voice:** Marinette — fast, excitable, stumbles over words around Adrien; Adrien — polite, punny as
  חתול שחור; Plagg — lazy, sarcastic, cheese jokes; Tikki — warm, wise; Nathalie — formal, cool; Gabriel/Monarch — cold,
  formal; villains — theatrical. Kids speak to parents with "אמא/אבא", parents use "מתוקה/מותק".
- **Catchphrases** (fixed forms in the knowledge base): "טיקי, תהפכי אותי!", "פלאג, תהפוך אותי!", "הגיע הזמן לסלק את הרוע!",
  "ביי ביי, פרפר קטן", "חיפושית מופלאה!", "כנפיים אפלות, היעלמו!".
- Fix ASR garbage from context and the picture; complete sentences that span cues while keeping each cue's text on
  its own time; a speaker change inside one cue is written `first line. -second line` (rendered as a two-line dialogue).
- **Italics:** write the whole cue as `<i>…</i>` for songs (opening theme), voices from a TV / phone / radio and
  voices off screen; it renders in italics in the video, SRT and VTT.
- **On-screen text** that matters (signs, phone messages, TV captions, letters): add it to the nearest cue's text or as
  its own line, e.g. `<i>הודעה: "בואי מהר"</i>`.
- Every cue must have text — check that no `he` is empty before rendering.
Apply with `PUT /api/projects/<id>/cues/<cid>` `{"he": "...", "remember": false}` (true only for catchphrases).

## 6. Reading speed
`python3 app/engine/build_srt.py work/source_cues.json work/he.tsv /tmp/check.srt --lang he --shots work/shots.json`
prints every subtitle that is "too fast to read" (> 20 characters/second). Shorten each one (keep the meaning, drop
words the picture already says) until the list is empty or only has lines that cannot be shorter.

## 7. Render and check
`POST /api/projects/<id>/render` `{"dub": false, "redub": false}` (≈ 10 min). Timing: subtitles start on the cut /
end 2 frames before it when within half a second (shot changes are detected automatically and cached in
`work/shots.json`), max 42 characters × 2 lines, ≤ 17 characters/second where the speech allows.
Phone-size copy: `ffmpeg -i video_he_subtitles.mp4 -vf scale=-2:720 -c:v libx264 -preset veryfast -crf 27 -c:a aac -b:a 128k -movflags +faststart out.mp4`.
Look at a few frames (RTL, dialogue dashes), confirm no line is missing, send MP4 + SRT, and list what was improved
and any names that are still not confirmed against the official Hebrew dub.

Optional: dubbing in the characters' own voices — install `requirements-voice-clone.txt` in a separate venv, start the
server with `VC_PYTHON=<that venv>/bin/python`, render with `{"dub": true, "voice_clone": true}` (≈ 1 hour).
