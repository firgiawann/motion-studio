#!/usr/bin/env python3
"""
Self-Contained Mobile-First 60fps HTML Preview Builder.

Takes any rendered MP4 video and optional JSON scene chapters, transcodes a crisp
mobile-sized 60fps stream (default max height 720p, CRF 27, AAC 96k, < 4 MB),
and embeds it as base64 into a single dark iOS Liquid Glass HTML preview page
with touch scrubber, play/pause, -2s/+2s, audio/mute, speed toggle, and chapter pills.

Usage:
  python3 mobile_preview_builder.py input.mp4 output.html \\
      --title "My Edit" --subtitle "1080p60 Preview" --scenes scenes.json

Optional scenes.json format:
  [
    {"label": "S1 Pinterest", "t": 0.40, "cycle": 1},
    {"label": "S2 iMessage", "t": 2.08, "cycle": 1},
    {"label": "S11 Outro", "t": 26.60, "cycle": 2}
  ]
"""
from __future__ import annotations

import argparse
import base64
import html
import json
import subprocess
import tempfile
from pathlib import Path
from typing import List, Dict, Any


def probe_video(mp4_path: Path) -> Dict[str, Any]:
    out = subprocess.run(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height,r_frame_rate:format=duration",
            "-of", "json", str(mp4_path),
        ],
        capture_output=True, text=True, check=True,
    )
    data = json.loads(out.stdout)
    st = data["streams"][0]
    w = int(st["width"])
    h = int(st["height"])
    dur = float(data["format"]["duration"])
    return {"width": w, "height": h, "duration": dur}


def transcode_mobile_mp4(src: Path, dst: Path, max_h: int = 720, crf: int = 27, fps: int = 60) -> None:
    vf = f"scale=-2:'min({max_h},ih)':flags=lanczos"
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error", "-i", str(src),
            "-vf", vf, "-r", str(fps),
            "-c:v", "libx264", "-preset", "medium", "-crf", str(crf),
            "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "96k",
            "-movflags", "+faststart", str(dst),
        ],
        check=True,
    )


def build_mobile_preview_html(
    mp4_path: Path,
    out_html: Path,
    title: str = "Motion Preview",
    subtitle: str = "60fps Mobile Preview",
    scenes: List[Dict[str, Any]] | None = None,
    max_h: int = 720,
    crf: int = 27,
) -> Path:
    info = probe_video(mp4_path)
    aspect = f"{info['width']} / {info['height']}"
    scenes_list = scenes or []

    with tempfile.TemporaryDirectory() as td:
        tmp_mp4 = Path(td) / "mobile.mp4"
        transcode_mobile_mp4(mp4_path, tmp_mp4, max_h=max_h, crf=crf, fps=60)
        b64_vid = base64.b64encode(tmp_mp4.read_bytes()).decode("ascii")

    safe_title = html.escape(title)
    safe_sub = html.escape(subtitle)
    scenes_json = json.dumps(scenes_list, ensure_ascii=False)

    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no" />
<title>{safe_title}</title>
<style>
  :root {{
    --bg: #08090c;
    --glass: rgba(255, 255, 255, 0.08);
    --border: rgba(255, 255, 255, 0.14);
    --text: #f5f7fa;
    --muted: rgba(245, 247, 250, 0.62);
    --accent: #38bdf8;
  }}
  * {{ box-sizing: border-box; -webkit-tap-highlight-color: transparent; }}
  body {{
    margin: 0; padding: 14px 12px 24px;
    background: radial-gradient(circle at 50% 0%, #151926 0%, var(--bg) 65%);
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "Segoe UI", Roboto, sans-serif;
    display: flex; flex-direction: column; align-items: center; min-height: 100vh;
  }}
  .shell {{ width: 100%; max-width: 440px; display: flex; flex-direction: column; gap: 12px; }}
  .hdr {{ display: flex; justify-content: space-between; align-items: center; padding: 0 4px; }}
  .hdr h1 {{ font-size: 16px; font-weight: 650; margin: 0; letter-spacing: -0.01em; }}
  .hdr p {{ font-size: 12px; color: var(--muted); margin: 2px 0 0; }}
  .badge {{
    font-size: 11px; font-weight: 600; padding: 4px 9px; border-radius: 999px;
    background: var(--glass); border: 1px solid var(--border); color: var(--accent);
  }}
  .stage {{
    position: relative; width: 100%; aspect-ratio: {aspect};
    border-radius: 22px; overflow: hidden; background: #000;
    border: 1px solid var(--border); box-shadow: 0 22px 55px rgba(0,0,0,0.55);
  }}
  video {{ width: 100%; height: 100%; object-fit: cover; display: block; }}
  .controls {{
    background: var(--glass); backdrop-filter: blur(22px); -webkit-backdrop-filter: blur(22px);
    border: 1px solid var(--border); border-radius: 20px; padding: 12px 14px;
    display: flex; flex-direction: column; gap: 10px;
  }}
  .scrub-row {{ display: flex; align-items: center; gap: 10px; }}
  .time {{ font-size: 11px; font-variant-numeric: tabular-nums; color: var(--muted); min-width: 38px; }}
  input[type=range] {{ flex: 1; accent-color: var(--accent); height: 4px; cursor: pointer; }}
  .btn-row {{ display: flex; justify-content: space-between; align-items: center; gap: 6px; }}
  button {{
    background: rgba(255,255,255,0.09); color: var(--text); border: 1px solid var(--border);
    border-radius: 12px; padding: 8px 12px; font-size: 13px; font-weight: 600; cursor: pointer;
  }}
  button.primary {{ background: var(--accent); color: #051019; border-color: transparent; flex: 1; }}
  button:active {{ transform: scale(0.96); }}
  .chapters {{
    display: flex; gap: 6px; overflow-x: auto; padding-bottom: 4px;
    scrollbar-width: none;
  }}
  .chapters::-webkit-scrollbar {{ display: none; }}
  .chip {{
    white-space: nowrap; font-size: 12px; padding: 6px 11px; border-radius: 999px;
    background: var(--glass); border: 1px solid var(--border); color: var(--muted);
  }}
  .chip.active {{ background: rgba(56,189,248,0.18); border-color: var(--accent); color: var(--text); }}
</style>
</head>
<body>
  <div class="shell">
    <div class="hdr">
      <div><h1>{safe_title}</h1><p>{safe_sub}</p></div>
      <span class="badge">60 FPS</span>
    </div>
    <div class="stage">
      <video id="vid" playsinline webkit-playsinline loop preload="auto"
             src="data:video/mp4;base64,{b64_vid}"></video>
    </div>
    <div class="controls">
      <div class="scrub-row">
        <span class="time" id="tCur">0:00</span>
        <input id="scrub" type="range" min="0" max="1000" value="0" />
        <span class="time" id="tDur">0:00</span>
      </div>
      <div class="btn-row">
        <button id="bBack">-2s</button>
        <button id="bPlay" class="primary">Play</button>
        <button id="bFwd">+2s</button>
        <button id="bMute">Sound</button>
        <button id="bSpd">1x</button>
      </div>
    </div>
    <div class="chapters" id="chapters"></div>
  </div>
<script>
  const vid = document.getElementById('vid');
  const scrub = document.getElementById('scrub');
  const tCur = document.getElementById('tCur');
  const tDur = document.getElementById('tDur');
  const bPlay = document.getElementById('bPlay');
  const bMute = document.getElementById('bMute');
  const bSpd = document.getElementById('bSpd');
  const chaptersEl = document.getElementById('chapters');
  const scenes = {scenes_json};
  const speeds = [0.5, 1.0, 1.25];
  let spdIdx = 1;
  let dragging = false;

  const fmt = (s) => {{
    const m = Math.floor(s / 60);
    const r = Math.floor(s % 60);
    return `${{m}}:${{String(r).padStart(2, '0')}}`;
  }};

  const chips = scenes.map((sc) => {{
    const btn = document.createElement('button');
    btn.className = 'chip';
    btn.textContent = sc.label;
    btn.onclick = () => {{ vid.currentTime = sc.t; vid.play(); }};
    chaptersEl.appendChild(btn);
    return {{ sc, btn }};
  }});

  vid.addEventListener('loadedmetadata', () => {{
    tDur.textContent = fmt(vid.duration || 0);
  }});
  vid.addEventListener('play', () => {{ bPlay.textContent = 'Pause'; }});
  vid.addEventListener('pause', () => {{ bPlay.textContent = 'Play'; }});
  vid.addEventListener('timeupdate', () => {{
    if (!dragging && vid.duration) {{
      scrub.value = Math.round((vid.currentTime / vid.duration) * 1000);
      tCur.textContent = fmt(vid.currentTime);
    }}
    let activeIdx = -1;
    for (let i = 0; i < chips.length; i++) {{
      if (vid.currentTime >= chips[i].sc.t) activeIdx = i;
    }}
    chips.forEach((c, i) => c.btn.classList.toggle('active', i === activeIdx));
  }});

  scrub.addEventListener('input', () => {{
    dragging = true;
    if (vid.duration) {{
      vid.currentTime = (Number(scrub.value) / 1000) * vid.duration;
      tCur.textContent = fmt(vid.currentTime);
    }}
  }});
  scrub.addEventListener('change', () => {{ dragging = false; }});

  bPlay.onclick = () => (vid.paused ? vid.play() : vid.pause());
  document.getElementById('bBack').onclick = () => {{ vid.currentTime = Math.max(0, vid.currentTime - 2); }};
  document.getElementById('bFwd').onclick = () => {{ vid.currentTime = Math.min(vid.duration || 0, vid.currentTime + 2); }};
  bMute.onclick = () => {{ vid.muted = !vid.muted; bMute.textContent = vid.muted ? 'Muted' : 'Sound'; }};
  bSpd.onclick = () => {{
    spdIdx = (spdIdx + 1) % speeds.length;
    vid.playbackRate = speeds[spdIdx];
    bSpd.textContent = speeds[spdIdx] + 'x';
  }};
  vid.onclick = () => (vid.paused ? vid.play() : vid.pause());
</script>
</body>
</html>
"""
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(doc, encoding="utf-8")
    return out_html


def _cli() -> None:
    ap = argparse.ArgumentParser(description="Build self-contained mobile 60fps HTML preview")
    ap.add_argument("input_mp4", type=Path)
    ap.add_argument("output_html", type=Path)
    ap.add_argument("--title", default="Motion Preview")
    ap.add_argument("--subtitle", default="60fps Mobile Preview")
    ap.add_argument("--scenes", type=Path, help="Optional JSON file with chapter markers")
    ap.add_argument("--max-height", type=int, default=720)
    ap.add_argument("--crf", type=int, default=27)
    args = ap.parse_args()

    scenes = json.loads(args.scenes.read_text(encoding="utf-8")) if args.scenes else None
    out = build_mobile_preview_html(
        args.input_mp4, args.output_html,
        title=args.title, subtitle=args.subtitle,
        scenes=scenes, max_h=args.max_height, crf=args.crf,
    )
    size_mb = out.stat().st_size / (1024 * 1024)
    print(f"[OK] Built mobile HTML preview ({size_mb:.2f} MB) -> {out}")


if __name__ == "__main__":
    _cli()
