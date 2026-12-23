"""Unbiased, seeded statistical benchmark for KINE v6.0 Visual Bug Hunter."""

from __future__ import annotations

import json
import math
import random
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from kine.visual_hunter import (
    RawSignal,
    cluster_and_rank_tickets,
    compute_fx_birth_bounds,
    compute_patch_mad_map,
    compute_ticket_signature,
    hunt_video_self_deltas,
)


def _prf(tp: int, fp: int, fn: int) -> dict:
    prec = tp / max(1, tp + fp)
    rec = tp / max(1, tp + fn)
    f1 = (2.0 * prec * rec) / max(1e-9, prec + rec)
    return {"tp": tp, "fp": fp, "fn": fn, "precision": round(prec, 4), "recall": round(rec, 4), "f1": round(f1, 4)}


def main() -> int:
    rng = random.Random(20260600)
    t0 = time.perf_counter()

    # 1) FX on-screen spawn audit across 40 randomized ellipses/rects (20 inside, 20 cleanly off-screen)
    fx_tp = fx_fp = fx_fn = fx_tn = 0
    for i in range(40):
        hw = rng.uniform(400.0, 1700.0)
        hh = rng.uniform(300.0, 1300.0)
        chw, chh = 1142.857, 500.0
        if i < 20:
            # Intentionally overlapping canvas edge
            px = chw + hw - rng.uniform(50.0, 900.0)
            res = compute_fx_birth_bounds(px, 0.0, hw, hh, 0.0, chw, chh)
            if res["inside_canvas"]:
                fx_tp += 1
            else:
                fx_fn += 1
        else:
            # Cleanly outside viewport
            px = chw + hw + rng.uniform(5.0, 500.0)
            res = compute_fx_birth_bounds(px, 0.0, hw, hh, 0.0, chw, chh)
            if res["inside_canvas"]:
                fx_fp += 1
            else:
                fx_tn += 1

    # 2) Reference-free pixel hunter (10 pop-in + blank flash trials vs 10 smooth trials)
    pix_tp = pix_fp = pix_fn = pix_tn = 0
    for i in range(20):
        base = np.full((64, 128, 3), 240, dtype=np.uint8)
        base[8:56, 8:120] = (45, 75, 135)
        if i < 10:
            pop = base.copy()
            y0 = rng.randint(10, 28)
            x0 = rng.randint(20, 70)
            pop[y0 : y0 + 24, x0 : x0 + 32] = (230, 55, 45)
            frames = [base, base, pop, pop]
            found = any(s.code == "LOCAL_POP_IMPULSE" for s in hunt_video_self_deltas(frames, fps=30.0))
            if found:
                pix_tp += 1
            else:
                pix_fn += 1
        else:
            # Smooth gentle fade (per-frame delta well below pop threshold)
            frames = [np.clip(base.astype(np.int32) - k * 3, 0, 255).astype(np.uint8) for k in range(4)]
            found = any(s.code == "LOCAL_POP_IMPULSE" for s in hunt_video_self_deltas(frames, fps=30.0))
            if found:
                pix_fp += 1
            else:
                pix_tn += 1

    # 3) Root-cause causal clustering compression test (12 symptoms across 2 seams -> 2 tickets)
    sigs = []
    for k in range(6):
        sigs.append(RawSignal("FAKE_HARD_CUT" if k == 0 else "C1_CAMERA_STALL", 6.65 + (k - 3) * 0.02, "s02", "s02", 0.9 if k == 0 else 0.7, "e", "q"))
    for k in range(6):
        sigs.append(RawSignal("FAKE_HARD_CUT" if k == 0 else "LOCAL_POP_IMPULSE", 10.60 + (k - 3) * 0.02, "s05", "s05", 0.9 if k == 0 else 0.7, "e", "q"))
    t0_list, t1_list, _t2 = cluster_and_rank_tickets(sigs, "", ["mograph_cam"], top_k=7, time_radius_s=0.25)
    compression_ratio = len(sigs) / max(1, len(t0_list) + len(t1_list))

    # 4) `!ack` content-hash invalidation audit (20 mutations => 20/20 auto-expired)
    expired_ok = 0
    for i in range(20):
        orig_ln = f"#el_{i} rect pos=({i*10},0) w=100 h=100 fill=#FFFFFF"
        sig_orig = compute_ticket_signature("COLD_ENTRY_MOMENTUM", 1.0, [f"el_{i}"], "main", f"1:{orig_ln}")
        mut_src = f"#el_{i} rect pos=({i*10 + 1},0) w=100 h=100 fill=#FFFFFF\n!ack 1.0s COLD_ENTRY_MOMENTUM:#el_{i} sig={sig_orig} reason=\"ok\"\n"
        _a, t1_m, _b = cluster_and_rank_tickets(
            [RawSignal("COLD_ENTRY_MOMENTUM", 1.0, f"el_{i}", "main", 0.7, "e", "q")],
            mut_src,
            ["editorial_cinematic"],
        )
        if t1_m and t1_m[0].status == "ACK_EXPIRED":
            expired_ok += 1

    fx_m = _prf(fx_tp, fx_fp, fx_fn)
    pix_m = _prf(pix_tp, pix_fp, pix_fn)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    overall_pass = (
        fx_m["f1"] == 1.0
        and pix_m["f1"] == 1.0
        and compression_ratio >= 5.0
        and expired_ok == 20
    )

    out = {
        "kine_version": "6.0.0",
        "benchmark": "benchmark_v60_hunter",
        "fx_onscreen_spawn_audit": {**fx_m, "tn": fx_tn},
        "zero_shot_patch_mad_audit": {**pix_m, "tn": pix_tn},
        "causal_clustering_compression": {
            "raw_symptoms": len(sigs),
            "clustered_tickets": len(t0_list) + len(t1_list),
            "compression_ratio": round(compression_ratio, 2),
        },
        "ack_hash_invalidation_audit": {"mutations_tested": 20, "expired_correctly": expired_ok},
        "elapsed_ms": round(elapsed_ms, 2),
        "overall_pass": overall_pass,
    }
    print(json.dumps(out, indent=2))
    return 0 if overall_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
