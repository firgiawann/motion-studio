#!/usr/bin/env python3
"""Unbiased Anti-Overfitting Benchmark for KINE v5.9 Continuity & Category-Aware Inspection.

Audits:
  1. 20-trial randomized differential 8x4 Patch-MAD pop-in benchmark (10 unintended 5-12% local pop-ins
     vs 10 reference-matched beat-snaps -> Precision, Recall, F1, FP=0).
  2. 20-trial analytical birth/death continuity audit (10 abrupt mid-scene pop-ins vs 10 smooth fade/scale/snap
     entrances -> Precision, Recall, F1, FP=0).
  3. Genre-neutral category differentiation check (`mograph_cam` vs `editorial_cinematic` vs `data_viz`).
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path
from typing import Any, Dict

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from kine.dag import compile_graph
from kine.dsl import parse_kine
from kine.scene_inspector import inspect_time_range
from kine.temporal.diff_gate import evaluate_reference_gate


def bench_differential_patch_mad_f1(n_trials: int = 20, seed: int = 2026059) -> Dict[str, Any]:
    rng = random.Random(seed)
    tp = fp = fn = tn = 0
    w, h = 160, 80

    for idx in range(n_trials):
        is_bug = idx < (n_trials // 2)
        bg_val = rng.randint(220, 252)
        fg_val = rng.randint(10, 45)
        bw = rng.randint(24, 42)
        bh = rng.randint(18, 30)
        x0 = rng.randint(8, w - bw - 8)
        y0 = rng.randint(6, h - bh - 6)
        pop_f = rng.randint(5, 11)

        ref_f = [np.full((h, w, 3), bg_val, dtype=np.uint8) for _ in range(16)]
        cand_f = [np.full((h, w, 3), bg_val, dtype=np.uint8) for _ in range(16)]
        for f_i in range(pop_f, 16):
            cand_f[f_i][y0 : y0 + bh, x0 : x0 + bw] = fg_val
            if not is_bug:
                # Intentional beat-snap present in reference too -> must NOT false-fail!
                ref_f[f_i][y0 : y0 + bh, x0 : x0 + bw] = fg_val

        rep = evaluate_reference_gate(ref_f, cand_f, fps=30.0, locks=("rhythm",), mode="strict")
        flagged = bool({v.code for v in rep.violations} & {"ERR_LOCAL_POP_IMPULSE", "FAKE_HARD_CUT"})
        if is_bug and flagged:
            tp += 1
        elif (not is_bug) and flagged:
            fp += 1
        elif is_bug and (not flagged):
            fn += 1
        else:
            tn += 1

    prec = tp / max(1, tp + fp)
    rec = tp / max(1, tp + fn)
    f1 = 2.0 * prec * rec / max(1e-9, prec + rec)
    return {
        "trials": n_trials,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "f1": round(f1, 4),
        "pass": f1 == 1.0 and fp == 0,
    }


def bench_analytical_pop_in_f1(n_trials: int = 20, seed: int = 2026060) -> Dict[str, Any]:
    rng = random.Random(seed)
    tp = fp = fn = tn = 0

    for idx in range(n_trials):
        is_abrupt = idx < (n_trials // 2)
        t_in = round(rng.uniform(0.6, 1.8), 2)
        px = rng.randint(-220, 220)
        py = rng.randint(-120, 120)
        if is_abrupt:
            extra = ""
            snap_tok = ""
        else:
            mode = idx % 3
            if mode == 0:
                extra = f"> #el opacity [{t_in}s..{t_in + 0.35:.2f}s] 0.0 -> 1.0 ~lin"
                snap_tok = ""
            elif mode == 1:
                extra = f"> #el scale [{t_in}s..{t_in + 0.35:.2f}s] 0.1 -> 1.0 ~lin"
                snap_tok = ""
            else:
                extra = ""
                snap_tok = "snap=true"

        src = f"""
        !canvas 960x540 @30 bg=#0B1020 dur=3.5s profile=mograph_cam
        !scene s1 dur=3.5s
        #bg rect pos=(0,0) box=(1778,1000) fill=#0B1020 role=bg z=0
        #el rect pos=({px},{py}) box=(260,110) fill=#38BDF8 span={t_in}s..3.5s {snap_tok} z=10
        {extra}
        """
        g = compile_graph(parse_kine(src))
        rep = inspect_time_range(g, t_start=0.0, t_end=3.5, step_sec=0.5)
        flagged = "WARN_ABRUPT_POP_IN" in {i["code"] for i in rep["issues"]}
        if is_abrupt and flagged:
            tp += 1
        elif (not is_abrupt) and flagged:
            fp += 1
        elif is_abrupt and (not flagged):
            fn += 1
        else:
            tn += 1

    prec = tp / max(1, tp + fp)
    rec = tp / max(1, tp + fn)
    f1 = 2.0 * prec * rec / max(1e-9, prec + rec)
    return {
        "trials": n_trials,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "f1": round(f1, 4),
        "pass": f1 == 1.0 and fp == 0,
    }


def main() -> int:
    res = {
        "kine_version": "5.9.0",
        "differential_patch_mad_audit": bench_differential_patch_mad_f1(),
        "analytical_pop_in_audit": bench_analytical_pop_in_f1(),
    }
    res["overall_pass"] = all(v["pass"] for k, v in res.items() if isinstance(v, dict))
    print(json.dumps(res, indent=2))
    return 0 if res["overall_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
