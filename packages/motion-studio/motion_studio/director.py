"""Adaptive `-Ndetik` Motion Director: 4-Stage Block Planner & QA Auditor."""
from __future__ import annotations

import math
from typing import Any, Dict, List


def plan_adaptive_blocks(
    duration_sec: float,
    block_sec: float = 3.0,
    fps: int = 30,
    style: str = "editorial-scrapbook",
    mode: str = "ex-nihilo",
) -> Dict[str, Any]:
    """Compute exact half-open disjoint `-Ndetik` blocks with 10-frame sub-iterations @ full FPS."""
    dur = max(0.5, float(duration_sec))
    blk = max(0.5, float(block_sec))
    fps_i = max(24, int(fps))
    total_frames = int(round(dur * fps_i))
    frames_per_block = max(10, int(round(blk * fps_i)))
    num_blocks = int(math.ceil(total_frames / float(frames_per_block)))

    blocks: List[Dict[str, Any]] = []
    for k in range(num_blocks):
        f_start = k * frames_per_block
        f_end = min(total_frames, (k + 1) * frames_per_block)
        sub_iters = []
        sub_idx = 1
        for sf in range(f_start, f_end, 10):
            ef = min(f_end, sf + 10)
            sub_iters.append({
                "id": f"B{k + 1:02d}_I{sub_idx}",
                "frames": [sf, ef],
                "count": ef - sf,
                "range_sec": [round(sf / fps_i, 3), round(ef / fps_i, 3)],
            })
            sub_idx += 1
        blocks.append({
            "block": k + 1,
            "frames_half_open": [f_start, f_end],
            "range_sec": [round(f_start / fps_i, 3), round(f_end / fps_i, 3)],
            "pre_roll_sec": 0.0 if k == 0 else 0.5,
            "sub_iterations": sub_iters,
            "checklist_10pt": [
                "anti_stiff_graph",
                "multi_null_overlap_no_dead_gap",
                "horizon_lock_0deg_reading",
                "trail_coupling_active_objects",
                "modular_ui_and_triad_3d",
                "native_tracking_precision_typo",
                "clean_space_first_5layer_optics",
                "zero_blank_frames",
                "cognitive_continuity",
                "visual_pixel_verified",
            ],
        })

    return {
        "mode": mode,
        "style": style,
        "duration_sec": dur,
        "block_sec": blk,
        "fps": fps_i,
        "total_frames": total_frames,
        "block_count": len(blocks),
        "blocks": blocks,
    }
