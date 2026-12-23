"""Tests for KINE v8.0 User-Authorized Feature Deactivation (`-deactive` / `!deactive`)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from kine.dag import compile_graph
from kine.deactive import (
    CANONICAL_DEACTIVE_MODULES,
    format_deactive_directive,
    is_module_deactivated,
    normalize_deactive_targets,
    parse_deactive_prompt_flag,
)
from kine.dsl import KineSyntaxError, parse_kine
from kine.qa_engine import verify_program
from kine.scene_inspector import inspect_time_range
from kine.visual_hunter import run_ref_radar, run_visual_hunt


BUGGY_SCRIPT_BASE = """!canvas 1920x1080 @30 bg=#0B0F19 dur=3.0s edge=mirror
!scene main dur=3.0s
#bg rect box=(1920,1080) pos=(0,0) fill=#0B0F19 role=bg z=0
#plate img src="wide_art.png" box=(600,400) pos=(0,0) z=5
#cover rect box=(700,500) pos=(0,0) fill=#1E293B z=20
#cam cam2d pos=(0,0) zoom=1.0 rot=0
> #cam pos.x [0.0s..1.0s] -200 -> 200 ~elastic
"""


def test_parse_prompt_flag_variants():
    r1 = parse_deactive_prompt_flag("Buat video promo produk -deactive verify, hunter")
    assert r1 is not None
    assert r1["modules"] == ["verify", "hunter"]
    assert r1["directive"].startswith("!deactive verify, hunter ")

    r2 = parse_deactive_prompt_flag("Render cepat --deactive all sekarang")
    assert r2 is not None
    assert set(r2["modules"]) == set(CANONICAL_DEACTIVE_MODULES)

    r3 = parse_deactive_prompt_flag("Tolong buat animasi normal tanpa flag")
    assert r3 is None


def test_normalize_aliases_and_errors():
    assert normalize_deactive_targets("qa, visual-hunter, peringatan") == ["verify", "hunter"]
    assert normalize_deactive_targets("all") == list(CANONICAL_DEACTIVE_MODULES)
    with pytest.raises(ValueError):
        normalize_deactive_targets("unknown_module_xyz")


def test_dsl_parses_deactive_directive_and_rejects_invalid():
    src = (
        '!canvas 1920x1080 @30 bg=#0B0F19 dur=2.0s\n'
        '!deactive verify, hunter reason="User prompt: -deactive verify, hunter"\n'
        '!scene s1 dur=2.0s\n'
        '#bg rect box=(1920,1080) pos=(0,0) fill=#000000 role=bg z=0\n'
    )
    prog = parse_kine(src)
    assert prog.deactivated_modules == ["verify", "hunter"]
    assert len(prog.deactivations) == 1
    assert prog.deactivations[0]["authorized_by"] == "user"
    assert "User prompt" in prog.deactivations[0]["reason"]

    bad_src = '!canvas 1920x1080 @30 dur=2.0s\n!deactive bogus_mod\n!scene s1 dur=2.0s\n'
    with pytest.raises(KineSyntaxError):
        parse_kine(bad_src)


def test_api_real_deactivation_verify_hunter_inspect(tmp_path: Path):
    directive = format_deactive_directive(
        ["verify", "hunter", "inspect"],
        reason="User prompt: -deactive verify, hunter, inspect",
    )
    src = BUGGY_SCRIPT_BASE.replace(
        "!scene main dur=3.0s",
        f"{directive}\n!scene main dur=3.0s",
    )
    script_file = tmp_path / "deact_test.kine"
    script_file.write_text(src, encoding="utf-8")

    prog = parse_kine(src)
    graph = compile_graph(prog, base_dir=tmp_path)

    # 1. verify_program short-circuits immediately
    vrep = verify_program(graph)
    assert vrep["verify"]["status"] == "DEACTIVATED"
    assert vrep["verify"]["errors"] == 0
    assert vrep["verify"]["warnings"] == 0
    assert vrep["verify"]["elapsed_ms"] == 0.0
    assert vrep["top_violations"] == []

    # 2. run_visual_hunt short-circuits with 0 PNGs generated
    out_dir = tmp_path / "hunt_out"
    hrep = run_visual_hunt(script_path=str(script_file), out_dir=str(out_dir), micro_render=True)
    assert hrep["status"] == "DEACTIVATED"
    assert hrep["deactivated"] is True
    assert hrep["tier0_count"] == 0
    assert hrep["tier1_open_count"] == 0
    assert not (out_dir / "tickets").exists()

    # 3. run_ref_radar short-circuits without decoding video
    rrep = run_ref_radar(ref_path="nonexistent_ref.mp4", out_dir=str(tmp_path / "radar"), script_path=str(script_file))
    assert rrep["status"] == "DEACTIVATED"
    assert rrep["frames_scanned"] == 0

    # 4. inspect_time_range short-circuits immediately
    irep = inspect_time_range(graph)
    assert irep["status"] == "DEACTIVATED"
    assert irep["issues"] == []
    assert irep["summary"]["errors"] == 0


def test_cli_real_deactivation_via_script_and_single_dash_flag(tmp_path: Path):
    # Script WITH !deactive verify, hunter
    script_with = tmp_path / "with_deactive.kine"
    script_with.write_text(
        BUGGY_SCRIPT_BASE.replace(
            "!scene main dur=3.0s",
            '!deactive verify, hunter reason="User prompt: -deactive verify, hunter"\n!scene main dur=3.0s',
        ),
        encoding="utf-8",
    )

    # CLI verify -> exit 0, DEACTIVATED
    p_ver = subprocess.run(
        [sys.executable, "-m", "kine", "verify", str(script_with)],
        capture_output=True,
        text=True,
    )
    assert p_ver.returncode == 0
    d_ver = json.loads(p_ver.stdout)
    assert d_ver["verify"]["status"] == "DEACTIVATED"

    # CLI hunt --strict --micro-render -> exit 0, DEACTIVATED, 0 PNGs
    hunt_dir = tmp_path / "cli_hunt"
    p_hunt = subprocess.run(
        [
            sys.executable, "-m", "kine", "hunt",
            "--script", str(script_with),
            "--micro-render", "--strict",
            "--out-dir", str(hunt_dir),
        ],
        capture_output=True,
        text=True,
    )
    assert p_hunt.returncode == 0
    d_hunt = json.loads(p_hunt.stdout)
    assert d_hunt["status"] == "DEACTIVATED"
    assert not hunt_dir.exists()

    # CLI single-dash `-deactive all` on a script WITHOUT !deactive directive
    script_plain = tmp_path / "plain.kine"
    script_plain.write_text(BUGGY_SCRIPT_BASE, encoding="utf-8")

    p_flag = subprocess.run(
        [sys.executable, "-m", "kine", "verify", str(script_plain), "-deactive", "verify,hunter"],
        capture_output=True,
        text=True,
    )
    assert p_flag.returncode == 0
    assert json.loads(p_flag.stdout)["verify"]["status"] == "DEACTIVATED"

    # CLI gate & track-kinematics with -deactive all short-circuit BEFORE decoding nonexistent mp4
    p_gate = subprocess.run(
        [sys.executable, "-m", "kine", "gate", "no_cand.mp4", "--ref", "no_ref.mp4", "-deactive", "all"],
        capture_output=True,
        text=True,
    )
    assert p_gate.returncode == 0
    assert json.loads(p_gate.stdout)["status"] == "DEACTIVATED"

    p_tk = subprocess.run(
        [sys.executable, "-m", "kine", "track-kinematics", "no_vid.mp4", "-deactive", "kinematics"],
        capture_output=True,
        text=True,
    )
    assert p_tk.returncode == 0
    assert json.loads(p_tk.stdout)["status"] == "DEACTIVATED"


def test_active_by_default_when_not_deactivated():
    assert is_module_deactivated("verify", script_text=BUGGY_SCRIPT_BASE) is None
    assert is_module_deactivated("hunter", script_text=BUGGY_SCRIPT_BASE) is None
