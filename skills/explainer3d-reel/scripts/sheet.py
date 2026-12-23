#!/usr/bin/env python3
"""Images or video frames side by side in one labeled sheet, so you can check them by eye.

  python3 sheet.py runs/x/states/k*.png --out runs/x/states_sheet.jpg [--crop 0,0.38,1,0.82] [--height 700]
  python3 sheet.py runs/x/video.mp4 --fps 3 --out runs/x/video_sheet.jpg [--cols 10] [--height 360]

--crop x0,y0,x1,y1 in 0-1 of the frame (the default keeps the whole frame).
"""
import argparse, glob, os, subprocess, tempfile
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FONT = os.path.join(HERE, '..', 'assets', 'fonts', 'Arimo-Regular.ttf')


def frames(video, fps):
    tmp = tempfile.mkdtemp()
    subprocess.run(['ffmpeg', '-v', 'error', '-i', video, '-vf', f'fps={fps}', os.path.join(tmp, '%04d.png')], check=True)
    files = sorted(glob.glob(os.path.join(tmp, '*.png')))
    return [(f, f'{i / fps:.2f}s') for i, f in enumerate(files)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('inputs', nargs='+')
    ap.add_argument('--out', required=True)
    ap.add_argument('--fps', type=float, default=3)
    ap.add_argument('--cols', type=int, default=0)
    ap.add_argument('--height', type=int, default=420)
    ap.add_argument('--crop', default='0,0,1,1')
    a = ap.parse_args()
    items = []
    for p in a.inputs:
        if p.lower().endswith(('.mp4', '.mov', '.webm')):
            items += frames(p, a.fps)
        else:
            items.append((p, os.path.splitext(os.path.basename(p))[0]))
    x0, y0, x1, y1 = [float(v) for v in a.crop.split(',')]
    ims = []
    for p, label in items:
        im = Image.open(p).convert('RGB')
        W, H = im.size
        im = im.crop((int(x0 * W), int(y0 * H), int(x1 * W), int(y1 * H)))
        im = im.resize((int(im.width * a.height / im.height), a.height))
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, 130, 30], fill=(0, 0, 0))
        d.text((6, 4), label[:12], font=ImageFont.truetype(FONT, 18), fill=(255, 220, 0))
        ims.append(im)
    cols = a.cols or min(len(ims), 6)
    rows = (len(ims) + cols - 1) // cols
    w, h = ims[0].size
    sheet = Image.new('RGB', (cols * (w + 4), rows * (h + 4)), (60, 60, 60))
    for i, im in enumerate(ims):
        sheet.paste(im, ((i % cols) * (w + 4), (i // cols) * (h + 4)))
    sheet.save(a.out, quality=88)
    print('wrote', a.out, f'({len(ims)} tiles)')


if __name__ == '__main__':
    main()
