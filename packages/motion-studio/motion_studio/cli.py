"""Unified `motion` CLI with `--json` and `--dry-run` support on every command."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import __version__, find_repo_root
from .am_harvester import harvest_am_xml
from .animatic import analyze_animatic_recipe, build_animatic
from .director import plan_adaptive_blocks
from .distiller import LearnedVault
from .doctor import run_doctor
from .explainer3d.render3d import render_story_frames
from .exporters import export_gemini_web
from .preview import build_mobile_preview_html
from .qa_geometry import evaluate_video, inspect_geometry, validate_seam_ledger
from .rigging import compute_min_safe_zoom
from .schema import CATEGORIES, load_all_presets
from .sound import BGM_MOODS, SFX_KINDS, synth_bgm, synth_sfx, write_wav_mono
from .window import MAX_WINDOW_SEC, build_slowmo_contact_sheets, inspect_window


def _load_beats_json(beats_path: Optional[Path]) -> Optional[List[float]]:
    if beats_path is None:
        return None
    raw = json.loads(beats_path.read_text(encoding="utf-8"))
    items = raw.get("beats", []) if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        raise ValueError("--beats JSON must be a list of timestamps or an object containing a 'beats' list")
    out: List[float] = []
    for item in items:
        if isinstance(item, dict):
            val = item.get("time", item.get("t", item.get("sec")))
            if val is not None:
                out.append(float(val))
        else:
            out.append(float(item))
    return out


def _parse_scenes_arg(raw: Optional[str]) -> List[Dict[str, Any]]:
    if not raw or not raw.strip():
        return []
    text = raw.strip()
    try:
        candidate = Path(text)
        if candidate.is_file():
            text = candidate.read_text(encoding="utf-8")
    except OSError:
        pass
    parsed = json.loads(text)
    if not isinstance(parsed, list) or not all(isinstance(item, dict) for item in parsed):
        raise ValueError("--scenes must be a JSON array of scene objects")
    return parsed


def _emit(payload: Dict[str, Any], as_json: bool = True) -> None:
    """Emit structured JSON output (all subcommands return machine-readable JSON)."""
    _ = as_json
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
    p_snd = sub.add_parser("sound", help="Synthesize $0 procedural BGM moods, airy cut whoosh, or material Foley SFX WAV")
    p_snd.add_argument("kind", choices=("bed", "whoosh", "sfx"))
    p_snd.add_argument("-o", "--output", type=Path, required=True)
    p_snd.add_argument("--dur", type=float, default=None, help="Duration in seconds (default 4.0 for bed, recipe default for sfx)")
    p_snd.add_argument("--mood", choices=BGM_MOODS, default="documentary", help="BGM mood for `bed`")
    p_snd.add_argument("--sfx-type", choices=SFX_KINDS, default="click", help="Event-driven Foley/UI SFX type for `sfx`")
    p_snd.add_argument("--bpm", type=float, default=None)
    p_snd.add_argument("--seed", type=int, default=3)
    _add_common_flags(p_snd)

    # audit-geo
    p_geo = sub.add_parser("audit-geo", help="Audit screen-space viewport bounds and subtitle overlap from geometry JSON")
    p_geo.add_argument("geometry_json", type=Path)
    p_geo.add_argument("--require-complete", action="store_true", help="Fail when any required object ID is missing")
    _add_common_flags(p_geo)

    # audit-seams
    p_seams = sub.add_parser(
        "audit-seams",
        help="Audit kinetic seam vector ledger for axis mismatches, Z-scale mirrors, ping-pong current, and off-grid cuts",
    )
    p_seams.add_argument("ledger_json", type=Path)
    p_seams.add_argument("--strict-grid", action="store_true", help="Promote OFF_FRAME_GRID warnings to FAIL violations")
    p_seams.add_argument(
        "--mode",
        choices=("product-explainer", "editorial-story", "music-amv", "clipper-captions"),
        default=None,
        help="Optional creative mode override (music-amv relaxes PING_PONG_CURRENT)",
    )
    _add_common_flags(p_seams)

    # eval-video
    p_ev = sub.add_parser("eval-video", help="Inspect video metadata via ffprobe, optional SSIM/PSNR, finish fingerprint & compare pairs")
    p_ev.add_argument("video", type=Path)
    p_ev.add_argument("--reference", type=Path, default=None, help="Optional reference MP4 for aligned SSIM/PSNR, finish compare & pairs sheet")
    p_ev.add_argument("--min-ssim", type=float, default=0.80)
    p_ev.add_argument("--min-psnr", type=float, default=22.0)
    p_ev.add_argument("--finish", action="store_true", help="Compute picture texture/colourfulness & 5-band audio finish fingerprint")
    p_ev.add_argument("--pairs-out", type=Path, default=None, help="Write labeled side-by-side REF|MADE compare-pairs JPEG (requires --reference)")
    _add_common_flags(p_ev)

    # window
    p_win = sub.add_parser("window", help="Inspect a <=3.0s native-rate micro-window (diff_prev, motion_at_beats, contact sheet & JSON)")
    p_win.add_argument("video", type=Path, help="Input MP4 video path")
    p_win.add_argument("start", type=float, help="Window start time in seconds")
    p_win.add_argument("end", type=float, help="Window end time in seconds (end - start <= 3.0)")
    p_win.add_argument("-o", "--out-dir", type=Path, required=True, help="Output directory for window_sheet.jpg and window.json")
    p_win.add_argument("--beats", type=Path, default=None, help="Optional JSON file with beat timestamps in seconds")
    _add_common_flags(p_win)

    # slowmo-sheet
    p_sm = sub.add_parser(
        "slowmo-sheet",
        help="Deep 0.5x slow-mo dense contact sheets + automatic 15fps micro-spike detector (never miss fast flashes/cuts)",
    )
    p_sm.add_argument("video", type=Path, help="Input reference MP4 video path")
    p_sm.add_argument("-o", "--out-dir", type=Path, required=True, help="Output directory for paginated sheets, spikes_sheet.jpg & JSON")
    p_sm.add_argument("--speed", type=float, default=0.5, help="Slow-motion speed factor (default 0.5)")
    p_sm.add_argument("--sample-fps", type=float, default=4.0, dest="sample_fps", help="Real-time sampling FPS (default 4.0 = every 0.25s)")
    p_sm.add_argument("--per-page", type=int, default=20, dest="per_page", help="Frames per contact-sheet page (default 20)")
    p_sm.add_argument("--spike-threshold", type=float, default=12.0, dest="spike_threshold", help="15fps diff_prev spike threshold (default 12.0)")
    p_sm.add_argument("--max-spikes", type=int, default=24, dest="max_spikes", help="Max deduplicated spike peaks returned in stdout JSON (default 24)")
    p_sm.add_argument("--keep-slowmo", action="store_true", dest="keep_slowmo", help="Also write playable slowmo_0.5x.mp4 alongside contact sheets")
    _add_common_flags(p_sm)

    # animatic
    p_ani = sub.add_parser("animatic", help="Render fast flat-color timing MP4 + EDL CSV from a shot recipe JSON")
    p_ani.add_argument("recipe_json", type=Path, help="Shot recipe JSON file")
    p_ani.add_argument("-o", "--output", type=Path, required=True, help="Output MP4 path (EDL CSV written beside it)")
    _add_common_flags(p_ani)

    # render3d
    p_r3d = sub.add_parser("render3d", help="Render frames from a story.json via offline assets/studio3d")
    p_r3d.add_argument("story_json", type=Path)
    p_r3d.add_argument("-o", "--out-dir", type=Path, required=True)
    p_r3d.add_argument("--times", type=str, default="0.0,1.5,3.0")
    p_r3d.add_argument("--width", type=int, default=720)
    p_r3d.add_argument("--height", type=int, default=1280)
    _add_common_flags(p_r3d)

    # preview
    p_prev = sub.add_parser("preview", help="Build self-contained Dark Studio Glass HTML preview shell from an MP4")
    p_prev.add_argument("video", type=Path, help="Input MP4 video path")
    p_prev.add_argument("-o", "--output", type=Path, default=None, help="Output HTML path (default: <video>.preview.html)")
    p_prev.add_argument("--title", type=str, default="Motion Studio Preview")
    p_prev.add_argument("--subtitle", type=str, default="Motion Studio Web Preview")
    p_prev.add_argument("--scenes", type=str, default=None, help="Optional scenes JSON file path or inline JSON array")
    p_prev.add_argument("--max-h", type=int, default=720, dest="max_h", help="Maximum encoded preview height (default 720)")
    p_prev.add_argument("--crf", type=int, default=27, help="H.264 CRF quality for embedded preview MP4 (default 27)")
    _add_common_flags(p_prev)

    # studio
    p_studio = sub.add_parser("studio", help="Launch live localhost Motion Studio Workbench (replaceable slots & local MP4 export)")
    p_studio.add_argument("project_dir", type=Path, nargs="?", default=Path("."))
    p_studio.add_argument("--port", type=int, default=4310)
    p_studio.add_argument("--init", action="store_true", help="Scaffold project.json, assets/, audio/, out/, and starter preview.html")
    p_studio.add_argument("--aspect", choices=("9:16", "3:4", "16:9", "1:1"), default="9:16")
    p_studio.add_argument(
        "--mode",
        choices=("product-explainer", "editorial-story", "music-amv", "clipper-captions"),
        default="editorial-story",
    )
    _add_common_flags(p_studio)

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
        dur = args.dur if args.dur is not None else (4.0 if args.kind == "bed" else (0.32 if args.kind == "whoosh" else None))
        if args.dry_run:
            _emit(
                {
                    "dry_run": True,
                    "kind": args.kind,
                    "mood": args.mood if args.kind == "bed" else None,
                    "sfx_type": args.sfx_type if args.kind == "sfx" else None,
                    "output": str(args.output),
                    "dur": dur,
                },
                args.as_json,
            )
            return 0
        if args.kind == "bed":
            sig = synth_bgm(dur or 4.0, mood=args.mood, bpm=args.bpm, seed=args.seed)
        elif args.kind == "whoosh":
            sig = synth_sfx("whoosh", seed=args.seed, duration_sec=dur)
        else:
            sig = synth_sfx(args.sfx_type, seed=args.seed, duration_sec=dur)
        out = write_wav_mono(args.output, sig)
        _emit(
            {
                "dry_run": False,
                "kind": args.kind,
                "mood": args.mood if args.kind == "bed" else None,
                "sfx_type": args.sfx_type if args.kind == "sfx" else None,
                "output": str(out),
                "samples": int(len(sig)),
            },
            args.as_json,
        )
        return 0

    if args.cmd == "audit-geo":
        if args.dry_run:
            _emit({"dry_run": True, "geometry_json": str(args.geometry_json), "require_complete": args.require_complete}, args.as_json)
            return 0
        payload = json.loads(args.geometry_json.read_text(encoding="utf-8"))
        rep = inspect_geometry(payload, require_complete=args.require_complete)
        rep["dry_run"] = False
        _emit(rep, args.as_json)
        return int(rep["exit_code"])

    if args.cmd == "audit-seams":
        if args.dry_run:
            _emit(
                {
                    "dry_run": True,
                    "ledger_json": str(args.ledger_json),
                    "strict_grid": bool(args.strict_grid),
                    "creative_mode": args.mode,
                },
                args.as_json,
            )
            return 0
        payload = json.loads(args.ledger_json.read_text(encoding="utf-8"))
        rep = validate_seam_ledger(payload, strict_grid=bool(args.strict_grid), creative_mode=args.mode)
        rep["dry_run"] = False
        _emit(rep, args.as_json)
        return int(rep["exit_code"])

    if args.cmd == "eval-video":
        if args.dry_run:
            _emit(
                {
                    "dry_run": True,
                    "video": str(args.video),
                    "reference": str(args.reference) if args.reference else None,
                    "min_ssim": args.min_ssim,
                    "min_psnr": args.min_psnr,
                    "include_finish": bool(args.finish),
                    "pairs_out": str(args.pairs_out) if args.pairs_out else None,
                },
                args.as_json,
            )
            return 0
        rep = evaluate_video(
            args.video,
            reference_path=args.reference,
            min_ssim=args.min_ssim,
            min_psnr=args.min_psnr,
            include_finish=bool(args.finish),
            pairs_out=args.pairs_out,
        )
        rep["dry_run"] = False
        _emit(rep, args.as_json)
        return 0 if rep.get("status") == "PASS" else 1

    if args.cmd == "window":
        dur = float(args.end) - float(args.start)
        if args.start < 0.0 or dur <= 0.0 or dur > MAX_WINDOW_SEC + 1e-9:
            _emit(
                {
                    "status": "FAIL",
                    "dry_run": bool(args.dry_run),
                    "error": f"Window duration must be in (0, {MAX_WINDOW_SEC:.1f}] seconds with start >= 0 (got {args.start}..{args.end}).",
                },
                args.as_json,
            )
            return 1
        beats = _load_beats_json(args.beats)
        if args.dry_run:
            _emit(
                {
                    "dry_run": True,
                    "video": str(args.video),
                    "start_sec": round(float(args.start), 4),
                    "end_sec": round(float(args.end), 4),
                    "duration_sec": round(dur, 4),
                    "out_dir": str(args.out_dir),
                    "beats_count": len(beats) if beats is not None else 0,
                },
                args.as_json,
            )
            return 0
        rep = inspect_window(args.video, args.start, args.end, args.out_dir, beats=beats)
        rep["dry_run"] = False
        _emit(rep, args.as_json)
        return 0

    if args.cmd == "slowmo-sheet":
        if args.dry_run:
            _emit(
                {
                    "dry_run": True,
                    "video": str(args.video),
                    "out_dir": str(args.out_dir),
                    "speed": args.speed,
                    "sample_fps": args.sample_fps,
                    "per_page": args.per_page,
                    "spike_threshold": args.spike_threshold,
                    "max_spikes": args.max_spikes,
                    "keep_slowmo": bool(args.keep_slowmo),
                },
                args.as_json,
            )
            return 0
        rep = build_slowmo_contact_sheets(
            args.video,
            args.out_dir,
            speed=args.speed,
            sample_fps=args.sample_fps,
            per_page=args.per_page,
            spike_threshold=args.spike_threshold,
            keep_slowmo=bool(args.keep_slowmo),
            max_spikes=args.max_spikes,
        )
        rep["dry_run"] = False
        _emit(rep, args.as_json)
        return 0

    if args.cmd == "animatic":
        recipe = json.loads(args.recipe_json.read_text(encoding="utf-8"))
        if args.dry_run:
            preview = analyze_animatic_recipe(recipe)
            edl_path = args.output.with_name(f"{args.output.stem}.edl.csv")
            _emit(
                {
                    "dry_run": True,
                    "recipe_json": str(args.recipe_json),
                    "output": str(args.output),
                    "edl_csv": str(edl_path),
                    "duration_sec": preview["duration_sec"],
                    "fps": preview["fps"],
                    "width": preview["width"],
                    "height": preview["height"],
                    "shot_count": preview["shot_count"],
                    "reading_pace_warnings": preview["reading_pace_warnings"],
                    "contrast_warnings": preview["contrast_warnings"],
                },
                args.as_json,
            )
            return 0
        res = build_animatic(recipe, args.output)
        res["dry_run"] = False
        _emit(res, args.as_json)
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

    if args.cmd == "preview":
        out_html = args.output or args.video.with_suffix(".preview.html")
        scenes = _parse_scenes_arg(args.scenes)
        if args.dry_run:
            _emit(
                {
                    "dry_run": True,
                    "video": str(args.video),
                    "output": str(out_html),
                    "title": args.title,
                    "subtitle": args.subtitle,
                    "scenes": scenes,
                    "max_h": args.max_h,
                    "crf": args.crf,
                },
                args.as_json,
            )
            return 0
        written = build_mobile_preview_html(
            args.video,
            out_html,
            title=args.title,
            subtitle=args.subtitle,
            scenes=scenes,
            max_h=args.max_h,
            crf=args.crf,
        )
        _emit(
            {
                "dry_run": False,
                "video": str(args.video),
                "output": str(written),
                "bytes": int(written.stat().st_size),
                "title": args.title,
                "subtitle": args.subtitle,
                "scenes_count": len(scenes),
                "max_h": args.max_h,
                "crf": args.crf,
            },
            args.as_json,
        )
        return 0

    if args.cmd == "studio":
        node_bin = shutil.which("node")
        cli_mjs = root / "bin" / "motion-studio.mjs"
        sub_action = "init" if args.init else "studio"
        cmd = [node_bin or "node", str(cli_mjs), sub_action, str(args.project_dir.resolve())]
        if sub_action == "studio":
            cmd.extend(["--port", str(args.port)])
        cmd.extend(["--aspect", args.aspect, "--mode", args.mode])
        if args.as_json:
            cmd.append("--json")
        if args.dry_run:
            _emit(
                {
                    "dry_run": True,
                    "action": sub_action,
                    "project_dir": str(args.project_dir.resolve()),
                    "port": args.port,
                    "url": f"http://127.0.0.1:{args.port}",
                    "command": cmd,
                },
                args.as_json,
            )
            return 0
        if not node_bin or not cli_mjs.is_file():
            _emit({"status": "FAIL", "error": "Node.js or bin/motion-studio.mjs not found"}, args.as_json)
            return 1
        proc = subprocess.run(cmd, check=False)
        return int(proc.returncode)

    if args.cmd == "export":
        res = export_gemini_web(repo_root=root, dry_run=args.dry_run)
        _emit(res, args.as_json)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
