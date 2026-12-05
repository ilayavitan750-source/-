#!/usr/bin/env python3
"""
embed.py — Burn subtitles into an MP4 with a Netflix-like look (libass, RTL-safe).

Style: clean sans-serif (Noto Sans Hebrew / Arial fallback), white text, thin black
outline + soft shadow, no box, bottom-centred, sized relative to the video height.

Usage:
  python3 embed.py VIDEO SUBS.srt OUT.mp4 [--soft] [--font "Noto Sans Hebrew"] [--crf 20]

  --soft   also writes OUT_soft.mp4 with a selectable (non-burned) subtitle track
"""
import argparse, json, os, re, subprocess, sys


def probe(video):
    out = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                          'stream=width,height', '-of', 'json', video], capture_output=True, text=True, check=True)
    s = json.loads(out.stdout)['streams'][0]
    return s['width'], s['height']


def ass_color(hexcol, alpha=0):
    hexcol = hexcol.lstrip('#')
    r, g, b = hexcol[0:2], hexcol[2:4], hexcol[4:6]
    return f'&H{alpha:02X}{b}{g}{r}'.upper().replace('&H', '&H', 1)


def srt_to_ass(srt, ass, w, h, font, size_pct=100, color='#FFFFFF', position='bottom', box=False):
    fs = round(h * 0.058 * size_pct / 100)                       # ≈ 42 px at 720p, 63 px at 1080p
    outline = max(1.5, round(h / 400, 1))
    shadow = max(1.0, round(h / 720, 1))
    margin_v = round(h * 0.065)
    margin_h = round(w * 0.1)
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 2
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font},{fs},{ass_color(color)},&H00FFFFFF,&H00000000,&H60000000,0,0,0,0,100,100,0,0,{3 if box else 1},{outline if not box else round(h / 180)},{0 if box else shadow},{8 if position == 'top' else 2},{margin_h},{margin_h},{margin_v},-1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    def t(x):
        h_, m, rest = x.split(':'); s, ms = rest.split(',')
        return f'{int(h_)}:{m}:{s}.{ms[:2]}'
    blocks = re.split(r'\n\s*\n', open(srt, encoding='utf-8').read().strip())
    ev = []
    for b in blocks:
        lines = b.split('\n')
        m = re.match(r'(\S+) --> (\S+)', lines[1]) if len(lines) > 1 else None
        if not m:
            continue
        text = r'\N'.join(l.replace('{', '(').replace('}', ')') for l in lines[2:] if l.strip())
        text = text.replace('<i>', r'{\i1}').replace('</i>', r'{\i0}')      # SRT italics → ASS italics
        ev.append(f'Dialogue: 0,{t(m.group(1))},{t(m.group(2))},Default,,0,0,0,,{text}')
    open(ass, 'w', encoding='utf-8').write(head + '\n'.join(ev) + '\n')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('video'); ap.add_argument('srt'); ap.add_argument('out')
    ap.add_argument('--soft', action='store_true')
    ap.add_argument('--font', default='Noto Sans Hebrew')
    ap.add_argument('--crf', type=int, default=20)
    ap.add_argument('--lang', default='heb')
    ap.add_argument('--size-pct', type=int, default=100)
    ap.add_argument('--color', default='#FFFFFF')
    ap.add_argument('--position', default='bottom', choices=['bottom', 'top'])
    ap.add_argument('--box', action='store_true', help='semi-transparent box behind text')
    ap.add_argument('--audio', default=None, help='replace the audio track (e.g. Hebrew dub)')
    a = ap.parse_args()

    w, h = probe(a.video)
    ass = os.path.splitext(a.srt)[0] + '.ass'
    srt_to_ass(a.srt, ass, w, h, a.font, a.size_pct, a.color, a.position, a.box)
    esc = ass.replace('\\', '\\\\').replace(':', '\\:').replace("'", "\\'")
    audio_in = ['-i', a.audio] if a.audio else []
    amap = ['-map', '0:v:0', '-map', '1:a:0', '-c:a', 'copy', '-shortest'] if a.audio else ['-map', '0:v:0', '-map', '0:a?', '-c:a', 'aac', '-b:a', '192k']
    cmd = ['ffmpeg', '-v', 'error', '-stats', '-y', '-i', a.video, *audio_in, '-vf', f"ass='{esc}'",
           '-c:v', 'libx264', '-preset', 'veryfast', '-crf', str(a.crf), '-pix_fmt', 'yuv420p',
           *amap, '-movflags', '+faststart', a.out]
    subprocess.run(cmd, check=True)
    print(f'burned-in: {a.out}  ({w}x{h}, style → {ass})')
    if a.soft:
        soft = os.path.splitext(a.out)[0] + '_soft.mp4'
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', a.video, '-i', a.srt, '-map', '0:v', '-map', '0:a?',
                        '-map', '1:0', '-c', 'copy', '-c:s', 'mov_text', '-metadata:s:s:0', f'language={a.lang}',
                        '-disposition:s:0', 'default', soft], check=True)
        print(f'soft track:  {soft}')


if __name__ == '__main__':
    main()
