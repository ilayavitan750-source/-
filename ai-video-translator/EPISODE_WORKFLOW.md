# Translating a new Miraculous episode (the way S7E7 "Camilo" was done)

The user sends a TikTok link and wants the whole episode with Hebrew subtitles only (original audio, no dub)
unless they ask for dubbing. Quality bar: every line reviewed by hand, correct masculine/feminine forms,
consistent series names, no line skipped.

1. **Set up (fresh container only).** `pip install -r requirements.txt yt-dlp`; system `ffmpeg`.
   Models download on first use (Hugging Face hosts must be allowed). Start the site:
   `cd app && DATA_DIR=../data python3 -m uvicorn server:app --host 127.0.0.1 --port 8000`.
2. **Download.** `yt-dlp --no-playlist -o ep.mp4 <link>` (TikTok hosts: vt.tiktok.com, www.tiktok.com and the
   video CDN host that `yt-dlp -j` reports). TikTok titles can be in another language than the audio: trust detection.
3. **Upload in Miraculous mode, no dub.** `python3 tests/upload_cli.py http://localhost:8000 ep.mp4 miraculous 0`.
   Transcription ≈ 10 min, machine translation ≈ 4 min for a 24-min episode on 4 CPUs.
4. **Review every line by hand.** Export `id, speaker, start, source text, machine Hebrew` from
   `data/projects/<id>/work/source_cues.json` + `translations.json`, read the whole episode first for context, then rewrite
   each line from the source:
   - gender of speaker and addressee (Marinette, Nathalie, Tikki, Tomoe, Chrysalis… feminine);
   - names/terms exactly as in `app/kb/miraculous.json` (first Hebrew form); add new recurring names there;
   - fix ASR garbage from context, complete sentences that span cues, keep each cue's text on its own time;
   - a speaker change inside one cue is written `first line. -second line` (rendered as a two-line dialogue);
   - every cue must have text (check: no empty `he`).
   Apply with `PUT /api/projects/<id>/cues/<cid>` `{"he": "...", "remember": false}` (true only for catchphrases).
5. **Render subtitles only.** `POST /api/projects/<id>/render` `{"dub": false, "redub": false}` (≈ 10 min).
   Then make a phone-size copy: `ffmpeg -i video_he_subtitles.mp4 -vf scale=-2:720 -c:v libx264 -preset veryfast -crf 27 -c:a aac -b:a 128k -movflags +faststart out.mp4`.
6. **Check and send.** Look at a few frames (RTL, dialogue dashes), confirm no line is missing, send the MP4 + SRT,
   and list what was improved and which Hebrew names are not confirmed against the official Hebrew dub.

Optional: dubbing in the characters' own voices — install `requirements-voice-clone.txt` in a separate venv,
start the server with `VC_PYTHON=<that venv>/bin/python`, then render with `{"dub": true, "voice_clone": true}` (≈ 1 hour).
