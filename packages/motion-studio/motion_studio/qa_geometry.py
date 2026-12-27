"""Screen-Space Geometry QA & Reference Video Evaluator (ffprobe + min-frame SSIM/PSNR).

Screen-space viewport & subtitle-overlap validator adapted from RajaskaJanuardani/motion-craft (MIT).
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

from .finish import build_compare_pairs_sheet, compare_finish, measure_finish


def inspect_geometry(data: Dict[str, Any], require_complete: bool = False) -> Dict[str, Any]:
    """Verify every measured screen-space object stays inside viewport and clears subtitleRect."""
    vp = data.get("viewport") or {"width": 1080, "height": 1920}
    vp_w = float(vp.get("width", 1080))
    vp_h = float(vp.get("height", 1920))
    sub = data.get("subtitleRect")
    objects = data.get("objects") or []
    required = data.get("required") or []

    violations: List[Dict[str, Any]] = []
    present_ids = set()

    for obj in objects:
        oid = str(obj.get("id", "unnamed"))
        present_ids.add(oid)
        x = float(obj.get("x", 0.0))
        y = float(obj.get("y", 0.0))
        w = float(obj.get("w", 0.0))
        h = float(obj.get("h", 0.0))
        rect = {"x": x, "y": y, "w": w, "h": h}

        if x < 0.0 or y < 0.0 or (x + w) > vp_w or (y + h) > vp_h:
            violations.append({"id": oid, "type": "OUT_OF_VIEWPORT", "rect": rect})

        if isinstance(sub, dict):
            sx, sy = float(sub.get("x", 0.0)), float(sub.get("y", 0.0))
            sw, sh = float(sub.get("w", 0.0)), float(sub.get("h", 0.0))
            if x < sx + sw and x + w > sx and y < sy + sh and y + h > sy:
                violations.append({"id": oid, "type": "OVERLAPS_SUBTITLE", "rect": rect})

    missing_required = [str(r) for r in required if str(r) not in present_ids]
    has_complete = len(missing_required) == 0

    if violations:
        status = "FAIL"
        exit_code = 1
    elif not has_complete:
        status = "FAIL" if require_complete else "PARTIAL"
        exit_code = 1 if require_complete else 2
    else:
        status = "PASS"
        exit_code = 0

    return {
        "status": status,
        "exit_code": exit_code,
        "viewport": {"width": vp_w, "height": vp_h},
        "object_count": len(objects),
        "violations": violations,
        "missing_required": missing_required,
        "has_complete_coverage": has_complete,
    }


def _probe_video(video_path: Path) -> Dict[str, Any]:
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration:stream=codec_type,codec_name,width,height,r_frame_rate,nb_frames",
            "-of",
            "json",
            str(video_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    info = json.loads(proc.stdout)
    fmt = info.get("format", {})
    streams = info.get("streams", [])
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), {})
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    fps = 0.0
    rate = str(v_stream.get("r_frame_rate", "0/1"))
    if "/" in rate:
        num, den = rate.split("/", 1)
        if float(den) > 0:
            fps = round(float(num) / float(den), 3)

    return {
        "duration_sec": round(float(fmt.get("duration", 0.0)), 4),
        "width": int(v_stream.get("width", 0)),
        "height": int(v_stream.get("height", 0)),
        "video_codec": v_stream.get("codec_name"),
        "fps": fps,
        "has_audio": a_stream is not None,
        "audio_codec": a_stream.get("codec_name") if a_stream else None,
    }


def evaluate_video(
    video_path: str | Path,
    reference_path: Optional[str | Path] = None,
    min_ssim: float = 0.80,
    min_psnr: float = 22.0,
    include_finish: bool = False,
    pairs_out: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """Evaluate video metadata and (when reference is supplied) enforce min-frame SSIM/PSNR gates.

    When ``include_finish`` is True, also measures picture texture/colourfulness and 5-band audio
    finish (plus relative comparison deltas when ``reference_path`` is provided).
    When ``pairs_out`` is supplied alongside ``reference_path``, renders a side-by-side REF|MADE
    compare-pairs JPEG sheet.
    """
    vp = Path(video_path)
    if not vp.is_file():
        return {"status": "FAIL", "error": f"video not found: {vp}"}

    meta = _probe_video(vp)
    issues: List[str] = []
    if meta["width"] <= 0 or meta["height"] <= 0:
        issues.append("invalid_video_dimensions")
    if meta["duration_sec"] <= 0.0:
        issues.append("zero_duration")

    result: Dict[str, Any] = {
        "video": str(vp),
        "metadata": meta,
        "issues": issues,
    }

    rp: Optional[Path] = None
    if reference_path is not None:
        rp = Path(reference_path)
        if not rp.is_file():
            result["status"] = "FAIL"
            issues.append(f"reference_not_found:{rp}")
            return result

        ref_meta = _probe_video(rp)
        # Compare aligned frames using ffmpeg ssim & psnr stats written to stderr via '-'
        cmd = [
            "ffmpeg",
            "-v",
            "info",
            "-i",
            str(vp),
            "-i",
            str(rp),
            "-lavfi",
            "[0:v][1:v]ssim=stats_file=-;[0:v][1:v]psnr=stats_file=-",
            "-f",
            "null",
            "-",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        combined = proc.stdout + "\n" + proc.stderr
        ssim_vals = [float(m) for m in re.findall(r"All:([0-9]+(?:\.[0-9]+)?)", combined)]
        psnr_vals: List[float] = []
        for m in re.findall(r"psnr_avg:([0-9]+(?:\.[0-9]+)?|inf)", combined):
            psnr_vals.append(99.0 if m == "inf" else float(m))

        ssim_min = round(min(ssim_vals), 4) if ssim_vals else 0.0
        ssim_mean = round(sum(ssim_vals) / len(ssim_vals), 4) if ssim_vals else 0.0
        psnr_min = round(min(psnr_vals), 2) if psnr_vals else 0.0
        psnr_mean = round(sum(psnr_vals) / len(psnr_vals), 2) if psnr_vals else 0.0

        if ssim_vals and ssim_min < min_ssim:
            issues.append(f"min_ssim_below_threshold:{ssim_min}<{min_ssim}")
        if psnr_vals and psnr_min < min_psnr:
            issues.append(f"min_psnr_below_threshold:{psnr_min}<{min_psnr}")

        result["reference"] = str(rp)
        result["reference_metadata"] = ref_meta
        result["metrics"] = {
            "frames_compared": len(ssim_vals),
            "ssim_min": ssim_min,
            "ssim_mean": ssim_mean,
            "psnr_min": psnr_min,
            "psnr_mean": psnr_mean,
            "min_ssim_threshold": min_ssim,
            "min_psnr_threshold": min_psnr,
        }

    if include_finish:
        made_finish = measure_finish(vp)
        result["finish"] = made_finish
        if rp is not None:
            ref_finish = measure_finish(rp)
            result["reference_finish"] = ref_finish
            result["finish_comparison"] = compare_finish(ref_finish, made_finish)

    if pairs_out is not None:
        if rp is not None:
            sheet_path = build_compare_pairs_sheet(rp, vp, pairs_out)
            result["pairs_sheet"] = str(sheet_path)
        else:
            issues.append("pairs_out_requires_reference")

    result["status"] = "PASS" if not issues else "FAIL"
    return result
