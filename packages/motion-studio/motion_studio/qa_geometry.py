"""Screen-Space Geometry QA, Kinetic Seam Ledger Validator & Reference Video Evaluator.

Screen-space viewport & subtitle-overlap validator adapted from RajaskaJanuardani/motion-craft (MIT).
Static kinetic seam vector ledger validator is a clean-room implementation inspired by
heygen-com/hyperframes (Apache-2.0).
"""
from __future__ import annotations

import json
import math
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


FRAME_GRID_TOLERANCE_SEC = 0.002


def _norm_axis(axis: Any) -> Optional[str]:
    if axis is None:
        return None
    val = str(axis).strip().lower()
    return val or None


def _norm_dir(direction: Any) -> Optional[int]:
    if direction is None or isinstance(direction, bool):
        return None
    try:
        num = float(direction)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    if num < 0:
        return -1
    if num > 0:
        return 1
    return 0


def validate_seam_ledger(
    ledger: Dict[str, Any],
    strict_grid: bool = False,
    creative_mode: Optional[str] = None,
) -> Dict[str, Any]:
    """Validate kinetic seam vector continuity across cuts.

    Clean-room implementation inspired by heygen-com/hyperframes (Apache-2.0).
    Checks every non-``match-cut`` seam for:
    - ``AXIS_MISMATCH``: ``exit.axis != entry.axis``
    - ``MIRRORED_VECTOR`` / ``Z_SCALE_SIGN_MIRROR``: ``exit.dir != entry.dir`` on the same axis
    - ``PING_PONG_CURRENT``: consecutive non-match-cut seams on same axis with opposite ``dir`` and no ``cause``
      (relaxed automatically when ``creative_mode == "music-amv"``)
    - ``OFF_FRAME_GRID``: ``cut`` deviates from nearest ``1/fps`` frame by ``> 0.002s`` (warning, or violation when ``strict_grid=True``)
    """
    fps_raw = ledger.get("fps") if isinstance(ledger, dict) else None
    fps: float = 30.0
    if isinstance(fps_raw, (int, float)) and not isinstance(fps_raw, bool) and math.isfinite(float(fps_raw)) and float(fps_raw) > 0:
        fps = float(fps_raw)
    fps_out: int | float = int(fps) if fps.is_integer() else fps

    raw_mode = creative_mode
    if not raw_mode and isinstance(ledger, dict):
        raw_mode = ledger.get("creative_mode") or ledger.get("mode")
    mode = str(raw_mode).strip().lower() if isinstance(raw_mode, str) and raw_mode.strip() else "product-explainer"
    allow_ping_pong = mode == "music-amv"

    seams_raw = ledger.get("seams") if isinstance(ledger, dict) else None
    seams = seams_raw if isinstance(seams_raw, list) else []

    violations: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    prev_flow: Optional[Dict[str, Any]] = None

    for idx, raw_seam in enumerate(seams):
        seam = raw_seam if isinstance(raw_seam, dict) else {}
        sid = str(seam.get("id") if seam.get("id") is not None else f"seam_{idx + 1}")
        seam_type = str(seam.get("type") if seam.get("type") is not None else "seam").strip().lower()
        if seam_type == "match-cut":
            continue

        cut_raw = seam.get("cut")
        cut: Optional[float] = None
        if isinstance(cut_raw, (int, float)) and not isinstance(cut_raw, bool) and math.isfinite(float(cut_raw)):
            cut = float(cut_raw)

        if cut is not None:
            nearest_frame = round(cut * fps)
            nearest_sec = nearest_frame / fps
            delta_sec = abs(cut - nearest_sec)
            if delta_sec > FRAME_GRID_TOLERANCE_SEC + 1e-9:
                issue: Dict[str, Any] = {
                    "id": sid,
                    "cut": cut,
                    "code": "OFF_FRAME_GRID",
                    "delta_sec": round(delta_sec, 6),
                    "nearest_frame": nearest_frame,
                    "nearest_sec": round(nearest_sec, 6),
                    "message": (
                        f"Seam '{sid}' cut={cut}s deviates from nearest {fps_out}fps frame "
                        f"({nearest_frame} @ {nearest_sec:.4f}s) by {delta_sec * 1000:.2f}ms (> 2ms)."
                    ),
                }
                if strict_grid:
                    violations.append(issue)
                else:
                    warnings.append(issue)

        exit_vec = seam.get("exit") if isinstance(seam.get("exit"), dict) else None
        entry_vec = seam.get("entry") if isinstance(seam.get("entry"), dict) else None
        exit_axis = _norm_axis(exit_vec.get("axis")) if exit_vec else None
        exit_dir = _norm_dir(exit_vec.get("dir")) if exit_vec else None
        entry_axis = _norm_axis(entry_vec.get("axis")) if entry_vec else None
        entry_dir = _norm_dir(entry_vec.get("dir")) if entry_vec else None

        seam_coherent = False
        flow_axis: Optional[str] = None
        flow_dir: Optional[int] = None

        if exit_axis and entry_axis and exit_dir is not None and entry_dir is not None:
            if exit_axis != entry_axis:
                violations.append(
                    {
                        "id": sid,
                        "cut": cut,
                        "code": "AXIS_MISMATCH",
                        "exit": {"axis": exit_axis, "dir": exit_dir},
                        "entry": {"axis": entry_axis, "dir": entry_dir},
                        "message": f"Seam '{sid}' changes axis across cut ({exit_axis} -> {entry_axis}) without match-cut.",
                    }
                )
                flow_axis = entry_axis
                flow_dir = entry_dir
            elif exit_dir != entry_dir:
                code = "Z_SCALE_SIGN_MIRROR" if exit_axis == "z" else "MIRRORED_VECTOR"
                msg = (
                    f"Seam '{sid}' mirrors Z-scale sign across cut ({exit_dir} -> {entry_dir}; shrink->grow or grow->shrink mirror)."
                    if exit_axis == "z"
                    else f"Seam '{sid}' mirrors vector direction on '{exit_axis}' axis across cut ({exit_dir} -> {entry_dir})."
                )
                violations.append(
                    {
                        "id": sid,
                        "cut": cut,
                        "code": code,
                        "exit": {"axis": exit_axis, "dir": exit_dir},
                        "entry": {"axis": entry_axis, "dir": entry_dir},
                        "message": msg,
                    }
                )
                flow_axis = entry_axis
                flow_dir = entry_dir
            else:
                seam_coherent = True
                flow_axis = exit_axis
                flow_dir = exit_dir
        elif entry_axis and entry_dir is not None:
            seam_coherent = True
            flow_axis = entry_axis
            flow_dir = entry_dir
        elif exit_axis and exit_dir is not None:
            seam_coherent = True
            flow_axis = exit_axis
            flow_dir = exit_dir

        cause_raw = seam.get("cause")
        cause = cause_raw.strip() if isinstance(cause_raw, str) else ""
        if (
            not allow_ping_pong
            and seam_coherent
            and prev_flow is not None
            and flow_axis is not None
            and flow_dir is not None
            and prev_flow["axis"] == flow_axis
            and prev_flow["dir"] != 0
            and flow_dir != 0
            and prev_flow["dir"] != flow_dir
            and not cause
        ):
            violations.append(
                {
                    "id": sid,
                    "cut": cut,
                    "code": "PING_PONG_CURRENT",
                    "axis": flow_axis,
                    "previous_id": prev_flow["id"],
                    "previous_dir": prev_flow["dir"],
                    "dir": flow_dir,
                    "message": (
                        f"Seam '{sid}' reverses '{flow_axis}' current from previous seam "
                        f"'{prev_flow['id']}' ({prev_flow['dir']} -> {flow_dir}) without an explicit cause."
                    ),
                }
            )

        if flow_axis is not None and flow_dir is not None:
            prev_flow = {"id": sid, "axis": flow_axis, "dir": flow_dir}

    status = "PASS" if not violations else "FAIL"
    exit_code = 0 if status == "PASS" else 1

    return {
        "status": status,
        "exit_code": exit_code,
        "fps": fps_out,
        "strict_grid": bool(strict_grid),
        "creative_mode": mode,
        "seam_count": len(seams),
        "violations": violations,
        "warnings": warnings,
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

        if proc.returncode != 0:
            err_tail = (proc.stderr or "").strip().splitlines()
            reason = err_tail[-1] if err_tail else f"exit_code={proc.returncode}"
            issues.append(f"ffmpeg_compare_failed:{reason}")
        elif not ssim_vals or not psnr_vals:
            issues.append("ffmpeg_compare_no_frames_compared")
        else:
            if ssim_min < min_ssim:
                issues.append(f"min_ssim_below_threshold:{ssim_min}<{min_ssim}")
            if psnr_min < min_psnr:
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
