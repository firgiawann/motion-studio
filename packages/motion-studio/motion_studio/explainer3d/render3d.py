"""Headless Three.js 3D Studio Renderer wired to `assets/studio3d/` with local HTTP server & SwiftShader."""
from __future__ import annotations

import asyncio
import base64
import functools
import html
import http.server
import json
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from .. import find_repo_root


def find_chrome() -> Optional[str]:
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge"):
        exe = shutil.which(name)
        if exe:
            return exe
    return None


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def page_for_story(
    story: Dict[str, Any],
    clock: Dict[str, Any],
    build_dir: Path,
    repo_root: Optional[Path] = None,
) -> Path:
    """Inject story.json & clock into `assets/studio3d/index.html` while keeping relative module paths clean."""
    root = repo_root or find_repo_root()
    studio = root / "assets" / "studio3d"
    shell = (studio / "index.html").read_text(encoding="utf-8")
    data = json.dumps(story, ensure_ascii=True, allow_nan=False).replace("<", r"\u003c")
    cues = json.dumps(clock, ensure_ascii=True, allow_nan=False).replace("<", r"\u003c")
    title = html.escape(str(story.get("title", "Motion 3D Studio")))
    injected = shell.replace("__TITLE__", title).replace("__STORY_JSON__", data).replace("__CLOCK_JSON__", cues)
    build_dir.mkdir(parents=True, exist_ok=True)
    out = build_dir / "preview.html"
    out.write_text(injected, encoding="utf-8")
    return out


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        pass


async def _capture_frames_cdp(
    url_str: str,
    jobs: Sequence[tuple[float, Path]],
    width: int,
    height: int,
    software: bool = True,
) -> None:
    import websockets

    chrome = find_chrome()
    if not chrome:
        raise RuntimeError("No Chrome/Chromium binary found for headless 3D Studio rendering")

    cdp_port = _free_port()
    with tempfile.TemporaryDirectory(prefix="motion3d-", ignore_cleanup_errors=True) as profile:
        flags = [
            chrome,
            "--headless=new",
            "--no-sandbox",
            "--mute-audio",
            "--hide-scrollbars",
            "--no-first-run",
            "--no-default-browser-check",
            "--force-device-scale-factor=1",
            "--allow-file-access-from-files",
            "--disable-background-timer-throttling",
            f"--remote-debugging-port={cdp_port}",
            f"--user-data-dir={profile}",
            f"--window-size={width},{height}",
        ]
        if software:
            flags.extend(["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"])
        flags.append("about:blank")

        proc = subprocess.Popen(flags, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        ws = None
        seq = 0
        try:
            ws_url = None
            for _ in range(100):
                try:
                    tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json", timeout=2))
                    ws_url = [t for t in tabs if t.get("type") == "page"][0]["webSocketDebuggerUrl"]
                    break
                except Exception:
                    if proc.poll() is not None:
                        raise RuntimeError("Headless Chrome exited during startup")
                    await asyncio.sleep(0.15)
            if not ws_url:
                raise RuntimeError("Timed out waiting for headless Chrome CDP")

            ws = await websockets.connect(ws_url, max_size=200_000_000)

            async def call(method: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
                nonlocal seq
                seq += 1
                my = seq
                await ws.send(json.dumps({"id": my, "method": method, "params": params or {}}))
                while True:
                    msg = json.loads(await ws.recv())
                    if msg.get("id") == my:
                        if "error" in msg:
                            raise RuntimeError(str(msg["error"]))
                        return msg.get("result", {})

            async def eval_js(expr: str) -> Any:
                r = await call("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
                if r.get("exceptionDetails"):
                    raise RuntimeError("JS error: " + json.dumps(r["exceptionDetails"])[:1200])
                return r.get("result", {}).get("value")

            await call("Emulation.setDeviceMetricsOverride", {
                "width": width, "height": height, "deviceScaleFactor": 1, "mobile": False
            })
            await call("Page.navigate", {"url": url_str})

            t0 = time.time()
            while True:
                state = await eval_js("[Boolean(window.READY), window.ERR || null]")
                if state and state[1]:
                    raise RuntimeError(f"Studio3D page error: {state[1]}")
                if state and state[0]:
                    break
                if time.time() - t0 > 45:
                    raise RuntimeError("Studio3D page did not become READY within 45s")
                await asyncio.sleep(0.15)

            for t_sec, out_path in jobs:
                await eval_js(f"window.setT({float(t_sec):.6f})")
                err = await eval_js("window.ERR || (window.lostContext && 'Lost WebGL context') || null")
                if err:
                    raise RuntimeError(str(err))
                fmt = "png" if out_path.suffix.lower() == ".png" else "jpeg"
                cap_params: Dict[str, Any] = {"format": fmt}
                if fmt == "jpeg":
                    cap_params["quality"] = 92
                res = await call("Page.captureScreenshot", cap_params)
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_bytes(base64.b64decode(res["data"]))
        finally:
            if ws is not None:
                try:
                    await ws.close()
                except Exception:
                    pass
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(5)
                except Exception:
                    proc.kill()
                    proc.wait()


def render_story_frames(
    story: Dict[str, Any],
    times: Sequence[float],
    out_dir: Path,
    *,
    width: int = 1080,
    height: int = 1920,
    ext: str = ".png",
    software: bool = True,
    repo_root: Optional[Path] = None,
) -> List[Path]:
    """Serve repo root over loopback HTTP (avoiding file:// CORS for ES modules/GLTF) and render frames."""
    root = (repo_root or find_repo_root()).resolve()
    out_dir = out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    dur = float(story["shots"][-1]["end"]) if story.get("shots") else 4.0
    clock = {
        "duration": dur,
        "shots": [{"at": s["at"], "end": s["end"]} for s in story.get("shots", [])],
    }

    # Serve from repo root so /assets/vendor/three/... and /assets/studio3d/... resolve with zero CORS issues
    tmp_build = root / ".motion3d_tmp_render"
    try:
        page = page_for_story(story, clock, tmp_build, repo_root=root)
        port = _free_port()
        handler = functools.partial(_QuietHandler, directory=str(root))
        httpd = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
        th = threading.Thread(target=httpd.serve_forever, daemon=True)
        th.start()
        try:
            rel_url = page.relative_to(root).as_posix()
            url_str = f"http://127.0.0.1:{port}/{rel_url}"
            jobs = [(float(t), out_dir / f"frame_{i:04d}{ext}") for i, t in enumerate(times)]
            asyncio.run(_capture_frames_cdp(url_str, jobs, width=width, height=height, software=software))
            return [p for _, p in jobs]
        finally:
            httpd.shutdown()
            httpd.server_close()
    finally:
        shutil.rmtree(tmp_build, ignore_errors=True)
