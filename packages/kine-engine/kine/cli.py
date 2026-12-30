"""CLI Entry Point for KINE-SSA v5.5 + KINE-TP v1.0 + KINE-PULSE v1.1 AI-First CPU Video Engine."""

from __future__ import annotations

import argparse
import inspect
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import __version__
from .audio import build_audio_feature_track, load_wav_mono_48k, synthesize_demo_beat_pcm
from .dag import compile_graph
from .dsl import apply_surgical_patch, parse_kine
from .ts_bridge import load_kine_source, transpile_ts_to_kine
from .flow_audit import audit_video_flow, compare_video_flow
from .io_pipeline import parse_kine_with_audio, render_contact_sheet, render_video_cas
from .particles import RigidBodyInit, bake_rigid_physics_2d
from .preview_server import start_preview_server
from .qa_engine import self_heal_program, verify_program
from .scene_inspector import (
    format_inspection_report_text,
    inspect_time_range,
    parse_time_range,
    render_debug_overlay_strip,
    render_error_closeup_strip,
    simulate_patch,
)
from .asset_grid import render_asset_ruler_grid
from .visual_hunter import run_ref_radar, run_visual_hunt
from .am_interop import import_am_xml_to_kine, export_kine_to_am_xml
from .temporal import (
    analyze_video_file_to_tp,
    apply_tp_surgical_patch,
    canonical_sha256,
    canonicalize_tp,
    compile_tp_to_kine_program,
    compile_tp_to_kine_ssa,
    compute_closed_loop_diff,
    decompile_kine_to_tp,
    export_tp_to_json_timeline,
    generate_perceptual_sidecars,
    import_json_timeline_to_tp,
    decode_video_frames_ffmpeg,
    evaluate_reference_gate,
    generate_audit_diff_strip,
    parse_kine_tp,
    transfer_camera_to_kine,
    validate_tp_program,
)


def main(argv: Optional[List[str]] = None) -> int:
    import sys as _sys
    from .deactive import is_module_deactivated, normalize_cli_argv
    raw_argv = list(argv) if argv is not None else _sys.argv[1:]
    norm_argv = normalize_cli_argv(raw_argv)
    parser = argparse.ArgumentParser(
        prog="kine",
        description="KINE-SSA v5.5 + KINE-TP v1.0 + KINE-PULSE v1.1 — AI-First, CPU-Only Programmatic Video & Motion Graphics Engine",
    )
    parser.add_argument("--version", action="version", version=f"kine {__version__}")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ver = sub.add_parser("verify", help="Run <1,200-token categorized exception-driven verification manifest")
    p_ver.add_argument("script", type=Path)
    p_ver.add_argument("--incremental", action="store_true", help="Verify only dirty scenes")
    p_ver.add_argument("--dirty", nargs="*", default=None, help="Explicit dirty scene IDs")
    p_ver.add_argument(
        "--category",
        type=str,
        default=None,
        help="Composable verification categories joined by '+', e.g. mograph_cam+typography_explainer, editorial_cinematic, data_viz, character_vector",
    )
    p_ver.add_argument("--deactive", type=str, default=None, help="User-authorized deactivation targets (e.g. verify,hunter or all)")

    p_heal = sub.add_parser("heal", help="Run 3-iteration autonomous self-healing loop with surgical !patch edits")
    p_heal.add_argument("script", type=Path)
    p_heal.add_argument("-o", "--output", type=Path, default=None, help="Write healed .kine script to path")
    p_heal.add_argument("--max-iter", type=int, default=3, help="Maximum self-healing iterations (default: 3)")
    p_heal.add_argument("--deactive", type=str, default=None, help="User-authorized deactivation targets")

    p_ren = sub.add_parser("render", help="Render .kine script to MP4 via TransitionSpan Closed-GOP L3 CAS")
    p_ren.add_argument("script", type=Path)
    p_ren.add_argument("-o", "--output", type=Path, required=True)
    p_ren.add_argument("--scale", type=float, default=1.0)
    p_ren.add_argument("--cache-dir", type=Path, default=None)
    p_ren.add_argument("--demo-beat", action="store_true", help="Attach deterministic 120 BPM demo audio beat")
    p_ren.add_argument("--alpha", action="store_true", help="Render with alpha channel transparency (RGBA)")
    p_ren.add_argument(
        "--codec",
        type=str,
        default="auto",
        choices=("auto", "h264", "prores", "vp9"),
        help="Output video codec (default: auto)",
    )
    p_ren.add_argument("--workers", type=int, default=0, help="Parallel frame worker processes (0=auto, 1=single-process)")

    p_prev = sub.add_parser("preview", help="Start low-latency HTTP preview server (/health, /manifest, /frame, /physics)")
    p_prev.add_argument("script", type=Path)
    p_prev.add_argument("--host", type=str, default="127.0.0.1")
    p_prev.add_argument("--port", type=int, default=8765)
    p_prev.add_argument("--scale", type=float, default=0.5)

    p_cs = sub.add_parser("contact-sheet", help="Render sparse keyframe contact sheet PNG")
    p_cs.add_argument("script", type=Path)
    p_cs.add_argument("-o", "--output", type=Path, required=True)
    p_cs.add_argument("--frames", type=int, default=8)
    p_cs.add_argument("--cols", type=int, default=4)
    p_cs.add_argument("--deactive", type=str, default=None, help="User-authorized deactivation targets")

    p_pat = sub.add_parser("patch", help="Apply a content-addressed !patch delta to a .kine script")
    p_pat.add_argument("script", type=Path)
    p_pat.add_argument("patch_file", type=Path)
    p_pat.add_argument("-o", "--output", type=Path, default=None)

    p_bake = sub.add_parser("bake-physics", help="Bake 2D rigid-body physics into a content-addressed .kbin track")
    p_bake.add_argument("-o", "--output", type=Path, required=True)
    p_bake.add_argument("--dur", type=float, default=3.0)
    p_bake.add_argument("--fps", type=int, default=60)

    p_aud = sub.add_parser("audio-analyze", help="Run STFT HPSS + DP beat tracking + 240Hz feature analysis")
    p_aud.add_argument("wav", type=Path, nargs="?", default=None, help="Input WAV path (omit for 120 BPM demo)")
    p_aud.add_argument("--dur", type=float, default=4.0, help="Duration in seconds when using demo beat")
    p_aud.add_argument("-o", "--output", type=Path, default=None, help="Optional JSON output path for beat/feature summary")
    p_aud.add_argument("--max-beats", type=int, default=0, help="Maximum beats to include in beats_sec (0 = all beats)")

    # ── KINE-TP v1.0 Temporal-Perceptual DSL Subcommands ───────────────────────
    p_tpc = sub.add_parser("tp-compile", help="Compile a KINE-TP v1.0 (.ktp) script to KINE-SSA v5.4 (.kine)")
    p_tpc.add_argument("script", type=Path, help="Input .ktp script path")
    p_tpc.add_argument("-o", "--output", type=Path, default=None, help="Output .kine path (prints to stdout if omitted)")
    p_tpc.add_argument("--no-witnesses", action="store_true", help="Omit auto-emitted optical witness directives")

    p_tpd = sub.add_parser("tp-decompile", help="Decompile a KINE-SSA v5.4 (.kine) script to KINE-TP v1.0 (.ktp)")
    p_tpd.add_argument("script", type=Path, help="Input .kine script path")
    p_tpd.add_argument("-o", "--output", type=Path, default=None, help="Output .ktp path (prints to stdout if omitted)")
    p_tpd.add_argument("--no-sidecar", action="store_true", help="Emit Canonical Core only (strip ephemeral perceptual sidecars)")
    p_tpd.add_argument("--budget", type=int, default=256, help="Checkpoint token budget (default: 256)")

    p_tpv = sub.add_parser("tp-validate", help="Validate a KINE-TP v1.0 (.ktp) script for causal consistency, time-sync & guardrails")
    p_tpv.add_argument("script", type=Path, help="Input .ktp script path")
    p_tpv.add_argument("--with-sidecar", action="store_true", help="Also emit sidecar-annotated .ktp preview in JSON")

    p_tpp = sub.add_parser("tp-patch", help="Apply a sidecar-invariant surgical !patch delta (#e.p:op@t0) to a .ktp script")
    p_tpp.add_argument("script", type=Path, help="Base .ktp script path")
    p_tpp.add_argument("patch_file", type=Path, help="Patch .ktp file path")
    p_tpp.add_argument("-o", "--output", type=Path, default=None, help="Output patched .ktp path (in-place if omitted)")

    p_tpa = sub.add_parser("tp-analyze", help="Analyze an external video file frame-by-frame into a KINE-TP v1.0 (.ktp) reconstruction")
    p_tpa.add_argument("video", type=Path, help="Input video file (.mp4, .mov, .mkv, etc.)")
    p_tpa.add_argument("-o", "--output", type=Path, default=None, help="Write reconstructed .ktp script to path")
    p_tpa.add_argument("--reference", type=Path, default=None, help="Optional reference .ktp for closed-loop ;DIFF verification")
    p_tpa.add_argument("--max-frames", type=int, default=0, help="Maximum frames to decode (default: 0 = full video)")
    p_tpa.add_argument("--width", type=int, default=480, help="Analysis width in pixels (default: 480)")

    p_tpej = sub.add_parser("tp-export-json", help="Export a KINE-TP v1.0 (.ktp) script to standard bidirectional JSON/keyframe timeline")
    p_tpej.add_argument("script", type=Path, help="Input .ktp script path")
    p_tpej.add_argument("-o", "--output", type=Path, default=None, help="Output JSON path (prints to stdout if omitted)")
    p_tpej.add_argument("--sample-fps", type=int, default=None, help="Optional dense sub-frame sampling FPS (e.g. 60 or 120)")

    p_tpij = sub.add_parser("tp-import-json", help="Import a standard JSON/keyframe timeline back to canonical KINE-TP v1.0 (.ktp)")
    p_tpij.add_argument("json_file", type=Path, help="Input JSON timeline path")
    p_tpij.add_argument("-o", "--output", type=Path, default=None, help="Output .ktp path (prints to stdout if omitted)")

    # ── KINE v5.5 Universal Gate, Diff Audit & Camera Transfer Subcommands ────
    p_gate = sub.add_parser(
        "gate",
        help="Fail-closed channel-selective differential gate (candidate vs reference) with !allow waiver support",
    )
    p_gate.add_argument("candidate", type=Path, help="Candidate rendered video (.mp4)")
    p_gate.add_argument("--ref", type=Path, required=True, help="Reference video (.mp4)")
    p_gate.add_argument("--script", type=Path, default=None, help="Optional .kine script containing !allow waivers")
    p_gate.add_argument(
        "--lock",
        type=str,
        default="rhythm,camera,blur",
        help="Comma-separated dynamics channels to lock (rhythm,camera,blur)",
    )
    p_gate.add_argument(
        "--ref-range",
        type=str,
        default=None,
        help="Optional time range to compare against reference, e.g. 0s..22s",
    )
    p_gate.add_argument(
        "--mode",
        type=str,
        default="strict",
        choices=("strict", "adapt"),
        help="strict = exit 2 on unwaived violations; adapt = advisory exit 0",
    )
    p_gate.add_argument("--waive-all", type=str, default=None, help="Explicitly waive all reference divergences with reason")
    p_gate.add_argument("--max-waivers", type=int, default=6, help="Maximum waived violations allowed in strict mode (default: 6)")
    p_gate.add_argument("--strip-out", type=Path, default=None, help="Optional path to save auto-windowed 30fps diff strip PNG")
    p_gate.add_argument("--max-frames", type=int, default=0, help="Max frames to decode per video (default: 0 = full video)")
    p_gate.add_argument("--width", type=int, default=320, help="Analysis width in pixels (default: 320)")
    p_gate.add_argument("--deactive", type=str, default=None, help="User-authorized deactivation targets")

    p_adiff = sub.add_parser(
        "audit-diff",
        help="Render auto-cropped Top-K 30fps side-by-side Reference / Heatmap / Candidate diff strip PNG",
    )
    p_adiff.add_argument("ref_video", type=Path, help="Reference video (.mp4)")
    p_adiff.add_argument("cand_video", type=Path, help="Candidate video (.mp4)")
    p_adiff.add_argument("-o", "--output", type=Path, required=True, help="Output PNG path")
    p_adiff.add_argument("--lock", type=str, default="rhythm,camera,blur")
    p_adiff.add_argument("--max-frames", type=int, default=0)
    p_adiff.add_argument("--width", type=int, default=320)
    p_adiff.add_argument("--script", type=Path, default=None, help="Optional .kine script to check !deactive directives")
    p_adiff.add_argument("--deactive", type=str, default=None, help="User-authorized deactivation targets")

    p_tcam = sub.add_parser(
        "tp-transfer-cam",
        help="Extract 8-DoF camera trajectory from reference video via KINE-PULSE v1.1 into .kine #cam tracks",
    )
    p_tcam.add_argument("ref_video", type=Path, help="Reference video (.mp4)")
    p_tcam.add_argument("-o", "--output", type=Path, default=None, help="Output .kine file (prints to stdout if omitted)")
    p_tcam.add_argument("--max-frames", type=int, default=0)
    p_tcam.add_argument("--width", type=int, default=320)
    p_tcam.add_argument("--canvas-w", type=int, default=1920)
    p_tcam.add_argument("--canvas-h", type=int, default=1080)

    p_insp = sub.add_parser(
        "inspect",
        help="Run v5.6 spatial-temporal vision inspector over a time range (e.g. --range 5s..9s)",
    )
    p_insp.add_argument("script", type=Path, help="Input .kine script")
    p_insp.add_argument("--range", dest="time_range", default=None, help="Time window e.g. 5s..9s or 5-9 (default: full duration)")
    p_insp.add_argument("--step", type=float, default=0.5, help="Snapshot interval in seconds (default: 0.5)")
    p_insp.add_argument("--format", choices=["text", "json"], default="text", help="Output format")
    p_insp.add_argument("--include-offscreen", action="store_true", help="Include off-screen/invisible entities in snapshots")
    p_insp.add_argument("--max-overrides", type=int, default=3, help="Max entity overrides allowed per scene")
    p_insp.add_argument("--strip-out", type=Path, default=None, help="Optional Set-of-Mark debug overlay PNG output path")
    p_insp.add_argument("--strip-frames", type=int, default=6, help="Max frames in debug overlay strip")
    p_insp.add_argument("--crop-errors", type=Path, default=None, help="Optional zoomed 1:1 close-up PNG strip of spatial errors")
    p_insp.add_argument("--category", type=str, default=None, help="Optional verification category profile (e.g. mograph_cam, editorial_cinematic, data_viz)")
    p_insp.add_argument("-o", "--output", type=Path, default=None, help="Optional report output file")
    p_insp.add_argument("--deactive", type=str, default=None, help="User-authorized deactivation targets")

    p_sim = sub.add_parser(
        "simulate-patch",
        help="Counterfactual dry-run simulator: test a !patch in memory and report spatial-temporal delta",
    )
    p_sim.add_argument("script", type=Path, help="Base .kine script")
    p_sim.add_argument("patch_file", type=Path, help="Patch file containing !patch / !del directives")
    p_sim.add_argument("--range", dest="time_range", default=None, help="Optional time range e.g. 5s..9s")
    p_sim.add_argument("--step", type=float, default=0.5, help="Snapshot step seconds")
    p_sim.add_argument("-o", "--output", type=Path, default=None, help="Optional JSON output file")

    p_grid = sub.add_parser("grid", help="Render labeled pixel/%% coordinate ruler grid & alpha-bbox JSON for a raw raster asset")
    p_grid.add_argument("image", type=Path, help="Input raster image (PNG/JPG)")
    p_grid.add_argument("-o", "--output", type=Path, required=True, help="Output ruler-grid PNG path")
    p_grid.add_argument("--step", type=int, default=100, help="Major ruler step in pixels (default: 100)")
    p_grid.add_argument("--sub-step", type=int, default=25, help="Minor grid step in pixels (default: 25)")
    p_grid.add_argument("--roi", default=None, help="Optional zoom ROI as x0,y0,x1,y1 in pixels")

    p_hunt = sub.add_parser("hunt", help="Run KINE v6.0 Dual-Lens Visual Bug Hunter (zero-shot or --ref)")
    p_hunt.add_argument("--script", type=Path, default=None, help="Path to .kine script")
    p_hunt.add_argument("--video", type=Path, default=None, help="Optional rendered video (.mp4)")
    p_hunt.add_argument("--ref", type=Path, default=None, help="Optional reference video (.mp4) to enable Differential Lens")
    p_hunt.add_argument("--category", default=None, help="Category profile(s), e.g. mograph_cam, editorial_cinematic, animecut")
    p_hunt.add_argument("--top-k", type=int, default=7, help="Max Tier-1 root-cause tickets per round (default: 7)")
    p_hunt.add_argument("--out-dir", type=Path, default=Path("hunt_report"), help="Output directory for MVR strips & triage card")
    p_hunt.add_argument("--micro-render", action="store_true", help="Pre-render 5 frames around each suspect when --video is omitted")
    p_hunt.add_argument("--strict", action="store_true", help="Exit non-zero if Tier-0 blockers or open Tier-1 tickets remain")
    p_hunt.add_argument("--deactive", type=str, default=None, help="User-authorized deactivation targets (e.g. hunter or all)")

    p_hr = sub.add_parser("hunt-ref", help="Pre-coding Reference Radar: extract transition strips & rules from input video")
    p_hr.add_argument("input", type=Path, help="Reference video path (.mp4)")
    p_hr.add_argument("--out-dir", type=Path, default=Path("ref_radar"), help="Output directory for radar strips & ref_radar.md")
    p_hr.add_argument("--top-k", type=int, default=12, help="Max transition hotspots to report (default: 12)")
    p_hr.add_argument("--max-frames", type=int, default=0, help="Frame cap (0 = full duration)")
    p_hr.add_argument("--script", type=Path, default=None, help="Optional .kine script to check !deactive directives")
    p_hr.add_argument("--deactive", type=str, default=None, help="User-authorized deactivation targets")

    p_tk = sub.add_parser("track-kinematics", help="KINE v7.0 5-Stage Kinematic Object & Speed-Graph Tracker")
    p_tk.add_argument("input", type=Path, help="Input video path (.mp4)")
    p_tk.add_argument("-o", "--output", type=Path, default=None, help="Optional JSON output path for full kinematics report")
    p_tk.add_argument("--max-frames", type=int, default=0, help="Frame cap (0 = full duration)")
    p_tk.add_argument("--max-width", type=int, default=240, help="Decode target width for fast tracking (default: 240)")
    p_tk.add_argument("--script", type=Path, default=None, help="Optional .kine script to check !deactive directives")
    p_tk.add_argument("--deactive", type=str, default=None, help="User-authorized deactivation targets")

    p_iam = sub.add_parser("import-am", help="KINE v9.0 Import Alight Motion / AbsentMotion XML project (.xml) to .kine")
    p_iam.add_argument("input", type=Path, help="Input AM/AbsentMotion XML project file")
    p_iam.add_argument("-o", "--output", type=Path, default=None, help="Output .kine file path")

    p_eam = sub.add_parser("export-am", help="KINE v9.0 Export .kine script to Alight Motion / AbsentMotion XML (.xml)")
    p_eam.add_argument("input", type=Path, help="Input .kine script file")
    p_eam.add_argument("-o", "--output", type=Path, default=None, help="Output .xml file path")

    p_pr = sub.add_parser(
        "preview-render",
        aliases=["slice"],
        help="KINE v9.1 Windowed 30fps Preview Render (mandatory when -deactive verify,hunter is active; on-demand in normal mode)",
    )
    p_pr.add_argument("script", type=Path, help="Input .kine script file")
    p_pr.add_argument("--range", dest="time_range", type=str, default=None, help="Target time window, e.g. '1.4s..2.3s' or '1.4-2.3'")
    p_pr.add_argument("--pre-roll", type=str, default="0.4s", help="Automatic pre-roll seconds before range start (default 0.4s)")
    p_pr.add_argument("--fps", type=float, default=30.0, help="Preview frame rate (default 30.0 fps)")
    p_pr.add_argument("--scale", type=float, default=0.5, help="Render resolution scale 0.15..1.0 (default 0.5)")
    p_pr.add_argument("--cols", type=int, default=6, help="Grid columns in preview_30fps_grid.png (default 6)")
    p_pr.add_argument("--auto", action="store_true", help="Automatically detect and render top complex moments (transitions, fast motion, 3D flip, masks)")
    p_pr.add_argument("--max-windows", type=int, default=3, help="Max auto-detected complex windows to render when --auto is set (default 3)")
    p_pr.add_argument("--no-mp4", action="store_true", help="Skip MP4 clip encoding and emit only PNG grid + JSON telemetry")
    p_pr.add_argument("-o", "--out-dir", type=Path, default=Path("preview_render_out"), help="Output directory for preview artifacts")
    p_pr.add_argument("--deactive", type=str, default=None, help="User-authorized deactivation targets")

    p_ts = sub.add_parser(
        "compile",
        aliases=["ts-compile", "js-compile", "py-compile", "transpile"],
        help="KINE v10.3 Compile a TypeScript (.ts), JavaScript (.js), or Python (.py) KINE scene to canonical .kine DSL",
    )
    p_ts.add_argument("script", type=Path, help="Input .ts KINE scene script")
    p_ts.add_argument("-o", "--output", type=Path, default=None, help="Output .kine path (prints to stdout if omitted)")

    p_fa = sub.add_parser(
        "flow-audit",
        help="KINE v10.3 Optical Flow Velocity Profile Auditor (per-10-frame p90 px/f, Spike Ratio, dead frames, curve recommendations)",
    )
    p_fa.add_argument("ref_video", type=Path, help="Reference video path (.mp4)")
    p_fa.add_argument("cand_video", type=Path, nargs="?", default=None, help="Optional candidate video (.mp4) for side-by-side Spike Ratio & dead-frame comparison")
    p_fa.add_argument("--block-size", type=int, default=10, help="Frames per micro-block (default 10)")
    p_fa.add_argument("--dead-threshold", type=float, default=1.0, help="Dead frame threshold in px/frame (default 1.0)")
    p_fa.add_argument("--max-frames", type=int, default=0, help="Max frames to analyze (0 = full video)")
    p_fa.add_argument("-o", "--output", type=Path, default=None, help="Optional JSON report output path")

    args = parser.parse_args(norm_argv)

    if args.cmd == "verify":
        src = load_kine_source(args.script)
        deact = is_module_deactivated("verify", script_text=src, cli_deactive=args.deactive)
        if deact is not None:
            manifest = {
                "verify": {
                    "mode": "deactivated",
                    "categories_active": [],
                    "scenes_checked": [],
                    "status": "DEACTIVATED",
                    "errors": 0,
                    "warnings": 0,
                    "elapsed_ms": 0.0,
                    "deactivated": True,
                    "deactivated_modules": deact["deactivated_modules"],
                    "reason": deact["reason"],
                    "authorized_by": deact["authorized_by"],
                },
                "curves": {},
                "top_violations": [],
                "active_deactivations": deact,
            }
            print(json.dumps(manifest, indent=2))
            return 0
        prog, _audio_pcm, _audio_track = parse_kine_with_audio(src, base_dir=args.script.parent)
        graph = compile_graph(prog, base_dir=args.script.parent)
        dirty = args.dirty if args.incremental and args.dirty else None
        manifest = verify_program(graph, dirty_scenes=dirty, categories=args.category, deactive=args.deactive)
        print(json.dumps(manifest, indent=2))
        return 0 if manifest["verify"]["status"] != "FAIL" else 2

    if args.cmd == "heal":
        src = load_kine_source(args.script)
        deact = is_module_deactivated("verify", script_text=src, cli_deactive=args.deactive)
        if deact is not None:
            print(json.dumps({"status": "DEACTIVATED", "deactivated": True, "active_deactivations": deact}, indent=2))
            return 0
        report = self_heal_program(src, base_dir=args.script.parent, max_iters=args.max_iter)
        if args.output is not None:
            args.output.write_text(report.get("source", src), encoding="utf-8")
        out_rep = {k: v for k, v in report.items() if k != "source"}
        print(json.dumps(out_rep, indent=2))
        return 0 if report.get("status") == "PASS" else 2

    if args.cmd == "render":
        src = load_kine_source(args.script)
        prog, audio_pcm, audio_track = parse_kine_with_audio(src, base_dir=args.script.parent)
        graph = compile_graph(prog, base_dir=args.script.parent)
        if audio_pcm is None and args.demo_beat:
            audio_pcm = synthesize_demo_beat_pcm(prog.duration)
            audio_track = build_audio_feature_track(audio_pcm)
        render_kwargs: Dict[str, Any] = {
            "cache_dir": args.cache_dir,
            "scale": args.scale,
            "audio_pcm": audio_pcm,
            "audio_track": audio_track,
        }
        sig_params = inspect.signature(render_video_cas).parameters
        accepts_varkw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig_params.values())
        if "alpha" in sig_params or accepts_varkw:
            render_kwargs["alpha"] = args.alpha
        if "codec" in sig_params or accepts_varkw:
            render_kwargs["codec"] = args.codec
        if "workers" in sig_params or accepts_varkw:
            render_kwargs["workers"] = args.workers
        stats = render_video_cas(graph, args.output, **render_kwargs)
        print(json.dumps(stats, indent=2))
        return 0

    if args.cmd == "preview":
        src = load_kine_source(args.script)
        prog, _audio_pcm, audio_track = parse_kine_with_audio(src, base_dir=args.script.parent)
        graph = compile_graph(prog, base_dir=args.script.parent)
        srv = start_preview_server(graph, host=args.host, port=args.port, audio_track=audio_track)
        print(json.dumps({"status": "running", "url": srv.url}))
        try:
            import time
            while True:
                time.sleep(0.5)
        except KeyboardInterrupt:
            srv.shutdown()
        return 0

    if args.cmd == "contact-sheet":
        src = load_kine_source(args.script)
        deact = is_module_deactivated("contact-sheet", script_text=src, cli_deactive=args.deactive)
        if deact is not None:
            print(json.dumps({"status": "DEACTIVATED", "deactivated": True, "active_deactivations": deact}, indent=2))
            return 0
        prog, _audio_pcm, audio_track = parse_kine_with_audio(src, base_dir=args.script.parent)
        graph = compile_graph(prog, base_dir=args.script.parent)
        out = render_contact_sheet(graph, args.output, n_frames=args.frames, cols=args.cols, audio_track=audio_track)
        print(json.dumps({"contact_sheet": str(out)}, indent=2))
        return 0

    if args.cmd == "patch":
        base_src = load_kine_source(args.script)
        patch_src = args.patch_file.read_text(encoding="utf-8")
        patched, rep = apply_surgical_patch(base_src, patch_src)
        target = args.output or args.script
        target.write_text(patched, encoding="utf-8")
        print(json.dumps(rep, indent=2))
        return 0

    if args.cmd == "bake-physics":
        bodies = [
            RigidBodyInit(1, -180.0, 280.0, vx=140.0, vy=50.0, radius=42.0, mass=1.5, bounce=0.55),
            RigidBodyInit(2, 160.0, 320.0, vx=-130.0, vy=0.0, radius=42.0, mass=1.5, bounce=0.55),
        ]
        rep = bake_rigid_physics_2d(bodies, duration=args.dur, fps=args.fps, out_path=args.output)
        rep.pop("track", None)
        rep["output"] = str(args.output)
        print(json.dumps(rep, indent=2))
        return 0

    if args.cmd == "audio-analyze":
        if args.wav is not None:
            pcm = load_wav_mono_48k(args.wav)
            atrack = build_audio_feature_track(pcm)
        else:
            pcm = synthesize_demo_beat_pcm(args.dur)
            atrack = build_audio_feature_track(pcm)
        all_beats = list(atrack.beats)
        beats_out = all_beats[: args.max_beats] if args.max_beats and args.max_beats > 0 else all_beats
        summary: Dict[str, Any] = {
            "duration_sec": round(atrack.duration_sec, 3),
            "ticks_240hz": atrack.ticks,
            "onsets_count": len(atrack.onset_times),
            "beats_count": len(all_beats),
            "beats_sec": [round(b, 3) for b in beats_out],
            "phr_mean": round(atrack.phr_mean, 4),
            "crest_factor": round(atrack.crest_factor, 4),
            "content_hash": atrack.content_hash,
        }
        if args.output is not None:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
            summary["written_to"] = str(args.output)
        print(json.dumps(summary, indent=2))
        return 0

    # ── KINE-TP v1.0 Handlers ──────────────────────────────────────────────────
    if args.cmd == "tp-compile":
        src = load_kine_source(args.script)
        tp_prog = parse_kine_tp(src)
        kine_ssa = compile_tp_to_kine_ssa(tp_prog, emit_optical_witnesses=not args.no_witnesses)
        if args.output is not None:
            args.output.write_text(kine_ssa, encoding="utf-8")
            print(json.dumps({
                "status": "OK",
                "output": str(args.output),
                "canonical_sha256": canonical_sha256(src),
                "scenes": len(tp_prog.scenes),
                "tracks": len(tp_prog.tracks),
            }, indent=2))
        else:
            print(kine_ssa)
        return 0

    if args.cmd == "tp-decompile":
        src = load_kine_source(args.script)
        kine_prog, _audio_pcm, audio_track = parse_kine_with_audio(src, base_dir=args.script.parent)
        graph = compile_graph(kine_prog, base_dir=args.script.parent)
        tp_prog, tp_text = decompile_kine_to_tp(
            kine_prog,
            graph=graph,
            include_sidecars=not args.no_sidecar,
            checkpoint_token_budget=args.budget,
            audio_track=audio_track,
        )
        if args.output is not None:
            args.output.write_text(tp_text, encoding="utf-8")
            print(json.dumps({
                "status": "OK",
                "output": str(args.output),
                "canonical_sha256": canonical_sha256(tp_text),
                "scenes": len(tp_prog.scenes),
                "tracks": len(tp_prog.tracks),
                "checkpoints": len(tp_prog.checkpoints),
            }, indent=2))
        else:
            print(tp_text)
        return 0

    if args.cmd == "tp-validate":
        src = load_kine_source(args.script)
        tp_prog = parse_kine_tp(src)
        kine_prog = compile_tp_to_kine_program(tp_prog, base_dir=args.script.parent)
        graph = compile_graph(kine_prog, base_dir=args.script.parent)
        report = validate_tp_program(tp_prog, graph=graph)
        if args.with_sidecar:
            generate_perceptual_sidecars(tp_prog, graph)
            report["annotated_ktp"] = canonicalize_tp(tp_prog, include_sidecars=True)
        print(json.dumps(report, indent=2))
        return 0 if report.get("status") != "FAIL" else 2

    if args.cmd == "tp-patch":
        base_src = load_kine_source(args.script)
        patch_src = args.patch_file.read_text(encoding="utf-8")
        patched, rep = apply_tp_surgical_patch(base_src, patch_src)
        target = args.output or args.script
        target.write_text(patched, encoding="utf-8")
        print(json.dumps(rep, indent=2))
        return 0

    if args.cmd == "tp-analyze":
        res = analyze_video_file_to_tp(args.video, max_frames=args.max_frames, target_w=args.width)
        if args.output is not None:
            args.output.write_text(res.tp_source, encoding="utf-8")
        out_payload: Dict[str, Any] = {
            "status": "OK",
            "video": str(args.video),
            "width": res.width,
            "height": res.height,
            "fps": res.fps,
            "frame_count": len(res.camera_dx_per_frame) + 1,
            "duration_sec": round(res.duration_sec, 4),
            "canonical_sha256": canonical_sha256(res.tp_source),
            "tracked_entities": len(res.tp_program.entities),
            "transitions": res.transitions,
            "stagger_groups": res.stagger_groups,
            "anomalies": [
                {
                    "code": a.code,
                    "severity": a.severity,
                    "frame_idx": a.frame_idx,
                    "t_dms": a.t_dms,
                    "magnitude": a.magnitude,
                    "detail": a.detail,
                }
                for a in res.anomalies
            ],
        }
        if args.output is not None:
            out_payload["output"] = str(args.output)
        if args.reference is not None:
            ref_tp = parse_kine_tp(args.reference.read_text(encoding="utf-8"))
            out_payload["closed_loop_diff"] = compute_closed_loop_diff(ref_tp, res.tp_program)
        print(json.dumps(out_payload, indent=2))
        return 0

    if args.cmd == "tp-export-json":
        src = load_kine_source(args.script)
        tp_prog = parse_kine_tp(src)
        graph = None
        if args.sample_fps is not None:
            kine_prog = compile_tp_to_kine_program(tp_prog, base_dir=args.script.parent)
            graph = compile_graph(kine_prog, base_dir=args.script.parent)
        payload = export_tp_to_json_timeline(tp_prog, graph=graph, sample_fps=args.sample_fps)
        text = json.dumps(payload, indent=2)
        if args.output is not None:
            args.output.write_text(text, encoding="utf-8")
            print(json.dumps({"status": "OK", "output": str(args.output), "canonical_sha256": payload["canonical_sha256"]}, indent=2))
        else:
            print(text)
        return 0

    if args.cmd == "tp-import-json":
        data = json.loads(args.json_file.read_text(encoding="utf-8"))
        tp_prog = import_json_timeline_to_tp(data)
        ktp_text = canonicalize_tp(tp_prog, include_sidecars=False)
        if args.output is not None:
            args.output.write_text(ktp_text, encoding="utf-8")
            print(json.dumps({"status": "OK", "output": str(args.output), "canonical_sha256": canonical_sha256(ktp_text)}, indent=2))
        else:
            print(ktp_text)
        return 0

    # ── KINE v5.5 Gate, Diff Audit & Camera Transfer Handlers ──────────────────
    def _parse_ref_range(spec: Optional[str]):
        if not spec:
            return None
        parts = [p.strip().rstrip("s") for p in spec.split("..")]
        if len(parts) != 2:
            raise ValueError(f"Invalid --ref-range {spec!r}; expected e.g. 0s..22s")
        return (float(parts[0]), float(parts[1]))

    if args.cmd == "gate":
        deact = is_module_deactivated("gate", script_path=args.script, cli_deactive=args.deactive)
        if deact is not None:
            print(json.dumps({"status": "DEACTIVATED", "deactivated": True, "violations": [], "active_deactivations": deact}, indent=2))
            return 0
        ref_frames, ref_fps, _, _ = decode_video_frames_ffmpeg(args.ref, max_frames=args.max_frames, target_w=args.width)
        cand_frames, _cand_fps, _, _ = decode_video_frames_ffmpeg(args.candidate, max_frames=args.max_frames, target_w=args.width)
        waivers = ()
        if args.script is not None:
            prog, _apcm, _atrk = parse_kine_with_audio(load_kine_source(args.script), base_dir=args.script.parent)
            waivers = tuple(prog.waivers)
        locks = tuple(c.strip() for c in args.lock.split(",") if c.strip())
        rep = evaluate_reference_gate(
            ref_frames=ref_frames,
            cand_frames=cand_frames,
            fps=ref_fps,
            locks=locks,
            ref_range=_parse_ref_range(args.ref_range),
            waivers=waivers,
            waive_all=args.waive_all,
            mode=args.mode,
            max_waivers=args.max_waivers,
        )
        payload = rep.to_dict()
        if args.strip_out is not None:
            strip_p = generate_audit_diff_strip(ref_frames, cand_frames, rep, args.strip_out)
            payload["diff_strip"] = str(strip_p)
        print(json.dumps(payload, indent=2))
        return rep.exit_code

    if args.cmd == "audit-diff":
        deact = is_module_deactivated("gate", script_path=args.script, cli_deactive=args.deactive)
        if deact is not None:
            print(json.dumps({"status": "DEACTIVATED", "deactivated": True, "violations": 0, "active_deactivations": deact}, indent=2))
            return 0
        ref_frames, ref_fps, _, _ = decode_video_frames_ffmpeg(args.ref_video, max_frames=args.max_frames, target_w=args.width)
        cand_frames, _cand_fps, _, _ = decode_video_frames_ffmpeg(args.cand_video, max_frames=args.max_frames, target_w=args.width)
        locks = tuple(c.strip() for c in args.lock.split(",") if c.strip())
        rep = evaluate_reference_gate(
            ref_frames=ref_frames,
            cand_frames=cand_frames,
            fps=ref_fps,
            locks=locks,
            mode="adapt",
        )
        strip_p = generate_audit_diff_strip(ref_frames, cand_frames, rep, args.output)
        print(json.dumps({
            "status": "OK",
            "diff_strip": str(strip_p),
            "gate_status": rep.status,
            "violations": len(rep.violations),
        }, indent=2))
        return 0

    if args.cmd == "tp-transfer-cam":
        res = transfer_camera_to_kine(
            args.ref_video,
            max_frames=args.max_frames,
            target_w=args.width,
            canvas_w=args.canvas_w,
            canvas_h=args.canvas_h,
        )
        if args.output is not None:
            args.output.write_text(res["kine_source"], encoding="utf-8")
            out_meta = {k: v for k, v in res.items() if k != "kine_source"}
            out_meta["output"] = str(args.output)
            print(json.dumps(out_meta, indent=2))
        else:
            print(res["kine_source"])
        return 0

    if args.cmd == "inspect":
        src = load_kine_source(args.script)
        deact = is_module_deactivated("inspect", script_text=src, cli_deactive=args.deactive)
        if deact is not None:
            rep = {"status": "DEACTIVATED", "deactivated": True, "summary": {"errors": 0, "warnings": 0, "suspects": 0, "status": "DEACTIVATED"}, "issues": [], "active_deactivations": deact}
            out_str = json.dumps(rep, indent=2)
            if args.output is not None:
                args.output.write_text(out_str, encoding="utf-8")
            else:
                print(out_str)
            return 0
        prog, _audio_pcm, audio_track = parse_kine_with_audio(src, base_dir=args.script.parent)
        graph = compile_graph(prog, base_dir=args.script.parent)
        t0, t1 = parse_time_range(args.time_range, prog.duration)
        rep = inspect_time_range(
            graph,
            t_start=t0,
            t_end=t1,
            step_sec=args.step,
            audio_track=audio_track,
            max_overrides_per_scene=args.max_overrides,
            categories=args.category,
            include_offscreen=args.include_offscreen,
        )
        if args.strip_out is not None:
            sp = render_debug_overlay_strip(
                graph, t_start=t0, t_end=t1, out_path=args.strip_out, max_frames=args.strip_frames, audio_track=audio_track
            )
            rep["debug_overlay_strip"] = str(sp)
        if args.crop_errors is not None:
            cp = render_error_closeup_strip(graph, rep, out_path=args.crop_errors, audio_track=audio_track)
            if cp is not None:
                rep["error_closeup_strip"] = str(cp)
        out_str = json.dumps(rep, indent=2) if args.format == "json" else format_inspection_report_text(rep)
        if args.output is not None:
            args.output.write_text(out_str, encoding="utf-8")
        else:
            print(out_str)
        return 0 if rep["summary"]["errors"] == 0 else 2

    if args.cmd == "simulate-patch":
        base_src = load_kine_source(args.script)
        patch_src = args.patch_file.read_text(encoding="utf-8")
        prog_tmp = parse_kine(base_src, base_dir=args.script.parent)
        t0, t1 = parse_time_range(args.time_range, prog_tmp.duration)
        delta = simulate_patch(
            base_src,
            patch_src,
            base_dir=args.script.parent,
            t_start=t0,
            t_end=t1,
            step_sec=args.step,
        )
        out_str = json.dumps(delta, indent=2)
        if args.output is not None:
            args.output.write_text(out_str, encoding="utf-8")
        else:
            print(out_str)
        return 0 if delta["safe_to_apply"] else 2

    if args.cmd == "grid":
        roi_tup = None
        if args.roi:
            parts = [int(p.strip()) for p in args.roi.split(",")]
            if len(parts) != 4:
                raise ValueError("--roi expects x0,y0,x1,y1")
            roi_tup = (parts[0], parts[1], parts[2], parts[3])
        meta = render_asset_ruler_grid(args.image, args.output, step_px=args.step, sub_step_px=args.sub_step, roi=roi_tup)
        print(json.dumps(meta, indent=2))
        return 0

    if args.cmd == "hunt":
        cats = [c.strip() for c in str(args.category).split("+") if c.strip()] if args.category else None
        rep = run_visual_hunt(
            script_path=str(args.script) if args.script else None,
            video_path=str(args.video) if args.video else None,
            ref_path=str(args.ref) if args.ref else None,
            categories=cats,
            top_k=args.top_k,
            out_dir=str(args.out_dir),
            micro_render=bool(args.micro_render),
            deactive=args.deactive,
        )
        print(json.dumps(rep, indent=2))
        if rep["status"] == "DEACTIVATED":
            return 0
        if rep["status"] == "BLOCKED_TIER0":
            return 2
        if args.strict and rep["status"] != "PASS":
            return 2
        return 0

    if args.cmd == "hunt-ref":
        rep = run_ref_radar(
            ref_path=str(args.input),
            out_dir=str(args.out_dir),
            top_k=args.top_k,
            max_frames=args.max_frames,
            script_path=str(args.script) if args.script else None,
            deactive=args.deactive,
        )
        print(json.dumps(rep, indent=2))
        return 0

    if args.cmd == "track-kinematics":
        deact = is_module_deactivated("kinematics", script_path=args.script, cli_deactive=args.deactive)
        if deact is not None:
            rep = {"status": "DEACTIVATED", "deactivated": True, "active_deactivations": deact, "objects": [], "camera": {}}
            if args.output is not None:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(json.dumps(rep, indent=2), encoding="utf-8")
                rep["output"] = str(args.output)
            print(json.dumps(rep, indent=2))
            return 0
        from .temporal.kinematics_tracker import track_video_kinematics

        frames, fps, w, h = decode_video_frames_ffmpeg(
            args.input,
            max_frames=args.max_frames,
            target_w=args.max_width if args.max_width > 0 else None,
        )
        rep = track_video_kinematics(frames, fps=fps)
        rep["video"] = str(args.input)
        rep["width"] = int(w)
        rep["height"] = int(h)
        if args.output is not None:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(rep, indent=2), encoding="utf-8")
            rep["output"] = str(args.output)
        print(json.dumps(rep, indent=2))
        return 0

    if args.cmd == "import-am":
        xml_text = args.input.read_text(encoding="utf-8")
        rep = import_am_xml_to_kine(xml_text)
        if args.output is not None:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(rep.kine_source, encoding="utf-8")
        else:
            print(rep.kine_source)
        print(json.dumps({
            "status": "OK",
            "source": str(args.input),
            "output": str(args.output) if args.output else None,
            "layers_imported": rep.layers_imported,
            "effects_mapped": rep.effects_mapped,
            "effects_unmapped": rep.effects_unmapped,
            "warnings": rep.warnings,
        }, indent=2))
        return 0

    if args.cmd == "export-am":
        kine_text = load_kine_source(args.input)
        xml_out = export_kine_to_am_xml(kine_text)
        if args.output is not None:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(xml_out, encoding="utf-8")
            print(json.dumps({"status": "OK", "source": str(args.input), "output": str(args.output), "bytes": len(xml_out)}, indent=2))
        else:
            print(xml_out)
        return 0

    if args.cmd in ("preview-render", "slice"):
        from .preview_render import detect_complex_windows, parse_time_token, run_preview_render
        _pre_roll_val = parse_time_token(args.pre_roll)
        if args.auto or not args.time_range:
            prog_pr = parse_kine(load_kine_source(args.script), base_dir=args.script.parent)
            graph_pr = compile_graph(prog_pr)
            wins = detect_complex_windows(graph_pr, max_windows=args.max_windows, sort_by="time")
            reports = []
            for idx_w, w_obj in enumerate(wins, 1):
                sub_dir = args.out_dir / f"win_{idx_w:02d}_{w_obj.t_start:.2f}s_{w_obj.t_end:.2f}s"
                rep_w = run_preview_render(
                    graph_pr,
                    range_str=f"{w_obj.t_start:.3f}s..{w_obj.t_end:.3f}s",
                    out_dir=sub_dir,
                    pre_roll_sec=_pre_roll_val,
                    fps=args.fps,
                    scale=args.scale,
                    cols=args.cols,
                    encode_mp4=(not args.no_mp4),
                    cli_deactive=args.deactive,
                )
                rep_w["detected_window"] = w_obj.to_dict()
                reports.append(rep_w)
            print(json.dumps({"status": "PASS", "mode": "auto", "window_count": len(reports), "windows": reports}, indent=2))
            return 0
        rep_pr = run_preview_render(
            args.script,
            range_str=args.time_range,
            out_dir=args.out_dir,
            pre_roll_sec=_pre_roll_val,
            fps=args.fps,
            scale=args.scale,
            cols=args.cols,
            encode_mp4=(not args.no_mp4),
            cli_deactive=args.deactive,
        )
        print(json.dumps(rep_pr, indent=2))
        return 0

    if args.cmd in ("compile", "ts-compile", "js-compile", "py-compile", "transpile"):
        kine_out = load_kine_source(args.script)
        if args.output is not None:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(kine_out, encoding="utf-8")
            print(json.dumps({"status": "OK", "source": str(args.script), "output": str(args.output), "bytes": len(kine_out)}, indent=2))
        else:
            print(kine_out, end="")
        return 0

    if args.cmd == "flow-audit":
        if args.cand_video is not None:
            rep = compare_video_flow(
                args.ref_video,
                args.cand_video,
                block_size=args.block_size,
                dead_threshold_px=args.dead_threshold,
                max_frames=args.max_frames,
            )
        else:
            rep = audit_video_flow(
                args.ref_video,
                block_size=args.block_size,
                dead_threshold_px=args.dead_threshold,
                max_frames=args.max_frames,
            )
        out_json = json.dumps(rep, indent=2)
        if args.output is not None:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(out_json, encoding="utf-8")
        print(out_json)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
