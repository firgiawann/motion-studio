# The Claude 3D explainer reel skill (Zack D Films style)

One Claude skill, `explainer3d-reel`, that makes the viral 3D "what happens if" story reel: a calm narrator, clean 3D
cutaway scenes, white captions, a fast camera whip on every cut, a neighbor who laughs, a real "That's why" fact and a
twist at the end. Give Claude a topic ("bury a shipping container as a bunker") and optionally your app for a call to
action. It writes the story in the format's beat structure, makes a cast sheet and 15-20 matching 3D stills, animates
each one, records the narration with word timings, and edits everything in code. 1080x1920 with sound, about a minute.

## Install (Claude Code)
1. Unzip.
2. Move the folder into `~/.claude/skills/`:
   ```bash
   mv explainer3d-reel ~/.claude/skills/
   ```

## Use it
Open Claude Code in an empty folder and say:
"Use the explainer3d-reel skill: if you put a pool on your roof, you get a sky pool."

## What it needs
- ffmpeg, Python 3 with Pillow and numpy
- A VidLab API key in `VIDLAB_API_KEY` (vidlab.ai): the stills and the clips
- An ElevenLabs API key in `ELEVENLABS_API_KEY` (elevenlabs.io): the narration

## What it costs
About $2.60 for a 60 second video on VidLab, plus about 1,050 characters of your ElevenLabs plan. The example in
`examples/shipping-container-bunker` cost $2.61: 1 cast sheet and 29 stills on gpt-image-2 ($0.87, 10 of them redone),
58 seconds of Seedance 1.0 Pro Fast 720p ($1.74). Captions, camera moves, whips, music, whooshes and the side by side
are made in code for $0. It prints the quote before it spends anything.

Fonts: Arimo (Apache 2.0) and Inter (SIL Open Font License), see assets/fonts.
