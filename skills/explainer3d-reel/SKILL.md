---
name: explainer3d-reel
description: Make the viral Zack D Films style 3D story reel ("If you dig a hole in your backyard, you can scuba dive") for about $2.60 a minute. Claude writes a "what happens if" story in the format's exact beat structure, makes a cast sheet and 15-20 matching 3D cutaway stills (gpt-image-2), animates each one (Seedance 1.0 Pro Fast), records a calm narrator with word timings (ElevenLabs), and edits it all in code: fast motion-blur whips on every cut, slow camera moves, word-timed white captions, a soft music bed and whooshes made on your computer. 1080x1920 MP4 + cover, a cost quote before anything is spent and a receipt after. Use when asked for "a Zack D Films video", "3D explainer reel", "what happens if video", "how weird stuff works video", "3D cutaway story", "make a 3D story like zack d films", or "/explainer3d-reel".
---

# 3D explainer reel (Zack D Films style)

The format: a calm narrator tells a short "what happens if..." story over clean 3D cartoon scenes, most of them
cutaways (the ground sliced like a cake, a house cut open, a pipe in cross-section). White captions, 2-5 words at a
time. A fast blurry camera whip on every cut. A neighbor who laughs at the plan. A real fact near the end ("That's why
dry docks sit on rows of little blocks"). A twist in the last line. 55-75 seconds.

One account posted 146 of these in 58 days for 155.2M views, 1.06M a video. Its top 10 are all over 4.8M. The best
did 20M ("He flooded his own basement before the river could"). It works for any topic where something weird turns out
to make sense: engineering, animals, the body, food, old jobs, odd laws.

You give this skill:
- **a topic or a "what happens if" idea** ("bury a shipping container as a bunker", "a town where every house has a
  basement pool", "why ships sit on blocks in dry dock"). `prompts/ideas.md` has 24 ready ones.
- optional: **your app** for a call to action pill at the end ("Bunkr: link in bio").

You get back `video.mp4` (1080x1920, 30 fps, sound), `cover.jpg`, `cost.json`, and if you want it, a side by side with
an original.

## What it costs
Measured Dec 10 2026 on VidLab, the worked example in `examples/shipping-container-bunker` (59.8 s, 19 shots):

| step | model | price | example |
|---|---|---|---|
| cast sheet (the look every shot copies) | gpt-image-2, 2k, 9:16 | $0.03 | $0.03 |
| 19 stills + 10 redone | gpt-image-2, 2k | $0.03 each | $0.84 |
| 19 clips, 58 s | seedance-1.0-pro-fast, 720p, first frame | $0.03 a second | $1.74 |
| narration with word timings | ElevenLabs eleven_multilingual_v2, your key | ~1,050 characters a minute on your plan | (your plan) |
| captions, whips, camera moves, music, whooshes, cover, side by side | in code | $0 | $0 |
| **one 60 s video** | | | **$2.61** |

If every still lands first time it is about $2.35 a minute. Budget $3. Always print the quote first and say it to the
user before spending:
```
python3 S/scripts/shots.py quote runs/x/plan.json
```
(`S` = this skill's folder.) It lists the total on every video model it knows. `vl.py ... --quote` prices one call for
free. The pick, seedance-1.0-pro-fast 720p, kept the faces and the houses the same as the still and moved things like
real objects (cars stacked and crushed a container, a concrete block rose out of a lawn, a beach ball shot out of a
pool). wan-3.0 / wan-4-preview / gemini-omni also take an end frame (`--end`) when a shot must land on an exact picture,
at 1.7-2.3x the price.

## What you need
- ffmpeg, Python 3 with Pillow and numpy
- A VidLab API key (vidlab.ai) in `VIDLAB_API_KEY` (or the path of a file holding it in `VIDLAB_KEY_FILE`)
- An ElevenLabs API key in `ELEVENLABS_API_KEY` (elevenlabs.io, Profile, API keys). The free plan's 10,000 characters
  a month covers about 9 videos for testing. Posting for an app needs a paid plan for the commercial license.

Never write a key into the run folder or print it.

## The steps
One folder per video: `runs/<name>/`. Copy `S/plan.example.json` to `runs/<name>/plan.json`. Every paid call adds a line
to `runs/<name>/ledger.jsonl`.

### 1. Write the story (Claude, $0)
Read `prompts/story.md` first. It has the beat structure taken from the top videos and the rules. In short:
1. **Hook** = the whole video in one line: "If you [do the weird thing], you [get the surprising result]."
2. **Do it**: 1-2 lines of the plan going ahead. Second person ("you dig", "you pour").
3. **The foil**: a neighbor laughs, with one short quoted line.
4. **"But..."**: the first problem shows up as something you can see (a crack, a sag, water dropping).
5. **"You see,"**: the reason, with an everyday comparison ("like a parked truck", "like a beach ball in a pool").
6. **"So, you..."**: the fix. Then a second "But" and a second fix.
7. **"That's why..."**: the real-world fact this explains.
8. **Twist**: the last line pays off the foil or the hook. End on the line, no moral.

180-220 words for 55-65 s (the narrator runs about 3.4 words a second). Grade 3 words. Spell numbers out ("nine
high"). Every line must be something you can show. Check facts: the "That's why" line has to be true.
Save it as `runs/x/script.txt`, one sentence or two per line.

### 2. Narration ($0 on VidLab, ~1,050 ElevenLabs characters)
```
python3 S/scripts/voice.py --script runs/x/script.txt --out runs/x/vo
```
Default voice: Eric (calm, smooth, American, middle aged), the closest premade voice to the originals' narrator (about
155 Hz). `--voice <id>` for another. It writes `voice.mp3` and `words.json` (every word's start and end), which time
the cuts and the captions. The originals run 3.2-3.6 words a second: set `"tempo": 1.08` in the plan's `voice` block
to speed Eric up in the edit for free (no second take needed).

### 3. Shot list (Claude, $0)
Fill `plan.json`:
- `style`: the render look, the same words in every prompt. Ends with "no text, no letters, no numbers".
- `cutaway`: the cross-section words, added to every shot that says "cutaway" or "cross-section".
- `cast`: one line per character, prop and place (`HERO`, `NEIGHBOR`, `CONTAINER`, `SETTING`). `people` lists the
  humans, `props` the things that must NOT show up when a shot doesn't list them, `absent` what to say instead.
- `shots`: one per 1.5-5 s of narration. `say` = the exact words of the script it covers (all `say`s together must be
  the whole script, word for word). `image` = the still. `motion` = what moves in the clip. `cast` = who and what is in
  it. `"world": false` for analogy shots and far-away places (a cargo ship at sea, a beach ball in a pool).
About 60% of shots should be cutaways. Show the analogy literally (ten cars stacked on the lawn). Keep the camera at
the same height across a run of shots so the whips feel like one camera.
```
python3 S/scripts/shots.py quote runs/x/plan.json      # free: shot count, seconds of video, total on every model
```

### 4. Cast sheet, then one ref per character
```
python3 S/scripts/shots.py cast runs/x/plan.json        # $0.03 -> refs/cast.png
```
Look at it. gpt-image-2 usually draws everyone together in the setting instead of a plain sheet. That's fine and gives a
better look to copy, but **never use the whole sheet as the reference**: every shot then copies its layout (our first
batch had the neighbor in 13 of 18 shots, the hero twice in one frame and the container standing on the lawn when it
should be buried). Cut one ref per character instead (free):
```
python3 S/scripts/shots.py crop runs/x/plan.json --box HERO=30,610,320,1610 --box NEIGHBOR=320,690,660,1510 \
  --box CONTAINER=640,730,1120,1210 --box SETTING=0,180,1152,600
```
Boxes are pixels of `refs/cast.png`. Keep each box clean (no slice of the next person). A shot gets only the refs of
who is in it, plus "only X appears, each exactly once" and "there is NO container above ground" lines.

### 5. Stills
```
python3 S/scripts/shots.py images runs/x/plan.json --parallel 10        # $0.03 each, ~2.5 min for 19
python3 S/scripts/sheet.py runs/x/shots/s*.png --height 420 --cols 10 --out runs/x/stills_sheet.jpg
```
Look at the sheet. Redo a shot (`--only s04,s07`) if: someone is in it who shouldn't be, a person shows up twice, a
buried thing is above ground, there are letters anywhere, or the shot doesn't show its line. A "content_policy" fail
is not charged: reword (we lost one on rising water around a box) and run it again.

### 6. Clips
```
python3 S/scripts/shots.py clips runs/x/plan.json --only s03,s12       # test 2 first (~$0.15), look at them
python3 S/scripts/shots.py clips runs/x/plan.json --parallel 9         # the rest, ~2 min
python3 S/scripts/sheet.py runs/x/clips/s*.mp4 --fps 1 --height 300 --cols 16 --out runs/x/clips_sheet.jpg
```
Clip length = the shot's narration span rounded to the nearest second (2 s minimum). The edit stretches each clip to its
exact span. Redo a clip if a face melts, text appears, or the thing that should move doesn't.

### 7. Edit
```
python3 S/scripts/build.py runs/x/plan.json --preview   # half size, ~25 s: check the timing
python3 S/scripts/build.py runs/x/plan.json             # video.mp4 + cover.jpg + captions.json + mix.wav, ~50 s
python3 S/scripts/sheet.py runs/x/video.mp4 --fps 1 --height 420 --cols 12 --out runs/x/video_sheet.jpg
```
What it does, all in code:
- every clip stretched to its span, upscaled to 1080x1920, a slow push, pull or drift on each (8 moves in turn)
- a 3-frame motion-blur whip out and in on every cut (every third one vertical), like the originals' fast camera
- a punch-in halfway through any shot over 3.8 s, so nothing sits still
- captions: Arimo (an Arial/Helvetica twin) 80 px, white, soft dark shadow, centered at 69% height, 2 lines max, beats
  broken on commas and periods, never ending on "a", "the" or "your", a lone "So," joins the next beat
- sound (`sound.py`): the narration, a soft major-key pluck and pad bed 22 dB under it, a whoosh on every cut. $0,
  nothing to license. On TikTok you can add a trending sound at low volume in the app.
- `"cta": {"text": "Bunkr: link in bio", "seconds": 3.5}` in the plan adds a white pill near the top for the last
  seconds. Leave it out for a pure story (the originals have no CTA).

Look at the sheet and a few full-size frames. Captions must sit on the picture, never over a face.

### 8. Receipt and side by side
```
python3 S/scripts/shots.py receipt runs/x/plan.json
python3 S/scripts/side_by_side.py original.mp4 runs/x/video.mp4 --out runs/x/side_by_side.mp4 \
  --left "Viral original" --left-note "20M views" --right "Made with Claude" --right-note '$2.61' --blur 640,245,995,300
```
No gap, one black header, 1080x1070. `--blur` softens a watermark on the original (its own 1080x1920 pixels), `--hide`
paints it black. Use real numbers, rounded down, and the real spend from the receipt.

## Gotchas
- The whole-sheet reference leaks its layout into every shot. Crop one ref per character (step 4).
- Say where everyone is in every shot ("He is alone on the deck", "Nobody is outside"). Unlisted people appear otherwise.
- A buried thing needs "the container is only underground, never on the lawn" in the shot, or it stands next to the hole.
- Edit-style wording ("change the box to...") makes gpt-image-2 copy the ref's framing. Always "Make a NEW shot with its
  own camera angle".
- seedance-1.0-pro-fast takes a first frame only. For "the box drops INTO the hole and lands exactly here", use wan-3.0
  with `--end` (start + end frame).
- Short shots (under 2 s) still cost 2 s of video. Merge tiny lines into the shot before or after.
- The narration's word list must match the shots' `say` lines word for word: `shots.py` warns when they don't.
- No text in any prompt ever reaches the picture: every word on screen is drawn by `build.py`.

## Worked example
`examples/shipping-container-bunker/`: "If you bury a shipping container in your backyard, you get a secret bunker."
The roof sags in the first rain (a container is only strong at its four corners, and ten cars of wet dirt on top), concrete
walls, then the whole box floats up out of the lawn (a beach ball in a pool), strapped to a slab ("That's why the fuel
tanks under every gas station are strapped to concrete"), and the neighbor who called it a dumpster bangs on the hatch
in the tornado. 59.8 s, 19 shots, $2.61. `plan.json` has every setting, `script.txt` the story, `prompts/` every prompt
sent, `refs/` the cast, `stills_sheet.jpg`, `clips_sheet.jpg`, `video_sheet.jpg` what it looked like at each step,
`ledger.jsonl` and `cost.json` the receipt.

## Files
| file | what it does |
|---|---|
| `scripts/voice.py` | ElevenLabs narration + every word's timing |
| `scripts/shots.py` | the quote, the cast sheet, the ref crops, the stills, the clips (in parallel), the receipt |
| `scripts/vl.py` | VidLab: balance, free quotes, images (new or with refs), clips (first frame or start+end), the ledger |
| `scripts/build.py` | the edit: stretch, camera moves, whips, punch-ins, captions, CTA pill, cover |
| `scripts/sound.py` | the music bed and the whooshes, mixed under the narration |
| `scripts/sheet.py` | images or video frames in one sheet, to check by eye |
| `scripts/side_by_side.py` | the original and yours, no gap, black header |
| `prompts/story.md` | the beat structure, the rules, and how the top videos open |
| `prompts/ideas.md` | 24 story ideas ready to write |
| `plan.example.json` | the plan format, filled in for the example |

Fonts: Arimo (Apache 2.0) and Inter (SIL Open Font License), in `assets/fonts`.
