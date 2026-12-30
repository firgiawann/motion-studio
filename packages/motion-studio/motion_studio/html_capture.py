"""Deterministic 1:1 HTML/CSS/Canvas -> MP4 Capture via Headless Chrome CDP.

Drives any HTML stage exposing `window.setT(tSec)` (and optionally `window.__READY__`)
frame-by-frame through Chrome Headless SwiftShader and pipes directly into FFmpeg.
Supports:
- Exact dimensions, scale, FPS, CRF, and `-video_track_timescale 90000`
- Optional external audio track with exact duration alignment (no silent `-shortest` truncation)
- Post-process modes: `clean-frame` vs `finished-35mm`
- Audio outro modes: `standard` vs `muffled-680hz` (dreamy 680Hz low-pass fade over final 1.5s)
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import functools
import http.server
import json
import math
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from typing import Optional

from .doctor import find_chrome


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        pass


def build_audio_filter(duration_sec: float, post_process: str, outro_audio: str) -> str:
    """Build exact FFmpeg audio filtergraph aligned to `duration_sec`."""
    dur = max(0.2, float(duration_sec))
    fade_len = min(1.2, dur * 0.35)
    fade_start = max(0.0, dur - fade_len)

    if outro_audio == "muffled-680hz":
        # Smooth dry -> 680Hz low-pass muffled transition over the final 1.5s + gentle fade-out
        muf_len = min(1.5, dur * 0.45)
        muf_start = max(0.0, dur - muf_len)
        return (
            f"atrim=0:{dur:.4f},asetpts=PTS-STARTPTS,"
            f"lowpass=f=680:enable='gte(t,{muf_start:.4f})',"
            f"afade=t=out:st={fade_start:.4f}:d={fade_len:.4f}"
        )

    if post_process == "finished-35mm":
        return f"atrim=0:{dur:.4f},asetpts=PTS-STARTPTS,afade=t=out:st={fade_start:.4f}:d={fade_len:.4f}"

    return f"atrim=0:{dur:.4f},asetpts=PTS-STARTPTS"


def build_video_filter(post_process: str) -> Optional[str]:
    if post_process == "finished-35mm":
        return "eq=contrast=1.05:saturation=0.92:brightness=-0.01,noise=alls=6:allf=t+u,vignette=PI/4.8"
    return None


def posterize_bucket(t_sec: float, posterize_fps: float) -> Optional[int]:
    """Return quantized bucket `floor(t_sec * posterize_fps)` when posterize_fps > 0, else None."""
    if posterize_fps <= 0.0:
        return None
    return int(math.floor(float(t_sec) * float(posterize_fps) + 1e-9))


def should_capture_frame(
    t_sec: float,
    last_bucket: Optional[int],
    posterize_fps: float,
) -> tuple[bool, Optional[int]]:
    """Return (need_capture, current_bucket) for posterized JPEG frame reuse."""
    bucket = posterize_bucket(t_sec, posterize_fps)
    if bucket is None:
        return True, None
    if last_bucket is not None and bucket == last_bucket:
        return False, bucket
    return True, bucket


async def _capture_html_to_mp4(
    url: str,
    out_mp4: Path,
    *,
    width: int,
    height: int,
    fps: int,
    duration_sec: float,
    scale: float = 1.0,
    crf: int = 18,
    audio_path: Optional[Path] = None,
    post_process: str = "clean-frame",
    outro_audio: str = "standard",
    posterize_fps: float = 0.0,
) -> dict:
    import websockets

    chrome = find_chrome()
    if not chrome:
        raise RuntimeError("Chrome/Chromium binary not found for HTML stage capture.")
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg binary not found on PATH.")

    # Compute even scaled capture dimensions
    eff_w = max(64, int(round(width * scale)) & ~1)
    eff_h = max(64, int(round(height * scale)) & ~1)
    total_frames = max(1, int(round(duration_sec * fps)))
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    cdp_port = _free_port()
    with tempfile.TemporaryDirectory(prefix="ms-htmlcap-", ignore_cleanup_errors=True) as profile:
        flags = [
            chrome,
            "--headless=new",
            "--no-sandbox",
            "--mute-audio",
            "--hide-scrollbars",
            "--no-first-run",
            "--no-default-browser-check",
            "--force-device-scale-factor=1",
            "--disable-background-timer-throttling",
            f"--remote-debugging-port={cdp_port}",
            f"--user-data-dir={profile}",
            f"--window-size={width},{height}",
            "--use-angle=swiftshader",
            "--enable-unsafe-swiftshader",
            "--ignore-gpu-blocklist",
            "about:blank",
        ]
        proc = subprocess.Popen(flags, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        ws = None
        seq = 0

        async def send(method: str, params: Optional[dict] = None) -> dict:
            nonlocal seq
            seq += 1
            cid = seq
            await ws.send(json.dumps({"id": cid, "method": method, "params": params or {}}))
            while True:
                msg = json.loads(await ws.recv())
                if msg.get("id") == cid:
                    if "error" in msg:
                        raise RuntimeError(f"CDP {method}: {msg['error']}")
                    return msg.get("result", {})

        try:
            ws_url = None
            deadline = time.time() + 15.0
            while time.time() < deadline:
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json/list", timeout=1.0) as resp:
                        pages = json.loads(resp.read().decode("utf-8"))
                    page = next((p for p in pages if p.get("type") == "page" and p.get("webSocketDebuggerUrl")), None)
                    if page:
                        ws_url = page["webSocketDebuggerUrl"]
                        break
                except Exception:
                    await asyncio.sleep(0.15)
            if not ws_url:
                raise RuntimeError("Timed out waiting for Chrome CDP endpoint.")

            async with websockets.connect(ws_url, max_size=32 * 1024 * 1024) as ws:
                await send("Page.enable")
                await send(
                    "Emulation.setDeviceMetricsOverride",
                    {
                        "width": width,
                        "height": height,
                        "deviceScaleFactor": float(scale),
                        "mobile": False,
                    },
                )
                await send("Page.navigate", {"url": url})

                # Wait until stage is ready and images loaded
                for _ in range(100):
                    ev = await send(
                        "Runtime.evaluate",
                        {
                            "expression": (
                                "(typeof window.setT === 'function') && "
                                "(window.__READY__ === undefined || Boolean(window.__READY__)) && "
                                "Array.from(document.images).every(i => i.complete)"
                            ),
                            "returnByValue": True,
                        },
                    )
                    if ev.get("result", {}).get("value") is True:
                        break
                    await asyncio.sleep(0.1)

                ff_cmd = [
                    ffmpeg_bin,
                    "-y",
                    "-v",
                    "error",
                    "-f",
                    "image2pipe",
                    "-vcodec",
                    "mjpeg",
                    "-r",
                    str(fps),
                    "-i",
                    "-",
                ]
                has_audio = audio_path is not None and audio_path.is_file()
                if has_audio:
                    ff_cmd.extend(["-i", str(audio_path)])

                vf_parts = [f"scale={eff_w}:{eff_h}"]
                post_vf = build_video_filter(post_process)
                if post_vf:
                    vf_parts.append(post_vf)
                ff_cmd.extend(["-vf", ",".join(vf_parts)])

                ff_cmd.extend(
                    [
                        "-c:v",
                        "libx264",
                        "-preset",
                        "medium",
                        "-crf",
                        str(crf),
                        "-pix_fmt",
                        "yuv420p",
                        "-video_track_timescale",
                        "90000",
                    ]
                )
                if has_audio:
                    af = build_audio_filter(duration_sec, post_process, outro_audio)
                    ff_cmd.extend(["-af", af, "-c:a", "aac", "-b:a", "192k"])
                ff_cmd.extend(["-movflags", "+faststart", str(out_mp4)])

                ff = subprocess.Popen(ff_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
                assert ff.stdin is not None
                t0 = time.perf_counter()
                last_bucket: Optional[int] = None
                last_jpeg: Optional[bytes] = None
                captured_frames = 0
                reused_frames = 0
                for f_idx in range(total_frames):
                    t_sec = f_idx / float(fps)
                    need_capture, last_bucket = should_capture_frame(t_sec, last_bucket, posterize_fps)
                    if need_capture or last_jpeg is None:
                        await send("Runtime.evaluate", {"expression": f"window.setT({t_sec:.6f}); true;"})
                        shot = await send("Page.captureScreenshot", {"format": "jpeg", "quality": 92})
                        last_jpeg = base64.b64decode(shot["data"])
                        captured_frames += 1
                    else:
                        reused_frames += 1
                    ff.stdin.write(last_jpeg)
                    done = f_idx + 1
                    if done % 30 == 0 or done == total_frames:
                        elapsed = max(1e-6, time.perf_counter() - t0)
                        pct = int(round(100.0 * done / total_frames))
                        rate = done / elapsed
                        print(
                            f"[html_capture] {done}/{total_frames} ({pct}%) {rate:.1f} fps",
                            file=sys.stderr,
                            flush=True,
                        )
                ff.stdin.close()
                stderr_txt = ff.stderr.read().decode("utf-8", errors="replace") if ff.stderr else ""
                rc = ff.wait()
                if rc != 0 or not out_mp4.is_file():
                    raise RuntimeError(f"FFmpeg encode failed (code {rc}): {stderr_txt.strip()}")

                return {
                    "status": "OK",
                    "output": str(out_mp4),
                    "width": eff_w,
                    "height": eff_h,
                    "fps": fps,
                    "frames": total_frames,
                    "captured_frames": captured_frames,
                    "reused_frames": reused_frames,
                    "posterize_fps": float(posterize_fps),
                    "duration_sec": round(total_frames / float(fps), 4),
                    "has_audio": has_audio,
                    "post_process": post_process,
                    "outro_audio": outro_audio,
                    "elapsed_sec": round(time.perf_counter() - t0, 2),
                }
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()


def main(argv: Optional[list[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Deterministic HTML Stage -> MP4 1:1 Chrome CDP Renderer")
    grp = p.add_mutually_exclusive_group(required=True)
    grp.add_argument("--url", type=str, help="HTTP URL of stage.html (e.g. from running Workbench)")
    grp.add_argument("--html", type=Path, help="Local path to stage.html (served ephemerally)")
    p.add_argument("-o", "--output", type=Path, required=True)
    p.add_argument("--width", type=int, default=720)
    p.add_argument("--height", type=int, default=1280)
    p.add_argument("--fps", type=int, default=30)
    p.add_argument("--dur", type=float, default=4.0)
    p.add_argument("--scale", type=float, default=1.0)
    p.add_argument("--crf", type=int, default=18)
    p.add_argument("--audio", type=Path, default=None)
    p.add_argument("--post-process", choices=("clean-frame", "finished-35mm"), default="clean-frame")
    p.add_argument("--outro-audio", choices=("standard", "muffled-680hz"), default="standard")
    p.add_argument(
        "--posterize-fps",
        type=float,
        default=0.0,
        help="Optional posterized capture cadence (0 = capture every frame; e.g. 15 reuses previous JPEG when floor(t * posterize_fps) is unchanged)",
    )
    args = p.parse_args(argv)

    httpd = None
    target_url = args.url
    if args.html is not None:
        html_path = args.html.resolve()
        port = _free_port()
        handler = functools.partial(_QuietHandler, directory=str(html_path.parent))
        httpd = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        target_url = f"http://127.0.0.1:{port}/{html_path.name}"

    try:
        res = asyncio.run(
            _capture_html_to_mp4(
                target_url,
                args.output.resolve(),
                width=args.width,
                height=args.height,
                fps=args.fps,
                duration_sec=args.dur,
                scale=args.scale,
                crf=args.crf,
                audio_path=args.audio.resolve() if args.audio else None,
                post_process=args.post_process,
                outro_audio=args.outro_audio,
                posterize_fps=args.posterize_fps,
            )
        )
        print(json.dumps(res, indent=2))
        return 0
    finally:
        if httpd is not None:
            httpd.shutdown()
            httpd.server_close()


if __name__ == "__main__":
    raise SystemExit(main())
