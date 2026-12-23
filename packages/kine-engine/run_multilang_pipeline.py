#!/usr/bin/env python3
"""
KINE Engine v10.2.0 — Multi-Language Pipeline Runner (`run_multilang_pipeline.py`)
==================================================================================
Runs end-to-end compilation, DAG validation, MP4 rendering, and ffprobe Strict
Frame-Accounting verification for TypeScript (.ts), JavaScript (.js), and Python (.py).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, List

from kine.dsl import parse_kine
from kine.ts_bridge import load_kine_source


def probe_video_frames(mp4_path: Path) -> Dict[str, object]:
    cmd = [
        "ffprobe", "-v", "error",
        "-select_streams", "v:0",
        "-count_packets",
        "-show_entries", "stream=width,height,nb_read_packets,r_frame_rate,duration",
        "-of", "json",
        str(mp4_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
    stream = json.loads(proc.stdout)["streams"][0]
    return {
        "width": int(stream["width"]),
        "height": int(stream["height"]),
        "nb_frames": int(stream["nb_read_packets"]),
        "r_frame_rate": stream["r_frame_rate"],
        "duration_sec": float(stream.get("duration", 0.0)),
    }


def run_single(script_path: Path, out_dir: Path) -> Dict[str, object]:
    script_path = script_path.resolve()
    out_dir = out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    t0 = time.perf_counter()
    kine_src = load_kine_source(script_path)
    compile_ms = (time.perf_counter() - t0) * 1000.0

    kine_out = out_dir / f"{script_path.stem}.compiled.kine"
    kine_out.write_text(kine_src, encoding="utf-8")

    prog = parse_kine(kine_src, base_dir=script_path.parent)
    expected_frames = int(round(prog.duration * prog.fps))

    mp4_out = out_dir / f"{script_path.stem}.mp4"
    t_ren = time.perf_counter()
    proc = subprocess.run(
        [sys.executable, "-m", "kine", "render", str(script_path), "-o", str(mp4_out), "--workers", "2"],
        capture_output=True,
        text=True,
    )
    render_sec = time.perf_counter() - t_ren
    if proc.returncode != 0:
        raise RuntimeError(f"kine render failed for {script_path.name}:\n{proc.stderr or proc.stdout}")

    probe = probe_video_frames(mp4_out)
    frame_delta = abs(int(probe["nb_frames"]) - expected_frames)
    if frame_delta > 1:
        raise RuntimeError(f"Frame mismatch for {script_path.name}: expected {expected_frames}, got {probe['nb_frames']}")

    return {
        "script": script_path.name,
        "ext": script_path.suffix.lower(),
        "status": "PASS",
        "compile_ms": round(compile_ms, 2),
        "render_sec": round(render_sec, 3),
        "expected_frames": expected_frames,
        "actual_frames": int(probe["nb_frames"]),
        "frame_delta": frame_delta,
        "resolution": f"{probe['width']}x{probe['height']}",
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Run KINE v10.2 Multi-Language Pipeline (.ts, .js, .py)")
    ap.add_argument(
        "scripts",
        type=Path,
        nargs="*",
        default=[
            Path("examples/demo_ts_mode.ts"),
            Path("examples/demo_js_mode.js"),
            Path("examples/demo_py_mode.py"),
        ],
    )
    ap.add_argument("-o", "--out-dir", type=Path, default=Path("multilang_pipeline_out"))
    args = ap.parse_args()

    results: List[Dict[str, object]] = []
    for sc in args.scripts:
        results.append(run_single(sc, args.out_dir))

    report = {"status": "PASS", "languages_verified": len(results), "results": results}
    (args.out_dir / "multilang_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
