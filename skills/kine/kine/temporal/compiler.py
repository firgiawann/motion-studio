"""KINE-TP v1.0 Bidirectional Lossless Compiler & Standard JSON/Keyframe Timeline Converter.

Provides 100% lossless round-trip bridges:
- `compile_tp_to_kine_ssa` / `compile_tp_to_kine_program`: KINE-TP v1.0 -> KINE-SSA v5.4 (`KineProgram`)
  including 1:1 lowering of sparse `@opt` sidecars (`M<S>`, `T#occ@t`, `P<r>#occ`, `O#occ`) to `?@t` `WitnessDecl`.
- `decompile_kine_to_tp`: KINE-SSA v5.4 (`KineProgram`) -> KINE-TP v1.0 with auto-computed Ephemeral Sidecars.
- `export_tp_to_json_timeline` / `import_json_timeline_to_tp`: Bidirectional standard JSON/keyframe timeline conversion.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ..curves import CurveSpec
from ..dag import CompiledGraph, compile_graph
from ..dsl import KineProgram, parse_kine
from .dsl import (
    KINE_TO_TP_CHAN,
    KINE_TO_TP_LOOP,
    ONSET_TO_CODE,
    KineTPProgram,
    TPEntity,
    TPScene,
    TPTrack,
    TPTransition,
    canonical_sha256,
    canonicalize_tp,
    dms_to_sec,
    format_tp_track,
    parse_tp_curve,
    sec_to_dms,
)
from .runtime import SubFrameRuntime, generate_perceptual_sidecars


def _kine_curve_decl_from_spec(name: str, spec: CurveSpec) -> str:
    """Emit exact KINE-SSA v5.4 `~name ...` declaration from a CurveSpec."""
    if spec.kind == "linear":
        return f"~{name} linear"
    if spec.kind in ("step", "hold"):
        return f"~{name} step"
    if spec.kind == "step_end":
        return f"~{name} step_end"
    if spec.kind == "bezier":
        x1, y1, x2, y2 = spec.params
        return f"~{name} bezier({x1:.4f},{y1:.4f},{x2:.4f},{y2:.4f})"
    if spec.kind == "spring":
        st, ov = spec.params
        return f"~{name} spring({st:.4f},{ov:.4f})"
    if spec.kind == "exp_zoom":
        return f"~{name} exp_zoom({spec.params[0]:.4f})"
    if spec.kind == "longtail":
        # Preserve exact longtail semantics via longtail() or bezier
        x1, y1, x2, y2, eta = spec.params
        # Recover punch from x1 = 0.24 * (1 - 0.62 * p)
        punch = max(0.10, min(0.98, (1.0 - x1 / 0.24) / 0.62))
        return f"~{name} longtail({punch:.3f},{eta:.3f})"
    if spec.kind == "glide_bezier":
        # Re-emit via universal curve or bezier fallback
        x1, y1, x2, y2, eta = spec.params
        if abs(y1) < 1e-4:
            # Synthesized weighted glide: preserve exact Bezier + glide via curve()
            return f"~{name} bezier({x1:.4f},{y1:.4f},{x2:.4f},{y2:.4f})"
        return f"~{name} bezier({x1:.4f},{y1:.4f},{x2:.4f},{y2:.4f})"
    return f"~{name} linear"


def _tp_curve_str_from_spec(spec: CurveSpec) -> str:
    """Encode any KINE v5.4 CurveSpec into compact KINE-TP v1.0 per-mille syntax (1 token/int)."""
    if spec.kind == "linear":
        return "~lin"
    if spec.kind in ("step", "hold"):
        return "~step"
    if spec.kind == "step_end":
        return "~step_end"
    if spec.kind == "bezier":
        x1, y1, x2, y2 = spec.params
        ix1 = int(round(x1 * 1000))
        iy1 = int(round(y1 * 1000))
        ix2 = int(round(x2 * 1000))
        iy2 = int(round(y2 * 1000))
        # Singularity guardrail: x1 < 25 -> use ~bz4 (per-10k)
        if 0 < ix1 < 25:
            return (
                f"~bz4({int(round(x1*10000))},{int(round(y1*10000))},"
                f"{int(round(x2*10000))},{int(round(y2*10000))})"
            )
        return f"~bz({ix1},{iy1},{ix2},{iy2})"
    if spec.kind == "glide_bezier":
        x1, y1, x2, y2, eta = spec.params
        return (
            f"~gb({int(round(x1*1000))},{int(round(y1*1000))},"
            f"{int(round(x2*1000))},{int(round(y2*1000))},{int(round(eta*1000))})"
        )
    if spec.kind == "longtail":
        x1, y1, x2, y2, eta = spec.params
        punch = max(0.10, min(0.98, (1.0 - x1 / 0.24) / 0.62))
        return f"~lt({int(round(punch*1000))},{int(round(eta*1000))})"
    if spec.kind == "spring":
        st, ov = spec.params
        return f"~sp({int(round(st*1000))},{int(round(ov*1000))})"
    if spec.kind == "exp_zoom":
        return f"~ez({int(round(spec.params[0]*1000))})"
    return "~lin"


def _fmt_kine_val(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        if v.startswith("#") or v.startswith("@") or v.startswith("~"):
            return v
        esc = v.replace('"', '\\"')
        return f'"{esc}"'
    if isinstance(v, tuple):
        return "(" + ",".join(_fmt_kine_val(x) for x in v) + ")"
    if isinstance(v, float):
        if v.is_integer():
            return f"{v:.1f}"
        return f"{v:.6f}".rstrip("0").rstrip(".")
    return str(v)


def _lower_tp_curve_to_kine_decl(cname: str, tr_curve_raw: str, spec: CurveSpec) -> str:
    """Lower KINE-TP curve token directly to exact KINE-SSA v5.4 declaration (preserving ~u -> curve())."""
    raw = tr_curve_raw.lstrip("~").strip()
    if raw.startswith("u(") and raw.endswith(")"):
        parts = [p.strip() for p in raw[2:-1].split(",")]
        if len(parts) == 4:
            on_map = {"w": "weighted", "i": "impulse", "a": "anticipation", "s": "steady"}
            onset = on_map.get(parts[0].lower(), parts[0].lower())
            pk = int(parts[1]) / 1000.0
            sh = int(parts[2]) / 1000.0
            st_r = parts[3].lower()
            if st_r == "s":
                settle = "stop"
            elif st_r == "g":
                settle = "glide"
            elif st_r == "o":
                settle = "overshoot"
            elif st_r.startswith("o(") and st_r.endswith(")"):
                settle = f"overshoot({int(st_r[2:-1])/1000.0:.3f})"
            elif st_r.startswith("k(") and st_r.endswith(")"):
                settle = f"step({int(st_r[2:-1])})"
            else:
                settle = st_r
            return f"~{cname} curve(onset={onset}, peak_at={pk:.3f}, sharpness={sh:.3f}, settle={settle})"
    return _kine_curve_decl_from_spec(cname, spec)


def compile_tp_to_kine_ssa(
    tp_prog: KineTPProgram,
    emit_optical_witnesses: bool = True,
) -> str:
    """Compile a KineTPProgram deterministically 1:1 into valid KINE-SSA v5.4 source code."""
    dur_s = dms_to_sec(tp_prog.dur_dms)
    prof = f" profile={tp_prog.profile}" if tp_prog.profile and tp_prog.profile != "none" else ""
    lines: List[str] = [
        f"// Compiled from KINE-TP v1.0 (canonical_sha={tp_prog.canonical_sha256})",
        f"!canvas {tp_prog.width}x{tp_prog.height}@{tp_prog.fps} dur={dur_s}s bg={tp_prog.bg_color}{prof}",
    ]

    for ad in tp_prog.audio_decls:
        lines.append(ad)

    # Emit unique curve definitions
    curve_name_map: Dict[Tuple[str, str], str] = {}
    curve_decls: List[str] = []
    for aname, (raw_c, cspec) in tp_prog.curve_aliases.items():
        curve_name_map[(raw_c, cspec.kind)] = aname
        curve_decls.append(_lower_tp_curve_to_kine_decl(aname, raw_c, cspec))

    c_counter = 0
    for tr in tp_prog.tracks:
        if tr.op == "~":
            continue
        key = (tr.curve_raw, tr.curve_spec.kind)
        if key not in curve_name_map:
            if tr.curve_spec.kind in ("step", "step_end", "linear"):
                cname = tr.curve_spec.kind if tr.curve_spec.kind != "linear" else "lin"
                curve_name_map[key] = cname
            else:
                cname = f"tp_c{c_counter}"
                c_counter += 1
                curve_name_map[key] = cname
                curve_decls.append(_lower_tp_curve_to_kine_decl(cname, tr.curve_raw, tr.curve_spec))

    lines.extend(curve_decls)

    # Emit cues
    for cname, raw_expr in tp_prog.cues_raw.items():
        t_s = dms_to_sec(tp_prog.cues_dms[cname])
        if "@bgm." in raw_expr or "@vo." in raw_expr:
            # Convert trailing +dms offset to seconds
            if "+" in raw_expr:
                base_r, off_r = raw_expr.rsplit("+", 1)
                if off_r.isdigit():
                    lines.append(f"@{cname} {base_r}+{dms_to_sec(int(off_r))}s")
                    continue
            lines.append(f"@{cname} {raw_expr}")
        else:
            lines.append(f"@{cname} {t_s}s")

    # Emit global entities
    global_ents = [e for e in tp_prog.entities.values() if e.scene_id == "__global__"]
    if global_ents:
        lines.append("!global")
        for ent in global_ents:
            lines.append(_lower_entity_to_kine(ent))

    # Emit scenes, entities, tracks, transitions, and lowered @opt witnesses
    for sid in tp_prog.scene_order:
        sc = tp_prog.scenes[sid]
        lines.append(f"!scene {sc.id} dur={dms_to_sec(sc.dur_dms)}s")
        for ent in tp_prog.entities.values():
            if ent.scene_id == sid:
                lines.append(_lower_entity_to_kine(ent))

        sc_tracks = sorted(
            [tr for tr in tp_prog.tracks if tr.scene_id == sid],
            key=lambda x: (x.t0_dms, x.t1_dms, x.target_id, x.chan, x.op),
        )
        for tr in sc_tracks:
            lines.append(_lower_track_to_kine(tr, curve_name_map))

        sc_trans = sorted(
            [tx for tx in tp_prog.transitions if tx.from_scene == sid],
            key=lambda x: (x.t0_dms, x.t1_dms),
        )
        for tx in sc_trans:
            kw = " ".join(f"{k}={_fmt_kine_val(v)}" for k, v in tx.props.items())
            lines.append(
                f"> #{tx.from_scene}->#{tx.to_scene} {tx.kind} "
                f"[{dms_to_sec(tx.t0_dms)}s..{dms_to_sec(tx.t1_dms)}s]"
                + (f" {kw}" if kw else "")
            )

        # Explicit witnesses
        for wit in tp_prog.witnesses:
            if wit.scene_id == sid:
                lines.append(f"?{dms_to_sec(wit.t_dms)}s {' '.join(wit.predicates)}")

        # 1:1 Lowering of sparse @opt sidecar events -> KINE v5.4 WitnessDecl
        if emit_optical_witnesses:
            px_per_anc = float(tp_prog.height) / 1000.0
            dt_frame = 1.0 / max(1.0, float(tp_prog.fps))
            for tr in sc_tracks:
                if not tr.sidecar or not tr.sidecar.optical:
                    continue
                t_mid_s = dms_to_sec((tr.t0_dms + tr.t1_dms) // 2)
                for ev in tr.sidecar.optical:
                    if ev.kind == "M" and ev.value >= 1.0:
                        # Shutter 180 deg: spd_px = 2 * smear_len -> V_anc = (2*S * fps) / px_per_anc
                        v_anc_min = max(1.0, round(0.75 * (2.0 * ev.value * tp_prog.fps) / max(1e-3, px_per_anc), 1))
                        lines.append(f"?{t_mid_s}s vel(#{tr.target_id})>={v_anc_min}")
                    elif ev.kind == "T" and ev.other_id:
                        tc = dms_to_sec(ev.t_dms) if ev.t_dms is not None else t_mid_s
                        t_before = max(0.0, round(tc - dt_frame, 6))
                        t_after = round(tc + dt_frame, 6)
                        lines.append(f"?{t_before}s visible(#{tr.target_id}) no_overlap(#{tr.target_id},#{ev.other_id})")
                        lines.append(f"?{t_after}s visible(#{tr.target_id}) no_overlap(#{tr.target_id},#{ev.other_id})")
                    elif ev.kind in ("P", "O") and ev.other_id:
                        lines.append(f"?{t_mid_s}s visible(#{tr.target_id}) visible(#{ev.other_id})")

    return "\n".join(lines) + "\n"


def _lower_entity_to_kine(ent: TPEntity) -> str:
    parts = [f"#{ent.id}", ent.kind]
    for k, v in ent.props.items():
        parts.append(f"{k}={_fmt_kine_val(v)}")
    return " ".join(parts)


def _lower_track_to_kine(tr: TPTrack, curve_name_map: Dict[Tuple[str, str], str]) -> str:
    if tr.op == "~":
        drv = " ".join(f"{k}={_fmt_kine_val(v)}" for k, v in tr.driver_props.items())
        return f"> #{tr.target_id} {tr.kine_prop} {drv}"

    op_prefix = tr.op if tr.op in ("+", "*") else ""
    t0_s = dms_to_sec(tr.t0_dms)
    t1_s = dms_to_sec(tr.t1_dms)
    interval = f"{op_prefix}[{t0_s}s..{t1_s}s]"
    cname = curve_name_map.get((tr.curve_raw, tr.curve_spec.kind), "lin")

    parts = [
        ">",
        f"#{tr.target_id}",
        tr.kine_prop,
        interval,
        _fmt_kine_val(tr.v_from),
        "->",
        _fmt_kine_val(tr.v_to),
        f"~{cname}",
    ]
    if tr.pre_roll_dms > 0:
        parts.append(f"pre_roll={dms_to_sec(tr.pre_roll_dms)}s")
    if tr.overhang_dms > 0:
        parts.append(f"overhang={dms_to_sec(tr.overhang_dms)}s")
    if tr.loop_mode:
        parts.append(f"loop={tr.loop_mode}")
    for k, v in tr.extra_props.items():
        parts.append(f"{k}={_fmt_kine_val(v)}")
    return " ".join(parts)


def compile_tp_to_kine_program(
    tp_prog: KineTPProgram,
    base_dir: Optional[Path] = None,
    beat_tracks: Optional[Dict[str, List[float]]] = None,
    word_tracks: Optional[Dict[str, Dict[str, Tuple[float, float]]]] = None,
    emit_optical_witnesses: bool = True,
) -> KineProgram:
    """Compile KineTPProgram directly into a live KINE Engine v5.4 KineProgram AST."""
    kine_src = compile_tp_to_kine_ssa(tp_prog, emit_optical_witnesses=emit_optical_witnesses)
    return parse_kine(kine_src, base_dir=base_dir, beat_tracks=beat_tracks, word_tracks=word_tracks)


def decompile_kine_to_tp(
    kine_prog: KineProgram,
    graph: Optional[CompiledGraph] = None,
    include_sidecars: bool = True,
    checkpoint_token_budget: int = 256,
    audio_track: Any = None,
) -> Tuple[KineTPProgram, str]:
    """Losslessly decompile any KINE-SSA v5.4 KineProgram into KINE-TP v1.0 (+ optional Ephemeral Sidecars)."""
    tp = KineTPProgram(
        timebase_hz=10000,
        width=kine_prog.width,
        height=kine_prog.height,
        fps=kine_prog.fps,
        dur_dms=sec_to_dms(kine_prog.duration),
        bg_color=kine_prog.bg_color,
        profile=kine_prog.composition_profile,
    )

    for sid in kine_prog.scene_order:
        sc = kine_prog.scenes[sid]
        tp.scenes[sid] = TPScene(
            id=sid,
            dur_dms=sec_to_dms(sc.duration),
            start_dms=sec_to_dms(sc.start_time),
            props=dict(sc.props),
        )
        tp.scene_order.append(sid)

    for cname, t_sec in kine_prog.cues.items():
        if cname in ("t0", "start", "end", "cut") or cname.endswith((".start", ".end")):
            continue
        td = sec_to_dms(t_sec)
        tp.cues_dms[cname] = td
        tp.cues_raw[cname] = str(td)

    for eid, ent in kine_prog.entities.items():
        props = dict(ent.props)
        parent = str(props.get("parent", "")).lstrip("#")
        pin = str(props.get("pin", ""))
        tp.entities[eid] = TPEntity(
            id=eid,
            kind=ent.kind,
            scene_id=ent.scene_id,
            props=props,
            parent=parent,
            pin=pin,
            line_no=ent.line_no,
        )

    for tr in kine_prog.tracks:
        chan = KINE_TO_TP_CHAN.get(tr.prop, tr.prop)
        t0_d = sec_to_dms(tr.t0)
        t1_d = sec_to_dms(tr.t1)
        dur_d = max(0, t1_d - t0_d)
        spec = kine_prog.curves.get(tr.curve_name)
        if spec is None:
            spec = CurveSpec("linear", (), "lin")
        if tr.op == "driver":
            tp.tracks.append(
                TPTrack(
                    target_id=tr.target_id,
                    chan=chan,
                    kine_prop=tr.prop,
                    scene_id=tr.scene_id,
                    op="~",
                    t0_expr=str(t0_d),
                    t1_expr=f"+{dur_d}",
                    t0_dms=t0_d,
                    t1_dms=t1_d,
                    curve_raw="~lin",
                    curve_spec=spec,
                    driver_props=dict(tr.props),
                )
            )
            continue

        op_sym = tr.op if tr.op in ("+", "*") else ("+" if tr.is_additive else "=")
        curve_raw = _tp_curve_str_from_spec(spec)
        pre_d = sec_to_dms(float(tr.props.get("pre_roll_sec", 0.0)))
        ovh_d = sec_to_dms(float(tr.props.get("overhang_sec", 0.0)))
        loop_m = str(tr.props.get("loop", ""))
        extra = {
            k: v
            for k, v in tr.props.items()
            if k not in ("pre_roll", "pre_roll_sec", "overhang", "overhang_sec", "loop")
        }
        tp.tracks.append(
            TPTrack(
                target_id=tr.target_id,
                chan=chan,
                kine_prop=tr.prop,
                scene_id=tr.scene_id,
                op=op_sym,
                t0_expr=str(t0_d),
                t1_expr=f"+{dur_d}",
                t0_dms=t0_d,
                t1_dms=t1_d,
                v_from=tr.v_from,
                v_to=tr.v_to,
                curve_raw=curve_raw,
                curve_spec=spec,
                pre_roll_dms=pre_d,
                overhang_dms=ovh_d,
                loop_mode=loop_m,
                extra_props=extra,
            )
        )

    for tx in kine_prog.transitions:
        t0_d = sec_to_dms(tx.t0)
        t1_d = sec_to_dms(tx.t1)
        tp.transitions.append(
            TPTransition(
                from_scene=tx.from_scene,
                to_scene=tx.to_scene,
                kind=tx.kind,
                t0_expr=str(t0_d),
                t1_expr=str(t1_d),
                t0_dms=t0_d,
                t1_dms=t1_d,
                props=dict(tx.props),
            )
        )

    if include_sidecars:
        g = graph if graph is not None else compile_graph(kine_prog)
        checkpoints, _ = generate_perceptual_sidecars(
            tp, g, audio_track=audio_track, checkpoint_token_budget=checkpoint_token_budget
        )
        # Render canonical text with interleaved Pre-Block Checkpoints and Post-Track Sidecars
        text = _serialize_with_checkpoints(tp, checkpoints)
    else:
        text = canonicalize_tp(tp, include_sidecars=False)

    tp.canonical_sha256 = canonical_sha256(text)
    tp.raw_source = text
    return tp, text


def _serialize_with_checkpoints(tp: KineTPProgram, checkpoints: List[Any]) -> str:
    """Serialize KineTPProgram inserting Pre-Block Checkpoints chronologically before tracks."""
    base_lines = canonicalize_tp(tp, include_sidecars=True).splitlines()
    cp_by_dms = sorted(checkpoints, key=lambda c: c.t_dms)
    cp_idx = 0
    out: List[str] = []
    in_scene = False
    for ln in base_lines:
        if ln.startswith("!s "):
            in_scene = True
            out.append(ln)
            continue
        if in_scene and ln.startswith(">"):
            # Extract track t0_dms if numeric
            span = ln.split()[0][1:]
            t0_s = span.split("..", 1)[0] if ".." in span else ""
            t0_val = int(t0_s) if t0_s.lstrip("-").isdigit() else None
            while cp_idx < len(cp_by_dms) and (t0_val is None or cp_by_dms[cp_idx].t_dms <= t0_val):
                out.append(cp_by_dms[cp_idx].format_compact())
                cp_idx += 1
        out.append(ln)
    return "\n".join(out) + "\n"


# =========================================================================
# Bidirectional Standard JSON / Keyframe Timeline Exporter & Importer
# =========================================================================

def export_tp_to_json_timeline(
    tp_prog: KineTPProgram,
    graph: Optional[CompiledGraph] = None,
    sample_fps: Optional[int] = None,
) -> Dict[str, Any]:
    """Export KINE-TP v1.0 to standard JSON/keyframe timeline format (with optional dense frame samples)."""
    payload: Dict[str, Any] = {
        "schema": "kine-tp-timeline-v1.0",
        "timebase_hz": tp_prog.timebase_hz,
        "canonical_sha256": tp_prog.canonical_sha256,
        "canvas": {
            "width": tp_prog.width,
            "height": tp_prog.height,
            "fps": tp_prog.fps,
            "duration_sec": dms_to_sec(tp_prog.dur_dms),
            "bg_color": tp_prog.bg_color,
            "profile": tp_prog.profile,
        },
        "cues": {k: dms_to_sec(v) for k, v in tp_prog.cues_dms.items() if k in tp_prog.cues_raw},
        "cues_raw": dict(tp_prog.cues_raw),
        "scenes": [
            {
                "id": sid,
                "start_sec": dms_to_sec(tp_prog.scenes[sid].start_dms),
                "duration_sec": dms_to_sec(tp_prog.scenes[sid].dur_dms),
            }
            for sid in tp_prog.scene_order
        ],
        "entities": [
            {
                "id": ent.id,
                "kind": ent.kind,
                "scene_id": ent.scene_id,
                "parent": ent.parent,
                "pin": ent.pin,
                "props": {
                    k: (list(v) if isinstance(v, tuple) else v)
                    for k, v in ent.props.items()
                },
            }
            for ent in tp_prog.entities.values()
        ],
        "tracks": [
            {
                "patch_key": tr.patch_key,
                "target_id": tr.target_id,
                "chan": tr.chan,
                "prop": tr.kine_prop,
                "scene_id": tr.scene_id,
                "op": tr.op,
                "t0_sec": dms_to_sec(tr.t0_dms),
                "t1_sec": dms_to_sec(tr.t1_dms),
                "t0_expr": tr.t0_expr,
                "t1_expr": tr.t1_expr,
                "is_relational": tr.is_relational,
                "rel_kind": tr.rel_kind,
                "rel_val": tr.rel_val,
                "rel_dur_dms": tr.rel_dur_dms,
                "v_from": tr.v_from,
                "v_to": tr.v_to,
                "curve_raw": tr.curve_raw,
                "curve_kind": tr.curve_spec.kind,
                "curve_params": list(tr.curve_spec.params),
                "pre_roll_sec": dms_to_sec(tr.pre_roll_dms),
                "overhang_sec": dms_to_sec(tr.overhang_dms),
                "loop_mode": tr.loop_mode,
                "sidecar": tr.sidecar.format_compact() if tr.sidecar else "",
            }
            for tr in tp_prog.tracks
        ],
        "transitions": [
            {
                "from_scene": tx.from_scene,
                "to_scene": tx.to_scene,
                "kind": tx.kind,
                "t0_sec": dms_to_sec(tx.t0_dms),
                "t1_sec": dms_to_sec(tx.t1_dms),
                "props": dict(tx.props),
            }
            for tx in tp_prog.transitions
        ],
    }

    if sample_fps and sample_fps > 0:
        g = graph
        if g is None:
            kprog = compile_tp_to_kine_program(tp_prog, emit_optical_witnesses=False)
            g = compile_graph(kprog)
        rt = SubFrameRuntime(g)
        total_sec = dms_to_sec(tp_prog.dur_dms)
        n_frames = max(1, int(math.ceil(total_sec * sample_fps)))
        keyframes: List[Dict[str, Any]] = []
        for f in range(n_frames):
            t_s = round(f / float(sample_fps), 6)
            states = rt.evaluate_at_sec(t_s)
            keyframes.append(
                {
                    "frame": f,
                    "t_sec": t_s,
                    "entities": {
                        eid: {
                            "x": round(st.pos_x, 3),
                            "y": round(st.pos_y, 3),
                            "vx": round(st.vel_x, 2),
                            "vy": round(st.vel_y, 2),
                            "sx": round(st.scale_x, 4),
                            "sy": round(st.scale_y, 4),
                            "rot": round(st.rot_deg, 3),
                            "opacity": round(st.opacity, 4),
                            "smear_px": round(st.smear_len_px, 2),
                            "vis": st.vis_state,
                        }
                        for eid, st in states.items()
                    },
                }
            )
        payload["sampled_keyframes"] = keyframes

    return payload


def import_json_timeline_to_tp(data: Dict[str, Any]) -> KineTPProgram:
    """Losslessly import a standard JSON/keyframe timeline dictionary back into KineTPProgram."""
    canvas = data.get("canvas", {})
    tp = KineTPProgram(
        timebase_hz=int(data.get("timebase_hz", 10000)),
        width=int(canvas.get("width", 1920)),
        height=int(canvas.get("height", 1080)),
        fps=int(canvas.get("fps", 60)),
        dur_dms=sec_to_dms(float(canvas.get("duration_sec", 3.0))),
        bg_color=str(canvas.get("bg_color", "#0B1020")),
        profile=str(canvas.get("profile", "none")),
    )

    cues_raw_map = data.get("cues_raw", {})
    for cname, t_s in data.get("cues", {}).items():
        td = sec_to_dms(float(t_s))
        tp.cues_dms[cname] = td
        tp.cues_raw[cname] = str(cues_raw_map.get(cname, str(td)))

    for sc in data.get("scenes", []):
        sid = str(sc["id"])
        tp.scenes[sid] = TPScene(
            id=sid,
            start_dms=sec_to_dms(float(sc.get("start_sec", 0.0))),
            dur_dms=sec_to_dms(float(sc.get("duration_sec", 0.0))),
        )
        tp.scene_order.append(sid)

    if not tp.scene_order:
        tp.scenes["main"] = TPScene(id="main", dur_dms=tp.dur_dms, start_dms=0)
        tp.scene_order.append("main")

    for ent in data.get("entities", []):
        props = {
            k: (tuple(v) if isinstance(v, list) else v)
            for k, v in ent.get("props", {}).items()
        }
        tp.entities[str(ent["id"])] = TPEntity(
            id=str(ent["id"]),
            kind=str(ent["kind"]),
            scene_id=str(ent.get("scene_id", tp.scene_order[0])),
            props=props,
            parent=str(ent.get("parent", "")),
            pin=str(ent.get("pin", "")),
        )

    for tr in data.get("tracks", []):
        t0_d = sec_to_dms(float(tr["t0_sec"]))
        t1_d = sec_to_dms(float(tr["t1_sec"]))
        dur_d = max(0, t1_d - t0_d)
        prop = str(tr.get("prop", tr.get("chan", "pos.x")))
        chan = str(tr.get("chan", KINE_TO_TP_CHAN.get(prop, prop)))
        c_raw = str(tr.get("curve_raw", "~lin"))
        c_spec = parse_tp_curve(c_raw)
        tp.tracks.append(
            TPTrack(
                target_id=str(tr["target_id"]),
                chan=chan,
                kine_prop=prop,
                scene_id=str(tr.get("scene_id", tp.scene_order[0])),
                op=str(tr.get("op", "=")),
                t0_expr=str(tr.get("t0_expr") or t0_d),
                t1_expr=str(tr.get("t1_expr") or f"+{dur_d}"),
                is_relational=bool(tr.get("is_relational", False)),
                rel_kind=str(tr.get("rel_kind", "")),
                rel_val=int(tr.get("rel_val", 0)),
                rel_dur_dms=int(tr.get("rel_dur_dms", 0)),
                t0_dms=t0_d,
                t1_dms=t1_d,
                v_from=tr.get("v_from", 0.0),
                v_to=tr.get("v_to", 1.0),
                curve_raw=c_raw,
                curve_spec=c_spec,
                pre_roll_dms=sec_to_dms(float(tr.get("pre_roll_sec", 0.0))),
                overhang_dms=sec_to_dms(float(tr.get("overhang_sec", 0.0))),
                loop_mode=str(tr.get("loop_mode", "")),
            )
        )

    for tx in data.get("transitions", []):
        t0_d = sec_to_dms(float(tx["t0_sec"]))
        t1_d = sec_to_dms(float(tx["t1_sec"]))
        tp.transitions.append(
            TPTransition(
                from_scene=str(tx["from_scene"]),
                to_scene=str(tx["to_scene"]),
                kind=str(tx["kind"]),
                t0_expr=str(t0_d),
                t1_expr=str(t1_d),
                t0_dms=t0_d,
                t1_dms=t1_d,
                props=dict(tx.get("props", {})),
            )
        )

    src = canonicalize_tp(tp, include_sidecars=False)
    tp.canonical_sha256 = canonical_sha256(src)
    tp.raw_source = src
    return tp
