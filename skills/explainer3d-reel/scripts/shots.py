#!/usr/bin/env python3
"""Turns plan.json into stills and clips on VidLab, in parallel. Every paid call is logged by vl.py.

  python3 shots.py quote  runs/x/plan.json                 # free: the full estimate for this plan, nothing spent
  python3 shots.py cast   runs/x/plan.json                 # refs/cast.png: the cast + prop sheet every shot copies
  python3 shots.py crop   runs/x/plan.json --box HERO=30,610,320,1610 --box NEIGHBOR=... # one ref per cast member (free)
  python3 shots.py images runs/x/plan.json [--only s01,s02] [--model gpt-image-2]
  python3 shots.py clips  runs/x/plan.json [--only s03] [--model seedance-1.0-pro-fast] [--res 720p]
  python3 shots.py receipt runs/x/plan.json                # cost.json from the ledger

Each shot lists its "cast" (keys of plan["cast"]); only those refs are attached and only those people are allowed in.
Shots with "world": false (an analogy, a far-away place) get no refs and no cast rules.
Clip length comes from the narration: from the shot's first word to the next shot's first word, rounded up, 2 s minimum.
"""
import argparse, json, math, os, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
VL = os.path.join(HERE, 'vl.py')
IMG_USD = {'gpt-image-2': 0.03, 'nano-banana-2': 0.03, 'gpt-image-2.5-flare': 0.02}
CLIP_USD_S = {'seedance-1.0-pro-fast': {'480p': 0.015, '720p': 0.03, '1080p': 0.06}, 'gemini-omni-1.2-flash': {'720p': 0.044},
              'wan-4-preview': {'720p': 0.05}, 'seedance-2.0-mini': {'720p': 0.05}, 'wan-3.0': {'480p': 0.04, '720p': 0.07},
              'kling-4.0-flash': {'720p': 0.10}}


def load(p):
    plan = json.load(open(p))
    run = os.path.dirname(os.path.abspath(p))
    return plan, run


def timings(plan, run):
    """(start, end) of each shot on the final timeline, from the narration word times."""
    v = plan['voice']
    words = json.load(open(os.path.join(run, v['dir'], 'words.json')))
    t = v.get('tempo', 1.0)
    out, i = [], 0
    for s in plan['shots']:
        n = len(s['say'].split())
        out.append([words[i]['start'] / t, words[i + n - 1]['end'] / t])
        i += n
    if i != len(words):
        print(f'WARNING: the shots say {i} words, the narration has {len(words)}. Make every "say" match the script.')
    spans = []
    for k, (a, b) in enumerate(out):
        a = 0.0 if k == 0 else a
        nb = out[k + 1][0] if k + 1 < len(out) else b + plan.get('tail', 0.8)
        spans.append((a, nb))
    return spans


def seconds(span):
    return max(2, min(12, round(span[1] - span[0])))   # build.py stretches each clip to its exact span


def prompt(plan, s, keys):
    """keys = the cast members whose reference image is attached, in order."""
    is_cut = any(w in s['image'].lower() for w in ('cutaway', 'cross-section', 'cross section'))
    parts = []
    cast = plan['cast']
    who = s.get('cast', [])
    if keys:
        parts.append('The attached reference images show, in order: ' + ', '.join(keys) + '. Copy only how they look '
                     '(face, hair, clothes, colors, materials). Do NOT copy their pose, their place or the framing. '
                     'Make a NEW shot with its own camera angle and composition:')
    parts.append(s['image'])
    if is_cut and plan.get('cutaway'):
        parts.append(plan['cutaway'])
    if who:
        parts.append('In this shot: ' + ' '.join(f'{k}: {cast[k]}' for k in who if k in cast))
    people = [k for k in who if k in plan.get('people', [])]
    if s.get('world', True):
        if not people:
            parts.append('No people appear in this shot.')
        else:
            parts.append(f'Only {" and ".join(people)} appear{"s" if len(people) == 1 else ""} in this shot, each exactly once. No other people.')
        for k in plan.get('props', []):
            if k not in who:
                parts.append(plan.get('absent', {}).get(k, f'The {k.lower()} is not in this shot.'))
    parts.append(plan['style'])
    return '\n\n'.join(parts)


def run_vl(args):
    r = subprocess.run([sys.executable, VL] + args, capture_output=True, text=True)
    out = (r.stdout + r.stderr).strip().splitlines()
    print('\n'.join(out[-3:]), flush=True)
    return r.returncode


def cmd_cast(plan, run, a):
    os.makedirs(os.path.join(run, 'refs'), exist_ok=True)
    p = ('Character and prop reference sheet for a 3D animated explainer, on a plain light grey studio background, '
         'everything full body, front three-quarter view, evenly spaced and not overlapping. ' + plan['cast_sheet'] +
         '\n\n' + ' '.join(f'{k}: {v}' for k, v in plan['cast'].items()) + '\n\n' + plan['style'])
    open(os.path.join(run, 'refs', 'cast.txt'), 'w').write(p)
    run_vl(['image', '--run', run, '--what', 'cast sheet', '--prompt-file', os.path.join(run, 'refs', 'cast.txt'),
            '--out', os.path.join(run, 'refs', 'cast.png'), '--model', a.model] + (['--quote'] if a.quote else []))


def cmd_crop(plan, run, a):
    """Cut one reference image per cast member out of the cast sheet: --box HERO=x0,y0,x1,y1 (pixels of refs/cast.png)."""
    from PIL import Image
    im = Image.open(os.path.join(run, 'refs', 'cast.png')).convert('RGB')
    plan.setdefault('refs', {})
    for b in a.box:
        k, xy = b.split('=')
        box = [int(v) for v in xy.split(',')]
        out = f'refs/{k.lower()}.png'
        im.crop(box).save(os.path.join(run, out))
        plan['refs'][k] = out
        print(f'{k} -> {out} {box[2] - box[0]}x{box[3] - box[1]}')
    json.dump(plan, open(a.plan, 'w'), indent=1)


def cmd_images(plan, run, a):
    os.makedirs(os.path.join(run, 'shots'), exist_ok=True)
    os.makedirs(os.path.join(run, 'prompts'), exist_ok=True)
    refs = plan.get('refs', {})
    jobs = []
    for s in plan['shots']:
        if a.only and s['id'] not in a.only.split(','):
            continue
        keys = [k for k in s.get('cast', []) if k in refs and os.path.exists(os.path.join(run, refs[k]))] if s.get('world', True) else []
        pf = os.path.join(run, 'prompts', s['id'] + '.txt')
        open(pf, 'w').write(prompt(plan, s, keys))
        args = ['image', '--run', run, '--what', f'{s["id"]} still', '--prompt-file', pf, '--out', os.path.join(run, 'shots', s['id'] + '.png'),
                '--model', a.model]
        for k in keys:
            args += ['--ref', os.path.join(run, refs[k])]
        jobs.append(args)
    with ThreadPoolExecutor(a.parallel) as ex:
        list(ex.map(run_vl, jobs))


def cmd_clips(plan, run, a):
    os.makedirs(os.path.join(run, 'clips'), exist_ok=True)
    spans = timings(plan, run)
    jobs = []
    for s, sp in zip(plan['shots'], spans):
        if a.only and s['id'] not in a.only.split(','):
            continue
        if s.get('still'):
            continue   # drawn in code with a camera move, no clip
        secs = s.get('seconds') or seconds(sp)
        mp = os.path.join(run, 'prompts', s['id'] + '_motion.txt')
        open(mp, 'w').write(s['motion'] + ' ' + plan.get('motion_suffix', ''))
        jobs.append(['clip', '--run', run, '--what', f'{s["id"]} clip {secs}s', '--start', os.path.join(run, 'shots', s['id'] + '.png'),
                     '--prompt-file', mp, '--seconds', str(secs), '--out', os.path.join(run, 'clips', s['id'] + '.mp4'),
                     '--model', a.model, '--res', a.res])
    with ThreadPoolExecutor(a.parallel) as ex:
        list(ex.map(run_vl, jobs))


def cmd_quote(plan, run, a):
    spans = timings(plan, run)
    n = len(plan['shots'])
    secs = [s.get('seconds') or seconds(sp) for s, sp in zip(plan['shots'], spans) if not s.get('still')]
    img = (n + 1) * IMG_USD.get(a.model_image, 0.03)
    print(f'{n} shots, narration {spans[-1][1]:.1f} s, {len(secs)} clips = {sum(secs)} s of video')
    print(f'  stills: {n} + 1 cast sheet on {a.model_image} = ${img:.2f}')
    for m, pr in CLIP_USD_S.items():
        for res, p in pr.items():
            tot = img + p * sum(secs)
            print(f'  ${tot:5.2f}  clips on {m} {res} (${p}/s){"   <-- default" if (m, res) == ("seedance-1.0-pro-fast", "720p") else ""}')
    base = img + CLIP_USD_S['seedance-1.0-pro-fast']['720p'] * sum(secs)
    print(f'\nESTIMATE: ${base:.2f} if every shot lands first time, ${base + 0.03 * 3 + 0.03 * 4 * 2:.2f} with 3 still and 2 clip re-rolls.')
    print('Narration is billed on your ElevenLabs plan (about 1,000 characters a minute).')


def cmd_receipt(plan, run, a):
    rows = [json.loads(l) for l in open(os.path.join(run, 'ledger.jsonl')) if l.strip()]
    tot, chars = {}, 0
    for x in rows:
        b = x.get('bucket', 'video')
        if b == 'voice':
            chars += x.get('chars', 0)
            continue
        tot.setdefault(b, [0.0, 0])
        tot[b][0] += x['usd']; tot[b][1] += 1
    stills = sum(x['usd'] for x in rows if x.get('bucket', 'video') == 'video' and ('still' in x['what'] or 'cast' in x['what']))
    clips = sum(x['usd'] for x in rows if x.get('bucket', 'video') == 'video' and 'clip' in x['what'])
    out = {'video_usd': round(tot.get('video', [0])[0], 2), 'stills_usd': round(stills, 2), 'clips_usd': round(clips, 2),
           'paid_calls': sum(n for _, n in tot.values()), 'elevenlabs_chars': chars,
           'buckets': {b: {'usd': round(u, 2), 'calls': n} for b, (u, n) in tot.items()}}
    json.dump(out, open(os.path.join(run, 'cost.json'), 'w'), indent=2)
    print(f"THIS VIDEO on VidLab: ${out['video_usd']:.2f} (stills ${stills:.2f}, clips ${clips:.2f}, {out['paid_calls']} paid calls)")
    print(f"Narration: {chars} characters on your ElevenLabs plan.  -> cost.json")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['quote', 'cast', 'crop', 'images', 'clips', 'receipt'])
    ap.add_argument('--box', action='append', default=[])
    ap.add_argument('plan')
    ap.add_argument('--only')
    ap.add_argument('--model')
    ap.add_argument('--res', default='720p')
    ap.add_argument('--parallel', type=int, default=6)
    ap.add_argument('--quote', action='store_true')
    a = ap.parse_args()
    plan, run = load(a.plan)
    if a.cmd == 'clips':
        a.model = a.model or 'seedance-1.0-pro-fast'
    else:
        a.model = a.model or 'gpt-image-2'
    a.model_image = 'gpt-image-2'
    {'quote': cmd_quote, 'cast': cmd_cast, 'crop': cmd_crop, 'images': cmd_images, 'clips': cmd_clips, 'receipt': cmd_receipt}[a.cmd](plan, run, a)


if __name__ == '__main__':
    main()
