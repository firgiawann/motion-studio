#!/usr/bin/env python3
"""VidLab client for this skill: balance, quote, images (new or edit), start+end frame clips. Every paid call is logged.

  python3 vl.py balance
  python3 vl.py image --run runs/x --what base --prompt-file prompts/base.txt --out runs/x/states/k1.png [--ref a.png ...] [--n 2] [--quote]
  python3 vl.py clip  --run runs/x --what "s01 clip" --start shots/s01.png --prompt "..." --seconds 4 \
                      --out runs/x/clips/s01.mp4 [--end end.png] [--model seedance-1.0-pro-fast] [--res 720p] [--quote]

Key: the environment variable VIDLAB_API_KEY, or a file named in VIDLAB_KEY_FILE. Never written anywhere.
Ledger: <run>/ledger.jsonl, one line per paid call: {"what", "model", "usd", "id", "bucket"}. cost.py reads it.
--quote prices the call for free and stops. Failed generations are not charged (and not logged).
"""
import argparse, json, mimetypes, os, sys, time, urllib.error, urllib.request, uuid

API = 'https://vidlab.ai/v1'
UA = 'curl/8.7.1'   # VidLab's media host refuses Python's default user agent


def key():
    k = os.environ.get('VIDLAB_API_KEY')
    if not k and os.environ.get('VIDLAB_KEY_FILE'):
        k = open(os.path.expanduser(os.environ['VIDLAB_KEY_FILE'])).read().strip()
    if not k:
        sys.exit('Set VIDLAB_API_KEY (or VIDLAB_KEY_FILE) first. Get a key at vidlab.ai.')
    return k


def req(method, path, body=None, raw=None, ctype=None, timeout=180):
    h = {'Authorization': f'Bearer {key()}', 'User-Agent': UA}
    data = raw
    if body is not None:
        data = json.dumps(body).encode()
        h['Content-Type'] = 'application/json'
        if method == 'POST' and path == '/generations':
            h['Idempotency-Key'] = str(uuid.uuid4())
    if ctype:
        h['Content-Type'] = ctype
    for attempt in range(4):
        try:
            return json.load(urllib.request.urlopen(urllib.request.Request(API + path, data=data, headers=h, method=method), timeout=timeout))['data']
        except urllib.error.HTTPError as e:
            if e.code >= 500 and attempt < 3:
                time.sleep(5); continue
            sys.exit(f'VidLab {e.code}: {e.read()[:500].decode(errors="ignore")}')
        except (TimeoutError, OSError):
            if attempt < 3:
                time.sleep(3); continue
            raise


def upload(path):
    return req('POST', '/uploads', raw=open(path, 'rb').read(), ctype=mimetypes.guess_type(path)[0] or 'image/png')['url']


def wait(gid):
    while True:
        try:
            g = req('GET', f'/generations/{gid}?wait=60', timeout=150)
        except (TimeoutError, OSError):
            time.sleep(3); continue
        if g['status'] in ('succeeded', 'failed', 'canceled', 'cancelled'):
            return g
        time.sleep(2)


def download(gid, out, index=None):
    class NoRedir(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k): return None
    path = f'/generations/{gid}/content' + (f'/{index + 1}' if index else '')
    try:
        data = urllib.request.build_opener(NoRedir).open(urllib.request.Request(API + path, headers={'Authorization': f'Bearer {key()}'}), timeout=300).read()
    except urllib.error.HTTPError as e:
        if e.code not in (301, 302, 303, 307, 308):
            raise
        data = urllib.request.urlopen(urllib.request.Request(e.headers['Location'], headers={'User-Agent': UA}), timeout=300).read()
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    open(out, 'wb').write(data)
    return out


def charged(g, fallback):
    for k in ('cost_usd', 'charged_usd', 'price_usd', 'amount_usd', 'cost'):
        v = g.get(k)
        if isinstance(v, (int, float)):
            return float(v)
    b = g.get('billing') or {}
    for k in ('charged_usd', 'cost_usd', 'amount_usd'):
        if isinstance(b.get(k), (int, float)):
            return float(b[k])
    return fallback


def log(run, what, model, usd, gid, bucket):
    os.makedirs(run, exist_ok=True)
    with open(os.path.join(run, 'ledger.jsonl'), 'a') as f:
        f.write(json.dumps({'what': what, 'model': model, 'usd': round(usd, 4), 'id': gid, 'bucket': bucket,
                            'at': time.strftime('%Y-%m-%d %H:%M')}) + '\n')


def generate(model, inp, out, run, what, bucket, max_cost, n_out=1):
    q = req('POST', '/generations/quote', {'model': model, 'input': inp})
    price = float(q.get('price_usd') or q.get('cost_usd') or 0)
    print(f'[{what}] {model} quote ${price:.3f}', flush=True)
    g = req('POST', '/generations', {'model': model, 'input': inp, 'max_cost_usd': max_cost or round(price * 1.25 + 0.01, 3)})
    g = wait(g['id'])
    if g['status'] != 'succeeded':
        sys.exit(f'{g["id"]} {g["status"]}: {g.get("error")}  (not charged)')
    usd = charged(g, price)
    log(run, what, model, usd, g['id'], bucket)
    outs = []
    if n_out == 1:
        outs.append(download(g['id'], out))
    else:
        stem, ext = os.path.splitext(out)
        for i in range(n_out):
            outs.append(download(g['id'], f'{stem}_{i + 1}{ext}', index=i))
    print(f'  -> {", ".join(outs)}  (${usd:.3f})')
    return outs


def text(a):
    return open(a.prompt_file).read().strip() if a.prompt_file else a.prompt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['balance', 'image', 'clip'])
    ap.add_argument('--run', default='.')
    ap.add_argument('--what', default='')
    ap.add_argument('--bucket', default='video', help='video = this video, research = one-time tests')
    ap.add_argument('--prompt'); ap.add_argument('--prompt-file')
    ap.add_argument('--out')
    ap.add_argument('--model')
    ap.add_argument('--ref', action='append', default=[], help='image(s) to edit / use as reference')
    ap.add_argument('--n', type=int, default=1)
    ap.add_argument('--res')
    ap.add_argument('--start'); ap.add_argument('--end')
    ap.add_argument('--seconds', type=int, default=4)
    ap.add_argument('--seed', type=int)
    ap.add_argument('--quote', action='store_true')
    ap.add_argument('--max-cost', type=float)
    a = ap.parse_args()
    if a.cmd == 'balance':
        print(f"balance ${req('GET', '/balance')['available_usd']}")
        return
    if a.cmd == 'image':
        model = a.model or 'gpt-image-2'
        inp = {'prompt': text(a), 'aspect_ratio': '9:16'}
        if model.startswith('gpt-image') or model.startswith('nano-banana'):
            inp['resolution'] = a.res or '2k'
        if a.n > 1:
            inp['n'] = a.n
        if a.quote:
            print(req('POST', '/generations/quote', {'model': model, 'input': inp})); return
        if a.ref:
            inp['images'] = [upload(r) for r in a.ref]
        generate(model, inp, a.out, a.run, a.what or 'image', a.bucket, a.max_cost, a.n)
    else:
        model = a.model or 'seedance-1.0-pro-fast'
        inp = {'prompt': text(a), 'duration': a.seconds, 'aspect_ratio': '9:16'}
        if a.res or model.startswith(('wan', 'seedance', 'pixverse', 'gemini-omni')):
            inp['resolution'] = a.res or '720p'
        if model.startswith(('wan', 'gemini-omni')):
            inp['image_mode'] = 'first_frame'
        if model.startswith('wan'):
            inp['generate_audio'] = False
        if a.seed is not None:
            inp['seed'] = a.seed
        if a.quote:
            print(req('POST', '/generations/quote', {'model': model, 'input': inp})); return
        inp['images'] = [upload(a.start)]
        if a.end:   # start+end frame: wan-3.0, wan-4-preview, gemini-omni (seedance-1.0-pro-fast is first frame only)
            inp['end_image'] = upload(a.end)
        generate(model, inp, a.out, a.run, a.what or 'clip', a.bucket, a.max_cost)


if __name__ == '__main__':
    main()
