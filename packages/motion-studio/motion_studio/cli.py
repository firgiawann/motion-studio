"""Unified `motion` CLI with `--json` and `--dry-run` support on every command."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import __version__, find_repo_root
from .am_harvester import harvest_am_xml
from .director import plan_adaptive_blocks
from .distiller import LearnedVault
from .doctor import run_doctor
from .explainer3d.render3d import render_story_frames
from .exporters import export_gemini_web
from .rigging import compute_min_safe_zoom
from .schema import CATEGORIES, load_all_presets
from .sound import synth_documentary_bed, synth_whoosh, write_wav_mono


def _emit(payload: Dict[str, Any], as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(json.dumps(payload, indent=2, ensure_ascii=False))


def _add_common_flags(p: argparse.ArgumentParser) -> None:
    p.add_argument("--json", action="store_true", dest="as_json", help="Emit machine-readable JSON output")
    p.add_argument("--dry-run", action="store_true", help="Validate and preview action without modifying files")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="motion",
        description="Motion Studio CLI — Unified KINE, Remotion, 3D Studio, Universal Presets & Recursive Learning",
    )
    parser.add_argument("--version", action="version", version=f"motion {__version__}")
    sub = parser.add_subparsers(dest="cmd", required=True)

    # doctor
    p_doc = sub.add_parser("doctor", help="Check Python deps, ffmpeg, Chrome, gcc, SIMD, fonts, and asset budgets")
    _add_common_flags(p_doc)

    # plan
    p_plan = sub.add_parser("plan", help="Generate adaptive -Ndetik block plan with 10-frame sub-iterations")
    p_plan.add_argument("--dur", type=float, default=9.0, help="Total duration in seconds")
    p_plan.add_argument("--block", type=float, default=3.0, help="Block size N in seconds (-Ndetik)")
    p_plan.add_argument("--fps", type=int, default=30, help="Frame rate (default 30)")
    p_plan.add_argument("--style", type=str, default="editorial-scrapbook")
    p_plan.add_argument("--mode", choices=("ex-nihilo", "remake"), default="ex-nihilo")
    p_plan.add_argument("-o", "--output", type=Path, default=None)
    _add_common_flags(p_plan)

    # library
    p_lib = sub.add_parser("library", help="List or search universal cross-engine presets")
    p_lib.add_argument("--category", choices=CATEGORIES, default=None)
    p_lib.add_argument("--tag", type=str, default=None)
    _add_common_flags(p_lib)

    # learn
    p_learn = sub.add_parser("learn", help="Recursive learning vault: harvest AM XML, list, stats, or promote")
    lsub = p_learn.add_subparsers(dest="learn_cmd", required=True)

    pl_list = lsub.add_parser("list", help="List entries in library/learned/")
    pl_list.add_argument("--category", choices=CATEGORIES, default=None)
    pl_list.add_argument("--stage", choices=("candidate", "learned", "promoted"), default=None)
    _add_common_flags(pl_list)

    pl_stats = lsub.add_parser("stats", help="Show vault statistics and size budget utilization")
    _add_common_flags(pl_stats)

    pl_prom = lsub.add_parser("promote", help="Promote an entry through quality gate (candidate -> learned -> promoted)")
    pl_prom.add_argument("entry_id", type=str)
    pl_prom.add_argument("--min-confidence", type=float, default=0.7)
    _add_common_flags(pl_prom)

    pl_am = lsub.add_parser("am-xml", help="Safely harvest curves & null rigs from an Alight Motion XML file")
    pl_am.add_argument("xml_file", type=Path)
    pl_am.add_argument("--source", type=str, default=None)
    pl_am.add_argument("--license", dest="license_id", type=str, default="user-supplied")
    pl_am.add_argument("--stage", choices=("candidate", "learned"), default="candidate")
    _add_common_flags(pl_am)

    # overscan
    p_ov = sub.add_parser("overscan", help="Compute exact 4-corner zero-black-canvas minimum zoom")
    p_ov.add_argument("--width", type=float, default=1080)
    p_ov.add_argument("--height", type=float, default=1920)
    p_ov.add_argument("--tx", type=float, default=0.0)
    p_ov.add_argument("--ty", type=float, default=0.0)
    p_ov.add_argument("--roll", type=float, default=0.0)
    p_ov.add_argument("--yaw", type=float, default=0.0)
    p_ov.add_argument("--pitch", type=float, default=0.0)
    p_ov.add_argument("--blur", type=float, default=0.0)
    _add_common_flags(p_ov)

    # sound
    p_snd = sub.add_parser("sound", help="Synthesize $0 procedural documentary bed or airy cut whoosh WAV")
    p_snd.add_argument("kind", choices=("bed", "whoosh"))
    p_snd.add_argument("-o", "--output", type=Path, required=True)
    p_snd.add_argument("--dur", type=float, default=4.0)
    p_snd.add_argument("--bpm", type=float, default=96.0)
    p_snd.add_argument("--seed", type=int, default=3)
    _add_common_flags(p_snd)

    # render3d
    p_r3d = sub.add_parser("render3d", help="Render frames from a story.json via offline assets/studio3d")
    p_r3d.add_argument("story_json", type=Path)
    p_r3d.add_argument("-o", "--out-dir", type=Path, required=True)
    p_r3d.add_argument("--times", type=str, default="0.0,1.5,3.0")
    p_r3d.add_argument("--width", type=int, default=720)
    p_r3d.add_argument("--height", type=int, default=1280)
    _add_common_flags(p_r3d)

    # export
    p_exp = sub.add_parser("export", help="Export platform integration packs (e.g. gemini-web)")
    p_exp.add_argument("target", choices=("gemini-web",))
    _add_common_flags(p_exp)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    root = find_repo_root()

    if args.cmd == "doctor":
        rep = run_doctor(repo_root=root)
        rep["dry_run"] = args.dry_run
        _emit(rep, args.as_json)
        return 0 if rep["status"] != "FAIL" else 1

    if args.cmd == "plan":
        plan = plan_adaptive_blocks(args.dur, args.block, args.fps, args.style, args.mode)
        plan["dry_run"] = args.dry_run
        if args.output and not args.dry_run:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            plan["written_to"] = str(args.output)
        _emit(plan, args.as_json)
        return 0

    if args.cmd == "library":
        items = load_all_presets(category=args.category, tag=args.tag, repo_root=root)
        _emit({"count": len(items), "dry_run": args.dry_run, "presets": items}, args.as_json)
        return 0

    if args.cmd == "learn":
        vault = LearnedVault(repo_root=root)
        if args.learn_cmd == "list":
            rows = vault.list_entries(category=args.category, stage=args.stage)
            _emit({"count": len(rows), "dry_run": args.dry_run, "entries": rows}, args.as_json)
            return 0
        if args.learn_cmd == "stats":
            st = vault.stats()
            st["dry_run"] = args.dry_run
            _emit(st, args.as_json)
            return 0
        if args.learn_cmd == "promote":
            res = vault.promote(args.entry_id, min_confidence=args.min_confidence, dry_run=args.dry_run)
            _emit(res, args.as_json)
            return 0
        if args.learn_cmd == "am-xml":
            xml_text = args.xml_file.read_text(encoding="utf-8")
            src = args.source or str(args.xml_file)
            res = harvest_am_xml(
                xml_text, source=src, license_id=args.license_id, repo_root=root, stage=args.stage, dry_run=args.dry_run
            )
            _emit(res, args.as_json)
            return 0

    if args.cmd == "overscan":
        z = compute_min_safe_zoom(
            args.width, args.height, args.tx, args.ty, args.roll, args.yaw, args.pitch, dof_blur_px=args.blur
        )
        _emit({"min_safe_zoom": z, "dry_run": args.dry_run}, args.as_json)
        return 0

    if args.cmd == "sound":
        if args.dry_run:
            _emit({"dry_run": True, "kind": args.kind, "output": str(args.output), "dur": args.dur}, args.as_json)
            return 0
        sig = synth_documentary_bed(args.dur, bpm=args.bpm, seed=args.seed) if args.kind == "bed" else synth_whoosh(args.dur, seed=args.seed)
        out = write_wav_mono(args.output, sig)
        _emit({"dry_run": False, "kind": args.kind, "output": str(out), "samples": int(len(sig))}, args.as_json)
        return 0

    if args.cmd == "render3d":
        story = json.loads(args.story_json.read_text(encoding="utf-8"))
        times = [float(x) for x in args.times.split(",") if x.strip()]
        if args.dry_run:
            _emit({"dry_run": True, "story": story.get("title"), "times": times, "out_dir": str(args.out_dir)}, args.as_json)
            return 0
        paths = render_story_frames(story, times, args.out_dir, width=args.width, height=args.height, repo_root=root)
        _emit({"dry_run": False, "frames": [str(p) for p in paths]}, args.as_json)
        return 0

    if args.cmd == "export":
        res = export_gemini_web(repo_root=root, dry_run=args.dry_run)
        _emit(res, args.as_json)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
