"""Self-Contained Motion Studio Web Preview Shell Builder."""
from __future__ import annotations

import base64
from fractions import Fraction
import html
import json
import math
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional


def _parse_fps(raw: Any, default: float = 30.0) -> float:
    if raw is None:
        return default
    text = str(raw).strip()
    if not text or text in {"0/0", "N/A"}:
        return default
    try:
        val = float(Fraction(text))
        return round(val, 3) if val > 0 else default
    except (ValueError, ZeroDivisionError):
        return default


def probe_video(mp4_path: Path) -> Dict[str, Any]:
    out = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height,r_frame_rate:format=duration",
            "-of",
            "json",
            str(mp4_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(out.stdout)
    st = data["streams"][0]
    width = int(st["width"])
    height = int(st["height"])
    duration = float(data["format"]["duration"])
    fps = _parse_fps(st.get("r_frame_rate"), default=30.0)
    return {
        "width": width,
        "height": height,
        "duration": duration,
        "fps": fps,
    }


def _shell_max_width(width: int, height: int) -> str:
    ratio = width / max(1, height)
    if ratio >= 1.2:
        return "920px"
    if ratio >= 0.85:
        return "600px"
    if ratio >= 0.65:
        return "520px"
    return "440px"


def _aspect_label(width: int, height: int) -> str:
    g = math.gcd(max(1, width), max(1, height))
    aw, ah = width // g, height // g
    if aw > 32 or ah > 32:
        return f"{width / max(1, height):.2f}:1"
    return f"{aw}:{ah}"


def _format_fps_badge(fps: float) -> str:
    if abs(fps - round(fps)) < 0.01:
        return f"{int(round(fps))}fps"
    return f"{fps:.2f}fps"


def build_mobile_preview_html(
    mp4_path: str | Path,
    out_html: str | Path,
    title: str = "Motion Studio Preview",
    subtitle: str = "60fps Mobile Preview",
    scenes: Optional[List[Dict[str, Any]]] = None,
    max_h: int = 720,
    crf: int = 27,
) -> Path:
    src = Path(mp4_path)
    dst = Path(out_html)
    info = probe_video(src)
    width = info["width"]
    height = info["height"]
    duration = info["duration"]
    fps = info["fps"]
    aspect = f"{width} / {height}"
    shell_max_w = _shell_max_width(width, height)
    meta_text = f"{width}×{height} · {_aspect_label(width, height)} · {_format_fps_badge(fps)}"

    with tempfile.TemporaryDirectory() as td:
        tmp_mp4 = Path(td) / "preview.mp4"
        cmd = [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(src),
            "-vf",
            f"scale=-2:'min({max_h},ih)':flags=lanczos",
        ]
        if fps > 60.5:
            cmd.extend(["-r", "60"])
            fps = 60.0
        cmd.extend(
            [
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                str(crf),
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "96k",
                "-movflags",
                "+faststart",
                str(tmp_mp4),
            ]
        )
        subprocess.run(cmd, check=True)
        b64 = base64.b64encode(tmp_mp4.read_bytes()).decode("ascii")

    normalized_scenes: List[Dict[str, Any]] = []
    for idx, item in enumerate(scenes or []):
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or item.get("name") or item.get("title") or f"Scene {idx + 1}")
        t_val = item.get("t", item.get("time", item.get("start", 0.0)))
        try:
            t_float = max(0.0, float(t_val))
        except (TypeError, ValueError):
            t_float = 0.0
        normalized_scenes.append({"label": label, "t": t_float})

    scenes_json = json.dumps(normalized_scenes, ensure_ascii=False).replace("</", "<\\/")
    total_frames_init = max(1, int(round(duration * fps)))
    dur_mins = int(duration // 60)
    dur_rem = duration - dur_mins * 60
    init_timecode = f"00:00.00 / {dur_mins:02d}:{dur_rem:05.2f}"
    init_frames = f"f=0 / {total_frames_init}"

    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title>
<style>
:root {{
  --bg-0: #06070a;
  --bg-1: #0d1018;
  --glass-bg: rgba(17, 21, 31, 0.78);
  --glass-border: rgba(255, 255, 255, 0.09);
  --glass-highlight: rgba(255, 255, 255, 0.05);
  --text-primary: #f3f6fc;
  --text-muted: rgba(226, 232, 240, 0.62);
  --accent: #60a5fa;
  --accent-soft: rgba(96, 165, 250, 0.18);
  --accent-border: rgba(96, 165, 250, 0.48);
  --btn-bg: rgba(255, 255, 255, 0.045);
  --btn-hover: rgba(255, 255, 255, 0.1);
  --shell-max-w: {shell_max_w};
}}
* {{ box-sizing: border-box; }}
html, body {{
  margin: 0;
  padding: 0;
  min-height: 100%;
  background:
    radial-gradient(900px 520px at 50% -10%, rgba(56, 102, 198, 0.16), transparent 65%),
    radial-gradient(640px 440px at 85% 100%, rgba(30, 64, 175, 0.12), transparent 65%),
    linear-gradient(180deg, var(--bg-1) 0%, var(--bg-0) 100%);
  color: var(--text-primary);
  font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif;
  -webkit-font-smoothing: antialiased;
}}
body {{
  display: flex;
  justify-content: center;
  align-items: flex-start;
  padding: 20px 14px 28px;
}}
.shell {{
  width: min(100%, var(--shell-max-w));
  display: flex;
  flex-direction: column;
  gap: 12px;
}}
.shell-header {{
  display: flex;
  justify-content: space-between;
  align-items: flex-end;
  gap: 12px;
  padding: 2px 4px;
}}
.title-group {{
  min-width: 0;
}}
.title {{
  margin: 0;
  font-size: 15px;
  font-weight: 600;
  letter-spacing: -0.01em;
  color: var(--text-primary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}}
.subtitle {{
  margin-top: 2px;
  font-size: 12px;
  color: var(--text-muted);
}}
.meta-pill {{
  flex-shrink: 0;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 11px;
  color: var(--text-muted);
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid var(--glass-border);
  border-radius: 999px;
  padding: 4px 10px;
  font-variant-numeric: tabular-nums;
}}
.video-stage {{
  width: 100%;
  display: flex;
  justify-content: center;
  align-items: center;
  background: #030406;
  border-radius: 18px;
  overflow: hidden;
  border: 1px solid var(--glass-border);
  box-shadow: 0 24px 60px rgba(0, 0, 0, 0.56);
}}
.video-stage video {{
  display: block;
  width: 100%;
  height: auto;
  max-height: 70vh;
  aspect-ratio: {aspect};
  object-fit: contain;
  background: #000;
  cursor: pointer;
}}
.studio-toolbar {{
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px 14px;
  border-radius: 16px;
  background: var(--glass-bg);
  border: 1px solid var(--glass-border);
  box-shadow: inset 0 1px 0 var(--glass-highlight), 0 16px 36px rgba(0, 0, 0, 0.38);
  backdrop-filter: blur(18px);
  -webkit-backdrop-filter: blur(18px);
}}
.scrubber-row {{
  display: flex;
  align-items: center;
  gap: 10px;
}}
.scrubber {{
  -webkit-appearance: none;
  appearance: none;
  width: 100%;
  height: 6px;
  border-radius: 999px;
  background: linear-gradient(90deg, var(--accent) var(--pct, 0%), rgba(255, 255, 255, 0.14) var(--pct, 0%));
  outline: none;
  cursor: pointer;
}}
.scrubber::-webkit-slider-thumb {{
  -webkit-appearance: none;
  appearance: none;
  width: 14px;
  height: 14px;
  border-radius: 50%;
  background: #f8fafc;
  border: 2px solid var(--accent);
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.5);
  cursor: pointer;
}}
.scrubber::-moz-range-thumb {{
  width: 14px;
  height: 14px;
  border-radius: 50%;
  background: #f8fafc;
  border: 2px solid var(--accent);
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.5);
  cursor: pointer;
}}
.controls-row {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}}
.transport-group,
.utility-group {{
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}}
.readout-group {{
  display: flex;
  align-items: center;
  gap: 10px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  color: var(--text-primary);
}}
.frame-readout {{
  color: var(--text-muted);
}}
.ctrl-btn {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  height: 30px;
  padding: 0 10px;
  border-radius: 9px;
  border: 1px solid var(--glass-border);
  background: var(--btn-bg);
  color: var(--text-primary);
  font-family: inherit;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: background 120ms ease, border-color 120ms ease, color 120ms ease;
}}
.ctrl-btn:hover {{
  background: var(--btn-hover);
  border-color: rgba(255, 255, 255, 0.18);
}}
.ctrl-btn:focus-visible {{
  outline: 2px solid var(--accent);
  outline-offset: 1px;
}}
.ctrl-btn.is-primary {{
  min-width: 38px;
  padding: 0 11px;
  background: var(--accent-soft);
  border-color: var(--accent-border);
}}
.ctrl-btn.is-active {{
  background: var(--accent-soft);
  border-color: var(--accent-border);
  color: #dbeafe;
}}
.speed-group {{
  display: inline-flex;
  align-items: center;
  padding: 2px;
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.035);
  border: 1px solid var(--glass-border);
  gap: 2px;
}}
.speed-btn {{
  height: 24px;
  padding: 0 8px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: var(--text-muted);
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 11px;
  cursor: pointer;
  transition: background 120ms ease, color 120ms ease;
}}
.speed-btn:hover {{
  color: var(--text-primary);
}}
.speed-btn.is-active {{
  background: var(--accent-soft);
  color: #dbeafe;
}}
.scene-pills {{
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  padding-top: 8px;
  border-top: 1px solid rgba(255, 255, 255, 0.07);
}}
.scene-pills:empty {{
  display: none;
}}
.scene-pill {{
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 28px;
  padding: 0 11px;
  border-radius: 999px;
  border: 1px solid var(--glass-border);
  background: var(--btn-bg);
  color: var(--text-primary);
  font-size: 12px;
  cursor: pointer;
  transition: background 120ms ease, border-color 120ms ease;
}}
.scene-pill:hover {{
  background: var(--btn-hover);
}}
.scene-pill.is-active {{
  background: var(--accent-soft);
  border-color: var(--accent-border);
  color: #dbeafe;
}}
.scene-pill-time {{
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 11px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}}
@media (max-width: 520px) {{
  body {{ padding: 12px 10px 20px; }}
  .shell-header {{ flex-direction: column; align-items: flex-start; gap: 6px; }}
  .controls-row {{ justify-content: flex-start; }}
}}
</style>
</head>
<body>
<main class="shell">
  <header class="shell-header">
    <div class="title-group">
      <h1 class="title">{html.escape(title)}</h1>
      <div class="subtitle">{html.escape(subtitle)}</div>
    </div>
    <div class="meta-pill">{html.escape(meta_text)}</div>
  </header>

  <section class="video-stage" aria-label="Video preview canvas">
    <video id="v" playsinline preload="auto" loop src="data:video/mp4;base64,{b64}"></video>
  </section>

  <section class="studio-toolbar" aria-label="Studio playback controls">
    <div class="scrubber-row">
      <input id="scrubber" class="scrubber" type="range" min="0" max="{duration:.6f}" step="0.001" value="0" aria-label="Timeline scrubber">
    </div>

    <div class="controls-row">
      <div class="transport-group">
        <button id="btn-play" class="ctrl-btn is-primary" type="button" aria-label="Play or pause (Space)" title="Play / Pause (Space)">
          <svg id="icon-play" width="13" height="13" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><path d="M4 2.5L13.5 8L4 13.5V2.5Z"/></svg>
          <svg id="icon-pause" width="13" height="13" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true" style="display:none"><rect x="3.5" y="2.5" width="3.2" height="11" rx="0.8"/><rect x="9.3" y="2.5" width="3.2" height="11" rx="0.8"/></svg>
        </button>
        <button id="btn-prev-frame" class="ctrl-btn" type="button" title="Step back 1 frame (Left Arrow)">-1f</button>
        <button id="btn-next-frame" class="ctrl-btn" type="button" title="Step forward 1 frame (Right Arrow)">+1f</button>
        <div class="readout-group">
          <span id="timecode">{init_timecode}</span>
          <span id="frame-counter" class="frame-readout">{init_frames}</span>
        </div>
      </div>

      <div class="utility-group">
        <div class="speed-group" role="group" aria-label="Playback speed">
          <button class="speed-btn" type="button" data-rate="0.25">0.25x</button>
          <button class="speed-btn" type="button" data-rate="0.5">0.5x</button>
          <button class="speed-btn is-active" type="button" data-rate="1">1x</button>
        </div>
        <button id="btn-loop" class="ctrl-btn is-active" type="button" aria-pressed="true" title="Toggle loop">
          <svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M11.5 2.5L13.5 4.5L11.5 6.5"/><path d="M3 8V6.5C3 5.4 3.9 4.5 5 4.5H13.5"/><path d="M4.5 13.5L2.5 11.5L4.5 9.5"/><path d="M13 8V9.5C13 10.6 12.1 11.5 11 11.5H2.5"/></svg>
          <span>Loop</span>
        </button>
      </div>
    </div>

    <div class="scene-pills" id="scene-pills" aria-label="Scene jump markers"></div>
  </section>
</main>

<script>
(() => {{
  const FPS = {fps:.6f};
  const PROBED_DUR = {duration:.6f};
  const SCENES = {scenes_json};

  const v = document.getElementById('v');
  const scrubber = document.getElementById('scrubber');
  const btnPlay = document.getElementById('btn-play');
  const iconPlay = document.getElementById('icon-play');
  const iconPause = document.getElementById('icon-pause');
  const btnPrev = document.getElementById('btn-prev-frame');
  const btnNext = document.getElementById('btn-next-frame');
  const btnLoop = document.getElementById('btn-loop');
  const timecodeEl = document.getElementById('timecode');
  const frameEl = document.getElementById('frame-counter');
  const pillsEl = document.getElementById('scene-pills');
  const speedBtns = Array.from(document.querySelectorAll('.speed-btn'));

  let rafId = null;
  let isScrubbing = false;

  function getDur() {{
    return Number.isFinite(v.duration) && v.duration > 0 ? v.duration : PROBED_DUR;
  }}

  function fmtTime(sec) {{
    const s = Math.max(0, Number.isFinite(sec) ? sec : 0);
    const mins = Math.floor(s / 60);
    const rem = s - mins * 60;
    return String(mins).padStart(2, '0') + ':' + rem.toFixed(2).padStart(5, '0');
  }}

  function syncPlayState() {{
    const playing = !v.paused && !v.ended;
    iconPlay.style.display = playing ? 'none' : 'block';
    iconPause.style.display = playing ? 'block' : 'none';
  }}

  function updateReadouts(curOverride) {{
    const dur = getDur();
    const cur = curOverride !== undefined ? curOverride : (Number.isFinite(v.currentTime) ? v.currentTime : 0);
    const pct = dur > 0 ? Math.min(100, Math.max(0, (cur / dur) * 100)) : 0;
    scrubber.max = dur.toFixed(6);
    if (!isScrubbing) {{
      scrubber.value = cur.toFixed(6);
    }}
    scrubber.style.setProperty('--pct', pct.toFixed(3) + '%');

    const totalFrames = Math.max(1, Math.round(dur * FPS));
    const curFrame = Math.min(totalFrames, Math.max(0, Math.round(cur * FPS)));
    timecodeEl.textContent = fmtTime(cur) + ' / ' + fmtTime(dur);
    frameEl.textContent = 'f=' + curFrame + ' / ' + totalFrames;

    if (SCENES.length) {{
      let activeIdx = 0;
      for (let i = 0; i < SCENES.length; i++) {{
        if (cur + 0.001 >= SCENES[i].t) activeIdx = i;
      }}
      const pills = pillsEl.children;
      for (let i = 0; i < pills.length; i++) {{
        pills[i].classList.toggle('is-active', i === activeIdx);
      }}
    }}
  }}

  function tick() {{
    updateReadouts();
    if (!v.paused && !v.ended) {{
      rafId = requestAnimationFrame(tick);
    }} else {{
      rafId = null;
    }}
  }}

  function togglePlay() {{
    if (v.paused || v.ended) {{
      v.play().catch(() => {{}});
    }} else {{
      v.pause();
    }}
  }}

  function stepFrame(delta) {{
    v.pause();
    const dur = getDur();
    const next = Math.min(dur, Math.max(0, v.currentTime + (delta / FPS)));
    v.currentTime = next;
    updateReadouts(next);
  }}

  btnPlay.addEventListener('click', togglePlay);
  v.addEventListener('click', togglePlay);
  btnPrev.addEventListener('click', () => stepFrame(-1));
  btnNext.addEventListener('click', () => stepFrame(1));

  btnLoop.addEventListener('click', () => {{
    v.loop = !v.loop;
    btnLoop.classList.toggle('is-active', v.loop);
    btnLoop.setAttribute('aria-pressed', String(v.loop));
  }});

  speedBtns.forEach((btn) => {{
    btn.addEventListener('click', () => {{
      const rate = parseFloat(btn.dataset.rate || '1');
      v.playbackRate = rate;
      speedBtns.forEach((b) => b.classList.toggle('is-active', b === btn));
    }});
  }});

  scrubber.addEventListener('input', () => {{
    isScrubbing = true;
    const t = parseFloat(scrubber.value || '0');
    v.currentTime = t;
    updateReadouts(t);
  }});
  scrubber.addEventListener('change', () => {{
    isScrubbing = false;
    updateReadouts();
  }});

  v.addEventListener('loadedmetadata', () => updateReadouts());
  v.addEventListener('timeupdate', () => updateReadouts());
  v.addEventListener('seeked', () => updateReadouts());
  v.addEventListener('play', () => {{
    syncPlayState();
    if (!rafId) rafId = requestAnimationFrame(tick);
  }});
  v.addEventListener('pause', () => {{
    syncPlayState();
    updateReadouts();
  }});
  v.addEventListener('ended', () => {{
    syncPlayState();
    updateReadouts();
  }});

  document.addEventListener('keydown', (e) => {{
    const tag = (e.target && e.target.tagName) ? e.target.tagName.toLowerCase() : '';
    if (tag === 'textarea' || (tag === 'input' && e.target !== scrubber)) return;
    if (e.code === 'Space') {{
      e.preventDefault();
      togglePlay();
    }} else if (e.code === 'ArrowLeft') {{
      e.preventDefault();
      stepFrame(-1);
    }} else if (e.code === 'ArrowRight') {{
      e.preventDefault();
      stepFrame(1);
    }}
  }});

  for (const s of SCENES) {{
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'scene-pill';
    const lbl = document.createElement('span');
    lbl.textContent = s.label;
    const ts = document.createElement('span');
    ts.className = 'scene-pill-time';
    ts.textContent = fmtTime(s.t);
    btn.appendChild(lbl);
    btn.appendChild(ts);
    btn.addEventListener('click', () => {{
      v.currentTime = s.t;
      updateReadouts(s.t);
      v.play().catch(() => {{}});
    }});
    pillsEl.appendChild(btn);
  }}

  syncPlayState();
  updateReadouts(0);
}})();
</script>
</body>
</html>
"""
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(doc, encoding="utf-8")
    return dst
