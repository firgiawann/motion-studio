#!/usr/bin/env python3
"""Narration with ElevenLabs TTS + per-word timings (for captions and cuts).

  python3 voice.py --script runs/x/script.txt --out runs/x/voice --voice cjVigY5qzO86Huf0OWal [--model eleven_multilingual_v2] [--speed 1.0]

Writes voice.mp3 + words.json ([{"w","start","end"}...]). Key: ELEVENLABS_API_KEY (env) or a file named in ELEVENLABS_KEY_FILE.
Logs the character count to <run>/ledger.jsonl (bucket "voice": it is billed on YOUR ElevenLabs plan, not VidLab).
"""
import argparse, base64, json, os, sys, time, urllib.request, urllib.error

def key():
    k = os.environ.get('ELEVENLABS_API_KEY')
    if not k and os.environ.get('ELEVENLABS_KEY_FILE'):
        k = open(os.path.expanduser(os.environ['ELEVENLABS_KEY_FILE'])).read().strip()
    if not k:
        sys.exit('Set ELEVENLABS_API_KEY first (elevenlabs.io -> Profile -> API keys).')
    return k

def words_from_alignment(al):
    chars, st, en = al['characters'], al['character_start_times_seconds'], al['character_end_times_seconds']
    out, cur, s0 = [], '', None
    for c, s, e in zip(chars, st, en):
        if c.isspace():
            if cur: out.append({'w': cur, 'start': round(s0, 3), 'end': round(last, 3)})
            cur, s0 = '', None
            continue
        if s0 is None: s0 = s
        cur += c; last = e
    if cur: out.append({'w': cur, 'start': round(s0, 3), 'end': round(last, 3)})
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--script', required=True); ap.add_argument('--out', required=True)
    ap.add_argument('--voice', default='cjVigY5qzO86Huf0OWal', help='default: Eric (calm, smooth, American)')
    ap.add_argument('--model', default='eleven_multilingual_v2')
    ap.add_argument('--speed', type=float, default=1.0)
    ap.add_argument('--stability', type=float, default=0.55)
    ap.add_argument('--run', default=None)
    a = ap.parse_args()
    text = ' '.join(l.strip() for l in open(a.script) if l.strip())
    body = {'text': text, 'model_id': a.model,
            'voice_settings': {'stability': a.stability, 'similarity_boost': 0.75, 'style': 0.15, 'use_speaker_boost': True, 'speed': a.speed}}
    r = urllib.request.Request(f'https://api.elevenlabs.io/v1/text-to-speech/{a.voice}/with-timestamps?output_format=mp3_44100_128',
                               data=json.dumps(body).encode(), headers={'xi-api-key': key(), 'Content-Type': 'application/json'})
    try:
        d = json.load(urllib.request.urlopen(r, timeout=300))
    except urllib.error.HTTPError as e:
        sys.exit(f'ElevenLabs {e.code}: {e.read()[:300].decode(errors="ignore")}')
    os.makedirs(a.out, exist_ok=True)
    open(os.path.join(a.out, 'voice.mp3'), 'wb').write(base64.b64decode(d['audio_base64']))
    words = words_from_alignment(d.get('normalized_alignment') or d['alignment'])
    json.dump(words, open(os.path.join(a.out, 'words.json'), 'w'), indent=0)
    run = a.run or os.path.dirname(os.path.abspath(a.out))
    os.makedirs(run, exist_ok=True)
    with open(os.path.join(run, 'ledger.jsonl'), 'a') as f:
        f.write(json.dumps({'what': f'narration {a.voice}', 'model': a.model, 'chars': len(text), 'usd': 0, 'bucket': 'voice',
                            'at': time.strftime('%Y-%m-%d %H:%M')}) + '\n')
    print(f'{len(text)} chars, {len(words)} words, {words[-1]["end"]:.1f} s -> {a.out}/voice.mp3')

if __name__ == '__main__':
    main()
