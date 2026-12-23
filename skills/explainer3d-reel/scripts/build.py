#!/usr/bin/env python3
"""Edits the video: every clip stretched to its narration span, a slow camera move in code, a fast motion-blur whip on
every cut (the format's signature), a punch-in on long shots, word-timed captions in the format's style, the sound mix.

  python3 build.py runs/x/plan.json [--preview]        # preview = half size, fast
Writes runs/x/video.mp4 (1080x1920, 30 fps), cover.jpg, captions.json, mix.wav.

Captions: white Arimo (an Arial/Helvetica twin), 2 lines max, 2-5 words a beat, soft dark shadow, centered at 69% height,
broken on commas and periods, never more than 26 characters a beat. AI never draws a letter: the plan prompts say no text.
"""
import argparse, json, math, os, subprocess, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from shots import timings  # noqa: E402

FONT = os.path.join(HERE, '..', 'assets', 'fonts', 'Arimo-Regular.ttf')
FPS = 30
W, H = 1080, 1920


def words_on_timeline(plan, run):
    v = plan['voice']
    t = v.get('tempo', 1.0)
    return [{'w': x['w'], 'start': x['start'] / t, 'end': x['end'] / t} for x in json.load(open(os.path.join(run, v['dir'], 'words.json')))]


WEAK = set('a an the to of in on at and your his her my our their as is are from with for that so but like than into onto by'.split())


def _split_phrase(ph, max_chars):
    """balanced parts, never ending on a weak word if it can help it, no one-word parts"""
    from itertools import combinations
    n = len(ph)
    text = lambda part: ' '.join(x['w'] for x in part)
    k = max(1, math.ceil(len(text(ph)) / max_chars))
    if k == 1 or n < 2 * k:
        return [ph] if k == 1 or n < 4 else [ph[:n // 2], ph[n // 2:]]
    best = None
    for cuts in combinations(range(1, n), k - 1):
        parts = [ph[a:b] for a, b in zip((0,) + cuts, cuts + (n,))]
        score = max(len(text(p)) for p in parts)
        score += sum(18 for p in parts[:-1] if p[-1]['w'].lower().strip(',."') in WEAK)
        score += sum(25 for p in parts if len(p) == 1)
        score += sum(10 for p in parts[:-1] if len(p) >= 2 and p[-2]['w'].lower() in ('a', 'an', 'the', 'every', 'your', 'his')
                     and p[-1]['w'][-1:].isalpha())   # 'like a beach | ball': don't cut a noun phrase
        if best is None or score < best[0]:
            best = (score, parts)
    return best[1]


def chunk(words, max_chars=26):
    phrases, cur = [], []
    for w in words:
        cur.append(w)
        if w['w'].rstrip('"\'')[-1:] in ',.?!:;':
            phrases.append(cur); cur = []
    if cur:
        phrases.append(cur)
    out = []
    for ph in phrases:
        out += _split_phrase(ph, max_chars)
    joined, lead = [], []
    for i, c in enumerate(out):   # a lone lead-in word ("So,") joins the beat after it
        c = lead + c
        lead = []
        if len(c) == 1 and c[0]['w'].endswith(',') and i + 1 < len(out):
            lead = c
            continue
        joined.append(c)
    merged = []
    for c in joined:   # a lone word joins the beat before it when it fits
        if len(c) == 1 and merged and len(' '.join(x['w'] for x in merged[-1] + c)) <= max_chars + 6 \
                and merged[-1][-1]['w'].rstrip('"')[-1:] not in '.?!':
            merged[-1] = merged[-1] + c
        else:
            merged.append(c)
    beats = []
    for k, c in enumerate(merged):
        end = merged[k + 1][0]['start'] if k + 1 < len(merged) else c[-1]['end'] + 0.5
        beats.append({'text': ' '.join(x['w'] for x in c), 'start': c[0]['start'], 'end': end})
    return beats


def wrap2(text, font, draw, maxw=820):
    ws = text.split()
    if draw.textlength(text, font=font) <= maxw * 0.62 or len(ws) < 3:
        return [text]
    best = None
    for k in range(1, len(ws)):
        a, b = ' '.join(ws[:k]), ' '.join(ws[k:])
        score = max(draw.textlength(a, font=font), draw.textlength(b, font=font))
        if best is None or score < best[0]:
            best = (score, [a, b])
    return best[1]


def caption_image(text, scale=1.0, size=80):
    f = ImageFont.truetype(FONT, int(size * scale))
    tmp = ImageDraw.Draw(Image.new('L', (1, 1)))
    lines = wrap2(text, f, tmp, maxw=int(820 * scale))
    lh = int(size * 1.13 * scale)
    w = int(W * scale)
    h = lh * len(lines) + int(40 * scale)
    mask = Image.new('L', (w, h), 0)
    d = ImageDraw.Draw(mask)
    for i, line in enumerate(lines):
        d.text((w / 2, int(20 * scale) + i * lh + lh / 2), line, font=f, fill=255, anchor='mm')
    shadow = mask.filter(ImageFilter.GaussianBlur(7 * scale)).point(lambda v: min(255, int(v * 1.6)))
    edge = mask.filter(ImageFilter.MaxFilter(3))
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    im.paste((0, 0, 0, 190), (0, 0), shadow)
    im.paste((10, 10, 10, 150), (0, 0), edge)
    im.paste((255, 255, 255, 255), (0, 0), mask)
    return im


def cta_image(text, scale=1.0):
    """the optional app call to action: a white pill with dark text, drawn in code"""
    f = ImageFont.truetype(FONT, int(54 * scale))
    tw = ImageDraw.Draw(Image.new('L', (1, 1))).textlength(text, font=f)
    pw, ph = int(tw + 90 * scale), int(104 * scale)
    im = Image.new('RGBA', (int(W * scale), ph + int(30 * scale)), (0, 0, 0, 0))
    x0 = (im.width - pw) // 2
    sh = Image.new('L', im.size, 0)
    ImageDraw.Draw(sh).rounded_rectangle((x0, int(12 * scale), x0 + pw, int(12 * scale) + ph), radius=ph // 2, fill=140)
    im.paste((0, 0, 0, 255), (0, 0), sh.filter(ImageFilter.GaussianBlur(10 * scale)))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((x0, int(6 * scale), x0 + pw, int(6 * scale) + ph), radius=ph // 2, fill=(255, 255, 255, 255))
    d.text((im.width / 2, int(6 * scale) + ph / 2), text, font=f, fill=(20, 20, 20, 255), anchor='mm')
    return im


def blur_axis(a, L, axis):
    if L < 2:
        return a
    a = a.astype(np.float32)
    pad = [(0, 0)] * a.ndim
    pad[axis] = (L // 2, L - L // 2)
    p = np.pad(a, pad, mode='edge')
    cs = np.cumsum(p, axis=axis, dtype=np.float32)
    zero = np.zeros_like(np.take(cs, [0], axis=axis))
    cs = np.concatenate([zero, cs], axis=axis)
    n = a.shape[axis]
    hi = np.take(cs, np.arange(L, L + n), axis=axis)
    lo = np.take(cs, np.arange(0, n), axis=axis)
    return ((hi - lo) / L).clip(0, 255).astype(np.uint8)


def shift(a, d, axis):
    if d == 0:
        return a
    out = np.empty_like(a)
    n = a.shape[axis]
    d = max(-n + 1, min(n - 1, d))
    src = [slice(None)] * a.ndim
    dst = [slice(None)] * a.ndim
    if d > 0:
        dst[axis] = slice(d, None); src[axis] = slice(0, n - d)
        fill = [slice(None)] * a.ndim; fill[axis] = slice(0, d)
        out[tuple(dst)] = a[tuple(src)]
        edge = [slice(None)] * a.ndim; edge[axis] = slice(0, 1)
        out[tuple(fill)] = a[tuple(edge)]
    else:
        d = -d
        dst[axis] = slice(0, n - d); src[axis] = slice(d, None)
        fill = [slice(None)] * a.ndim; fill[axis] = slice(n - d, None)
        out[tuple(dst)] = a[tuple(src)]
        edge = [slice(None)] * a.ndim; edge[axis] = slice(n - 1, n)
        out[tuple(fill)] = a[tuple(edge)]
    return out


WHIP_OUT = [(0.03, 18), (0.12, 70), (0.30, 150)]     # (shift as share of width, blur px at full size)
WHIP_IN = [(0.30, 150), (0.12, 70), (0.03, 18)]
MOVES = ['push', 'drift-left', 'push', 'drift-up', 'pull', 'drift-right', 'push', 'drift-down']


def camera(move, p, punch):
    """returns zoom, cx, cy (0..1) for progress p in the shot"""
    z, cx, cy = 1.0, 0.5, 0.5
    e = p
    if move == 'push':
        z = 1.0 + 0.07 * e
    elif move == 'pull':
        z = 1.07 - 0.07 * e
    elif move == 'drift-left':
        z, cx = 1.06, 0.53 - 0.06 * e
    elif move == 'drift-right':
        z, cx = 1.06, 0.47 + 0.06 * e
    elif move == 'drift-up':
        z, cy = 1.06, 0.53 - 0.06 * e
    elif move == 'drift-down':
        z, cy = 1.06, 0.47 + 0.06 * e
    if punch:
        z *= 1.14
    return z, cx, cy


def frames_of(clip, n, span_s, w, h):
    probe = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-show_format', '-of', 'json', clip], capture_output=True, text=True).stdout)
    cd = float(probe['format']['duration'])
    k = span_s / cd
    cmd = ['ffmpeg', '-v', 'error', '-i', clip, '-vf', f'setpts=PTS*{k:.5f},fps={FPS},scale={w}:{h}:flags=lanczos',
           '-frames:v', str(n), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-']
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    last = None
    for _ in range(n):
        buf = p.stdout.read(w * h * 3)
        if len(buf) == w * h * 3:
            last = np.frombuffer(buf, np.uint8).reshape(h, w, 3)
        if last is None:
            sys.exit(f'could not read {clip}')
        yield last
    p.stdout.close(); p.wait()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('plan')
    ap.add_argument('--preview', action='store_true')
    ap.add_argument('--out')
    a = ap.parse_args()
    plan = json.load(open(a.plan))
    run = os.path.dirname(os.path.abspath(a.plan))
    sc = 0.5 if a.preview else 1.0
    w, h = int(W * sc), int(H * sc)
    spans = timings(plan, run)
    total = spans[-1][1]
    words = words_on_timeline(plan, run)
    beats = chunk(words)
    json.dump(beats, open(os.path.join(run, 'captions.json'), 'w'), indent=0)
    cap_imgs = [caption_image(b['text'], sc) for b in beats]
    cap_y = int(plan.get('caption_y', 1330) * sc)
    cuts = [s[0] for s in spans[1:]]
    cta = plan.get('cta')   # {"text": "Bunkr - link in bio", "seconds": 3.5, "y": 260}
    cta_img = cta_image(cta['text'], sc) if cta else None
    cta_from = total - cta.get('seconds', 3.5) if cta else total + 1

    mix = os.path.join(run, 'mix.wav')
    subprocess.run([sys.executable, os.path.join(HERE, 'sound.py'), '--voice', os.path.join(run, plan['voice']['dir'], 'voice.mp3'),
                    '--tempo', str(plan['voice'].get('tempo', 1.0)), '--cuts', ','.join(f'{c:.3f}' for c in cuts), '--dur', f'{total:.3f}',
                    '--out', mix] + (['--bed-db', str(plan['bed_db'])] if 'bed_db' in plan else []), check=True)

    out = a.out or os.path.join(run, 'preview.mp4' if a.preview else 'video.mp4')
    enc = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{w}x{h}', '-r', str(FPS), '-i', '-',
                            '-i', mix, '-map', '0:v', '-map', '1:a', '-c:v', 'libx264', '-preset', 'ultrafast' if a.preview else 'medium',
                            '-crf', '21', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', '-shortest', '-movflags', '+faststart', out],
                           stdin=subprocess.PIPE)
    fi = 0
    beat_i = 0
    cover_frame = None
    for k, (s, (t0, t1)) in enumerate(zip(plan['shots'], spans)):
        n = round(t1 * FPS) - round(t0 * FPS)
        move = s.get('move') or MOVES[k % len(MOVES)]
        long_shot = (t1 - t0) > plan.get('punch_after', 3.8)
        axis = 0 if k % 3 == 2 else 1          # every third whip is vertical
        sign = 1 if k % 2 == 0 else -1
        src = os.path.join(run, 'clips', s['id'] + '.mp4')
        if not os.path.exists(src):
            sys.exit(f'missing {src}')
        for j, fr in enumerate(frames_of(src, n, t1 - t0, w, h)):
            p = j / max(1, n - 1)
            punch = long_shot and p >= 0.5
            z, cx, cy = camera(move, p if not punch else (p - 0.5) * 2, punch)
            cw, ch = w / z, h / z
            x0 = min(max(0, cx * w - cw / 2), w - cw)
            y0 = min(max(0, cy * h - ch / 2), h - ch)
            im = Image.fromarray(fr).resize((w, h), Image.BILINEAR, box=(x0, y0, x0 + cw, y0 + ch))
            arr = np.asarray(im)
            # whip in (first frames) / whip out (last frames)
            wf = None
            if k > 0 and j < len(WHIP_IN):
                wf = WHIP_IN[j]; d = -1
            elif k < len(spans) - 1 and j >= n - len(WHIP_OUT):
                wf = WHIP_OUT[j - (n - len(WHIP_OUT))]; d = 1
            if wf:
                size = arr.shape[1 - axis] if axis == 1 else arr.shape[0]
                size = arr.shape[axis]
                off = int(wf[0] * size) * sign * (1 if d == 1 else -1) * -1
                arr = blur_axis(shift(arr, off, axis), max(2, int(wf[1] * sc)), axis)
            im = Image.fromarray(arr).convert('RGBA')
            t = fi / FPS
            while beat_i + 1 < len(beats) and t >= beats[beat_i + 1]['start']:
                beat_i += 1
            b = beats[beat_i]
            if b['start'] - 0.05 <= t < b['end']:
                ci = cap_imgs[beat_i]
                im.alpha_composite(ci, (0, cap_y - ci.height // 2))
            if cta_img is not None and t >= cta_from:
                im.alpha_composite(cta_img, (0, int(cta.get('y', 260) * sc)))
            rgb = im.convert('RGB')
            if k == 0 and cover_frame is None and t >= 0.9:
                cover_frame = rgb.copy()
            enc.stdin.write(rgb.tobytes())
            fi += 1
    enc.stdin.close(); enc.wait()
    if not a.preview:
        c = Image.open(os.path.join(run, 'shots', plan['shots'][0]['id'] + '.png')).convert('RGB')
        r = max(W / c.width, H / c.height)
        c = c.resize((math.ceil(c.width * r), math.ceil(c.height * r)), Image.LANCZOS)
        c = c.crop(((c.width - W) // 2, (c.height - H) // 2, (c.width - W) // 2 + W, (c.height - H) // 2 + H)).convert('RGBA')
        title = caption_image(plan.get('cover_text') or plan['shots'][0]['say'], 1.0, size=92)
        c.alpha_composite(title, (0, 1330 - title.height // 2))
        c.convert('RGB').save(os.path.join(run, 'cover.jpg'), quality=92)
    print(f'wrote {out} ({fi} frames, {fi / FPS:.1f} s, {len(spans)} shots, {len(beats)} caption beats)')


if __name__ == '__main__':
    main()
