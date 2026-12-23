"""Self-Contained Mobile-First 60fps HTML Preview Builder."""
from __future__ import annotations

import base64
import html
import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional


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
    return {"width": int(st["width"]), "height": int(st["height"]), "duration": float(data["format"]["duration"])}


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
    aspect = f"{info['width']} / {info['height']}"
    with tempfile.TemporaryDirectory() as td:
        tmp_mp4 = Path(td) / "mobile.mp4"
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error", "-i", str(src),
                "-vf", f"scale=-2:'min({max_h},ih)':flags=lanczos", "-r", "60",
                "-c:v", "libx264", "-preset", "medium", "-crf", str(crf),
                "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k",
                "-movflags", "+faststart", str(tmp_mp4),
            ],
            check=True,
        )
        b64 = base64.b64encode(tmp_mp4.read_bytes()).decode("ascii")

    scenes_json = json.dumps(scenes or [], ensure_ascii=False)
    doc = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title>
<style>
body{{margin:0;padding:16px;background:#08090c;color:#f5f7fa;font-family:system-ui,sans-serif;display:flex;justify-content:center}}
.shell{{width:100%;max-width:440px;display:flex;flex-direction:column;gap:10px}}
video{{width:100%;aspect-ratio:{aspect};border-radius:18px;background:#000}}
.pills{{display:flex;flex-wrap:wrap;gap:6px}}
button{{background:#181d2a;color:#e2e8f0;border:1px solid #2b3449;border-radius:999px;padding:6px 12px;font-size:12px;cursor:pointer}}
</style></head><body><div class="shell">
<div><strong>{html.escape(title)}</strong><div style="opacity:.65;font-size:12px">{html.escape(subtitle)}</div></div>
<video id="v" controls playsinline src="data:video/mp4;base64,{b64}"></video>
<div class="pills" id="p"></div>
<script>const v=document.getElementById('v'),p=document.getElementById('p');
for(const s of {scenes_json}){{const b=document.createElement('button');b.textContent=s.label;b.onclick=()=>{{v.currentTime=s.t;v.play();}};p.appendChild(b);}}
</script></div></body></html>"""
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(doc, encoding="utf-8")
    return dst
