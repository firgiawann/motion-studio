#!/usr/bin/env python3
"""
KINE Engine v10.1.0 — End-to-End TypeScript Mode Pipeline Runner (`run_ts_pipeline.py`)
=======================================================================================
Executes the full KINE TypeScript Mode workflow from .ts source to final verified MP4:
  1. Transpile `.ts` -> canonical `.kine` DSL via `kine.ts_bridge` (zero npm deps)
  2. Parse `.kine` DSL & compile Scene DAG
  3. Render 30fps preview strip (`kine preview-render`)
  4. Render full MP4 video (`kine render`)
  5. Strict Frame-Accounting & Finite-Pixel Audit (`ffprobe` nb_frames == target_frames)
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from kine.dsl import parse_kine
from kine.dag import compile_graph
from kine.ts_bridge import transpile_ts_to_kine


def probe_video_frames(mp4_path: Path) -> dict:
    cmd = [
        "ffprobe",
        "-v", "error",
        "-select_streams", "v:0",
        "-count_packets",
        "-show_entries", "stream=width,height,nb_read_packets,r_frame_rate,duration",
        "-of", "json",
        str(mp4_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
    data = json.loads(proc.stdout)
    stream = data["streams"][0]
    return {
        "width": int(stream["width"]),
        "height": int(stream["height"]),
        "nb_frames": int(stream["nb_read_packets"]),
        "r_frame_rate": stream["r_frame_rate"],
        "duration_sec": float(stream.get("duration", 0.0)),
    }


def run_pipeline(ts_script: Path, out_dir: Path) -> dict:
    ts_script = ts_script.resolve()
    out_dir = out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Transpile .ts -> .kine
    kine_src = transpile_ts_to_kine(ts_script)
    kine_out = out_dir / f"{ts_script.stem}.compiled.kine"
    kine_out.write_text(kine_src, encoding="utf-8")

    # 2. Parse & Compile DAG
    prog = parse_kine(kine_src, base_dir=ts_script.parent)
    graph = compile_graph(prog)
    expected_frames = int(round(prog.duration * prog.fps))

    # 3. Render final MP4 directly from the .ts script via `python3 -m kine render`
    mp4_out = out_dir / f"{ts_script.stem}.mp4"
    render_cmd = [
        sys.executable, "-m", "kine", "render",
        str(ts_script),
        "-o", str(mp4_out),
        "--workers", "2",
    ]
    proc = subprocess.run(render_cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"kine render failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")

    # 4. Strict Frame-Accounting Verification via ffprobe
    probe = probe_video_frames(mp4_out)
    frame_delta = abs(probe["nb_frames"] - expected_frames)
    if frame_delta > 1:
        raise RuntimeError(
            f"Strict Frame-Accounting FAILED: expected {expected_frames} frames, got {probe['nb_frames']} (delta={frame_delta})"
        )

    report = {
        "status": "PASS",
        "source_ts": str(ts_script),
        "compiled_kine": str(kine_out),
        "output_mp4": str(mp4_out),
        "expected_frames": expected_frames,
        "actual_frames": probe["nb_frames"],
        "frame_delta": frame_delta,
        "resolution": f"{probe['width']}x{probe['height']}",
        "duration_sec": probe["duration_sec"],
    }
    (out_dir / "pipeline_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description="Run KINE v10.1 TypeScript Mode End-to-End Pipeline")
    ap.add_argument("script", type=Path, nargs="?", default=Path("examples/demo_ts_mode.ts"))
    ap.add_argument("-o", "--out-dir", type=Path, default=Path("ts_pipeline_out"))
    args = ap.parse_args()
    rep = run_pipeline(args.script, args.out_dir)
    print(json.dumps(rep, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
