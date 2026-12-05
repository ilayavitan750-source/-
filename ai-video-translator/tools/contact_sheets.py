"""contact_sheets.py — "watch" an episode while reviewing its translation.

For every cue, takes a frame from the middle of the line and tiles them (12 per sheet, cue id + detected speaker
written on each) so a reviewer can see who is on screen, who is talking to whom, gestures and on-screen text.

Usage: contact_sheets.py VIDEO source_cues.json OUT_DIR [--per-sheet 12] [--width 400]
"""
import argparse, json, os, subprocess
from PIL import Image, ImageDraw, ImageFont


def frame(video, t, width):
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-ss', f'{t:.3f}', '-i', video, '-frames:v', '1',
                          '-vf', f'scale={width}:-2', '-f', 'image2pipe', '-vcodec', 'png', '-'],
                         capture_output=True).stdout
    from io import BytesIO
    return Image.open(BytesIO(raw)).convert('RGB') if raw else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('video'); ap.add_argument('cues'); ap.add_argument('out')
    ap.add_argument('--per-sheet', type=int, default=12); ap.add_argument('--width', type=int, default=400)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    cues = json.load(open(a.cues, encoding='utf-8'))
    try:
        font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 22)
    except OSError:
        font = ImageFont.load_default()
    cols = 4
    for n in range(0, len(cues), a.per_sheet):
        group = cues[n:n + a.per_sheet]
        tiles = []
        for c in group:
            im = frame(a.video, (c['start'] + c['end']) / 2, a.width)
            if im is None:
                continue
            d = ImageDraw.Draw(im)
            label = f"#{c['id']} {c.get('speaker', '').replace('SPEAKER_', 'S')} {int(c['start'] // 60)}:{c['start'] % 60:04.1f}"
            d.rectangle([0, 0, d.textlength(label, font=font) + 10, 30], fill=(0, 0, 0))
            d.text((5, 3), label, fill=(255, 230, 0), font=font)
            tiles.append(im)
        if not tiles:
            continue
        w, h = tiles[0].size
        rows = (len(tiles) + cols - 1) // cols
        sheet = Image.new('RGB', (cols * w, rows * h), (20, 20, 20))
        for i, im in enumerate(tiles):
            sheet.paste(im.resize((w, h)), ((i % cols) * w, (i // cols) * h))
        path = os.path.join(a.out, f"sheet_{group[0]['id']:04d}-{group[-1]['id']:04d}.jpg")
        sheet.save(path, quality=80)
        print(path, flush=True)


if __name__ == '__main__':
    main()
