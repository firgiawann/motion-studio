#!/usr/bin/env python3
"""The proof video: the viral original on the left, yours on the right, no gap, one black header with both labels.

  python3 side_by_side.py original.mp4 runs/x/video.mp4 --out runs/x/side_by_side.mp4 \
      --left "Viral original" --left-note "16.3M views" --right "Made with Claude" --right-note "$1.16" \
      [--hide 380,1570,700,1615] [--audio ours|original] [--loops 1]

--hide x0,y0,x1,y1   paints a black box on the ORIGINAL (in its own pixels, 1080x1920) to cover a watermark or handle
--blur x0,y0,x1,y1   blurs that box instead (better over a busy 3D picture)
--audio              whose sound plays. Default: ours (yours is free to post; the original's song may not be)
Use the real numbers from the post, rounded DOWN. 1080 wide: two 540x960 panels under a 110 px header = 1080x1070.
"""
import argparse, json, os, subprocess, sys, tempfile
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
UI = os.path.join(HERE, '..', 'assets', 'fonts', 'Inter.ttf')
HEAD = 110


def font(size, weight):
    f = ImageFont.truetype(UI, size)
    try:
        f.set_variation_by_axes([min(32, size), weight])
    except Exception:
        pass
    return f


def header(path, left, lnote, right, rnote):
    im = Image.new('RGB', (1080, HEAD), (0, 0, 0))
    d = ImageDraw.Draw(im)
    b, r = font(38, 700), font(34, 450)
    for x0, a, note in ((0, left, lnote), (540, right, rnote)):
        sa = a
        sb = f'  {note}' if note else ''
        wa, wb = d.textlength(sa, font=b), d.textlength(sb, font=r)
        x = x0 + (540 - wa - wb) / 2
        d.text((x, HEAD / 2), sa, font=b, fill=(255, 255, 255), anchor='lm')
        d.text((x + wa, HEAD / 2 + 2), sb, font=r, fill=(170, 170, 165), anchor='lm')
    im.save(path)


def dur(p):
    return float(json.loads(subprocess.run(['ffprobe', '-v', 'error', '-show_format', '-of', 'json', p], capture_output=True, text=True).stdout)['format']['duration'])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('original'); ap.add_argument('ours')
    ap.add_argument('--out', required=True)
    ap.add_argument('--left', default='Viral original'); ap.add_argument('--left-note', default='')
    ap.add_argument('--right', default='Made with Claude'); ap.add_argument('--right-note', default='')
    ap.add_argument('--hide', action='append', default=[])
    ap.add_argument('--blur', action='append', default=[])
    ap.add_argument('--audio', choices=['ours', 'original'], default='ours')
    ap.add_argument('--loops', type=int, default=1)
    a = ap.parse_args()
    tmp = tempfile.mkdtemp()
    hp = os.path.join(tmp, 'head.png')
    header(hp, a.left, a.left_note, a.right, a.right_note)
    d = min(dur(a.original), dur(a.ours))
    hide = ''
    for box in a.hide:
        x0, y0, x1, y1 = [int(v) for v in box.split(',')]
        hide += f'drawbox=x={x0}:y={y0}:w={x1 - x0}:h={y1 - y0}:color=black:t=fill,'
    pre = f'[0:v]trim=duration={d:.3f},setpts=PTS-STARTPTS,fps=30,scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920'
    for i, box in enumerate(a.blur):
        x0, y0, x1, y1 = [int(v) for v in box.split(',')]
        pre += f'[o{i}];[o{i}]split[m{i}][c{i}];[c{i}]crop={x1 - x0}:{y1 - y0}:{x0}:{y0},boxblur=lr=16:lp=4:cr=8:cp=4[b{i}];[m{i}][b{i}]overlay={x0}:{y0}'
    fc = (f'{pre},{hide}'
          f'scale=540:960:flags=lanczos,setsar=1[l];'
          f'[1:v]trim=duration={d:.3f},setpts=PTS-STARTPTS,fps=30,scale=540:960:flags=lanczos,setsar=1[r];'
          f'[l][r]hstack=inputs=2[v];[2:v][v]vstack=inputs=2,format=yuv420p[o];')
    ai = 1 if a.audio == 'ours' else 0
    fc += f'[{ai}:a]atrim=duration={d:.3f},asetpts=PTS-STARTPTS,afade=t=out:st={max(0, d - 0.3):.3f}:d=0.3[au]'
    one = os.path.join(tmp, 'one.mp4')
    r = subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', a.original, '-i', a.ours, '-loop', '1', '-t', f'{d:.3f}', '-i', hp,
                        '-filter_complex', fc, '-map', '[o]', '-map', '[au]', '-t', f'{d:.3f}', '-c:v', 'libx264', '-crf', '17',
                        '-preset', 'medium', '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', one], capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr[-1500:])
    if a.loops > 1:
        lst = os.path.join(tmp, 'l.txt')
        open(lst, 'w').write(f"file '{one}'\n" * a.loops)
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', '-movflags', '+faststart', a.out], check=True)
    else:
        os.replace(one, a.out)
    print(f'wrote {a.out} (1080x{HEAD + 960}, {d * a.loops:.1f} s, sound: {a.audio})')


if __name__ == '__main__':
    main()
