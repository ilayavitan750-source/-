# Language Codes

**Source language:** detected automatically by `transcribe.py` (all 100 Whisper languages:
incl. Arabic, Hindi, Thai, Turkish, Greek, Persian, Ukrainian, Swedish, Vietnamese, Indonesian…).
Override only if detection is wrong: `--language xx`.

**Target language** (`$2`) and RTL handling:

| Code | Language | RTL? |
|------|----------|------|
| `he` | Hebrew | Yes |
| `ar` | Arabic | Yes |
| `fa` | Farsi | Yes |
| `en` | English | No |
| `es` | Spanish | No |
| `fr` | French | No |
| `de` | German | No |
| `ru` | Russian | No |
| `zh` | Chinese | No |
| `ja` | Japanese | No |
| `pt` | Portuguese | No |
| `it` | Italian | No |
| `tr` | Turkish | No |
| `nl` | Dutch | No |
| `pl` | Polish | No |
| `ko` | Korean | No |
| `ur` | Urdu | Yes |
| `yi` | Yiddish | Yes |

## RTL Languages

`build_srt.py --lang he|ar|fa|ur|yi` adds the RTL markers automatically. (Legacy manual flow: run `rtl-fix.py` after `postprocess.py`.)

```bash
python3 ~/.claude/skills/translate-video/scripts/rtl-fix.py "$SRT"
```
