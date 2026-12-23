"""Unit tests for KINE-SSA v4.0 I/O Pipeline, Preview Server, and Formal GBNF Grammar."""

from __future__ import annotations

import io
import json
import re
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image

from kine.dag import compile_graph
from kine.dsl import parse_kine
from kine.io_pipeline import (
    SegmentPlan,
    build_contact_sheet,
    plan_gop_segments,
    render_contact_sheet,
    render_video_cas,
    scene_content_hash,
    segment_content_hash,
)
from kine.preview_server import start_preview_server


THREE_SCENE_SCRIPT = """\
!canvas 640x360@24 dur=3.0s bg=#0B1120 profile=kinetic
@t0 0.0s
@s2 1.0s
@s3 2.0s
~snap_k bezier(0.10,0.96,0.16,1.0)

!scene s01 dur=1.0s at=0.0s
#bg1 rect z=-1 pos=(0,0) box=(600,320) r=16 fill=#111827
#t1  text z=2  pos=(0,0) box=(500,80) size=48 font="sans-bold" txt="SCENE ONE" fill=#F8FAFC
> #t1 pos.y [0.0s..0.4s] -40 -> 0 ~snap_k role=kinetic

!scene s02 dur=1.0s at=1.0s
#bg2 rect z=-1 pos=(0,0) box=(600,320) r=16 fill=#1E293B
#t2  text z=2  pos=(0,0) box=(500,80) size=48 font="sans-bold" txt="SCENE TWO" fill=#38BDF8
> #t2 pos.y [1.0s..1.4s] -40 -> 0 ~snap_k role=kinetic

!scene s03 dur=1.0s at=2.0s
#bg3 rect z=-1 pos=(0,0) box=(600,320) r=16 fill=#0F172A
#t3  text z=2  pos=(0,0) box=(500,80) size=48 font="sans-bold" txt="SCENE THREE" fill=#A855F7
> #t3 pos.y [2.0s..2.4s] -40 -> 0 ~snap_k role=kinetic

> #s01->#s02 trans.whip [0.875s..1.125s] dir=L flow=carry_vel
> #s02->#s03 trans.dissolve [1.875s..2.125s]
"""


class TestTransitionSpanClosedGopCAS(unittest.TestCase):
    def test_plan_gop_segments_splits_transitions_cleanly(self):
        prog = parse_kine(THREE_SCENE_SCRIPT)
        segs = plan_gop_segments(prog)

        self.assertEqual(len(segs), 5)
        self.assertTrue(all(isinstance(s, SegmentPlan) for s in segs))
        self.assertEqual(
            [(s.kind, s.scene_ids) for s in segs],
            [
                ("scene", ("s01",)),
                ("transition_span", ("s01", "s02")),
                ("scene", ("s02",)),
                ("transition_span", ("s02", "s03")),
                ("scene", ("s03",)),
            ],
        )

        # Verify contiguous timeline coverage [0.0, 3.0]
        self.assertAlmostEqual(segs[0].t_start, 0.0, places=6)
        self.assertAlmostEqual(segs[-1].t_end, 3.0, places=6)
        for prev, nxt in zip(segs, segs[1:]):
            self.assertAlmostEqual(prev.t_end, nxt.t_start, places=6)
            self.assertGreater(prev.duration, 0.0)
        self.assertTrue(all(len(s.content_hash) >= 16 for s in segs))

    def test_selective_hash_invalidation_on_scene1_edit(self):
        prog_v1 = parse_kine(THREE_SCENE_SCRIPT)
        segs_v1 = {s.segment_id: s for s in plan_gop_segments(prog_v1)}

        edited_src = THREE_SCENE_SCRIPT.replace('txt="SCENE ONE"', 'txt="SCENE ONE EDITED"')
        prog_v2 = parse_kine(edited_src)
        segs_v2 = {s.segment_id: s for s in plan_gop_segments(prog_v2)}

        # Scene 1 and Transition(s01->s02) MUST change hash
        self.assertNotEqual(segs_v1["scene:s01"].content_hash, segs_v2["scene:s01"].content_hash)
        self.assertNotEqual(
            segs_v1["transition:s01->s02"].content_hash,
            segs_v2["transition:s01->s02"].content_hash,
        )

        # Scene 2, Transition(s02->s03), and Scene 3 MUST keep identical hashes!
        self.assertEqual(segs_v1["scene:s02"].content_hash, segs_v2["scene:s02"].content_hash)
        self.assertEqual(
            segs_v1["transition:s02->s03"].content_hash,
            segs_v2["transition:s02->s03"].content_hash,
        )
        self.assertEqual(segs_v1["scene:s03"].content_hash, segs_v2["scene:s03"].content_hash)

        # Standalone scene_content_hash & segment_content_hash check
        self.assertNotEqual(scene_content_hash(prog_v1, "s01"), scene_content_hash(prog_v2, "s01"))
        self.assertEqual(scene_content_hash(prog_v1, "s02"), scene_content_hash(prog_v2, "s02"))
        self.assertEqual(scene_content_hash(prog_v1, "s03"), scene_content_hash(prog_v2, "s03"))
        self.assertEqual(
            segment_content_hash(prog_v1, segs_v1["scene:s03"]),
            segs_v1["scene:s03"].content_hash,
        )

    def test_zero_duration_hard_cut_creates_no_transition_span(self):
        src = """\
!canvas 320x180@24 dur=2.0s bg=#000000
!scene s01 dur=1.0s at=0.0s
#r1 rect pos=(0,0) box=(100,100) fill=#FFFFFF
!scene s02 dur=1.0s at=1.0s
#r2 rect pos=(0,0) box=(100,100) fill=#38BDF8
> #s01->#s02 trans.hard_cut [1.0s..1.0s]
"""
        segs = plan_gop_segments(parse_kine(src))
        self.assertEqual(len(segs), 2)
        self.assertTrue(all(s.kind == "scene" for s in segs))

    def test_render_video_cas_selective_invalidation_and_contact_sheet(self):
        prog_v1 = parse_kine(THREE_SCENE_SCRIPT)
        graph_v1 = compile_graph(prog_v1)

        edited_src = THREE_SCENE_SCRIPT.replace('txt="SCENE ONE"', 'txt="SCENE ONE PATCHED"')
        prog_v2 = parse_kine(edited_src)
        graph_v2 = compile_graph(prog_v2)

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            cas_dir = td_p / "cas"

            # Run 1: cold cache -> 0 hits, 5 misses
            mp4_1 = td_p / "out_v1.mp4"
            stats1 = render_video_cas(graph_v1, mp4_1, cache_dir=cas_dir, scale=0.5)
            self.assertEqual(stats1["segment_count"], 5)
            self.assertEqual(stats1["l3_cas_hits"], 0)
            self.assertEqual(stats1["l3_cas_misses"], 5)
            self.assertTrue(mp4_1.exists() and mp4_1.stat().st_size > 2000)

            # Run 2: Scene 1 edited -> 3 hits (s02, trans 2->3, s03), 2 misses (s01, trans 1->2)
            mp4_2 = td_p / "out_v2.mp4"
            stats2 = render_video_cas(graph_v2, mp4_2, cache_dir=cas_dir, scale=0.5)
            self.assertEqual(stats2["segment_count"], 5)
            self.assertEqual(stats2["l3_cas_hits"], 3)
            self.assertEqual(stats2["l3_cas_misses"], 2)
            self.assertTrue(mp4_2.exists() and mp4_2.stat().st_size > 2000)

            per_seg = {s["segment_id"]: s["cache"] for s in stats2["segments"]}  # type: ignore[index]
            self.assertEqual(per_seg["scene:s01"], "miss")
            self.assertEqual(per_seg["transition:s01->s02"], "miss")
            self.assertEqual(per_seg["scene:s02"], "hit")
            self.assertEqual(per_seg["transition:s02->s03"], "hit")
            self.assertEqual(per_seg["scene:s03"], "hit")

            # Run 3: identical v2 -> 5 hits, 0 misses
            mp4_3 = td_p / "out_v3.mp4"
            stats3 = render_video_cas(graph_v2, mp4_3, cache_dir=cas_dir, scale=0.5)
            self.assertEqual(stats3["l3_cas_hits"], 5)
            self.assertEqual(stats3["l3_cas_misses"], 0)

            # Public contact sheet symbols preserved
            self.assertIs(build_contact_sheet, render_contact_sheet)
            sheet_p = td_p / "sheet.png"
            build_contact_sheet(graph_v2, sheet_p, n_frames=4, cols=2, thumb_w=160)
            self.assertTrue(sheet_p.exists() and sheet_p.stat().st_size > 1000)


class TestPreviewServer(unittest.TestCase):
    def test_preview_server_endpoints_jpeg_validity_and_cache_latency(self):
        srv = start_preview_server(THREE_SCENE_SCRIPT, host="127.0.0.1", port=0)
        try:
            self.assertGreater(srv.port, 0)
            base = srv.url

            # 1. GET /health
            with urllib.request.urlopen(f"{base}/health", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                health = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(health["status"], "ok")
            self.assertEqual(health["fps"], 24)
            self.assertAlmostEqual(health["duration"], 3.0, places=3)

            # 2. GET /manifest
            with urllib.request.urlopen(f"{base}/manifest", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                manifest = json.loads(resp.read().decode("utf-8"))
            self.assertIn("verify", manifest)
            self.assertIn("status", manifest["verify"])

            # 3. GET /frame (cache MISS -> valid JPEG)
            frame_url = f"{base}/frame?t=1.5&scale=0.333&quality=80"
            with urllib.request.urlopen(frame_url, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(resp.headers.get("Content-Type"), "image/jpeg")
                self.assertEqual(resp.headers.get("X-Cache"), "MISS")
                jpeg_1 = resp.read()
            self.assertTrue(jpeg_1.startswith(b"\xff\xd8"))
            self.assertTrue(jpeg_1.endswith(b"\xff\xd9"))
            with Image.open(io.BytesIO(jpeg_1)) as im:
                self.assertEqual(im.format, "JPEG")
                self.assertGreater(im.width, 50)
                self.assertGreater(im.height, 50)

            # 4. GET /frame repeat (cache HIT -> identical bytes & < 25 ms latency)
            t0 = time.perf_counter()
            with urllib.request.urlopen(frame_url, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(resp.headers.get("X-Cache"), "HIT")
                jpeg_2 = resp.read()
            hit_ms = (time.perf_counter() - t0) * 1000.0
            self.assertEqual(jpeg_1, jpeg_2)
            self.assertLess(hit_ms, 25.0, f"Cache hit latency {hit_ms:.2f}ms exceeded 25ms budget")

            # 5. Invalid parameter -> HTTP 400
            with self.assertRaises(urllib.error.HTTPError) as ctx_400:
                urllib.request.urlopen(f"{base}/frame?t=not_a_float", timeout=5)
            self.assertEqual(ctx_400.exception.code, 400)
            ctx_400.exception.close()

            # 6. Unknown route -> HTTP 404
            with self.assertRaises(urllib.error.HTTPError) as ctx_404:
                urllib.request.urlopen(f"{base}/does_not_exist", timeout=5)
            self.assertEqual(ctx_404.exception.code, 404)
            ctx_404.exception.close()
        finally:
            srv.shutdown()


def _parse_gbnf_rules(text: str) -> dict[str, str]:
    """Minimal strict llama.cpp GBNF rule parser for static grammar validation."""
    rules: dict[str, str] = {}
    current_lhs: str | None = None
    buf: list[str] = []

    for raw_line in text.splitlines():
        # Strip # comments outside of double-quoted literals and [...] char classes
        cleaned_chars: list[str] = []
        in_str = False
        in_cls = False
        i = 0
        while i < len(raw_line):
            ch = raw_line[i]
            if ch == "\\" and (in_str or in_cls) and i + 1 < len(raw_line):
                cleaned_chars.append(raw_line[i : i + 2])
                i += 2
                continue
            if ch == '"' and not in_cls:
                in_str = not in_str
            elif ch == "[" and not in_str:
                in_cls = True
            elif ch == "]" and not in_str:
                in_cls = False
            elif ch == "#" and not in_str and not in_cls:
                break
            cleaned_chars.append(ch)
            i += 1
        line = "".join(cleaned_chars).strip()
        if not line:
            continue

        m = re.match(r"^([a-z][a-z0-9-]*)\s*::=\s*(.*)$", line)
        if m:
            if current_lhs is not None:
                rules[current_lhs] = " ".join(buf).strip()
            current_lhs = m.group(1)
            buf = [m.group(2)]
        else:
            if current_lhs is None:
                raise AssertionError(f"Orphan GBNF continuation line: {line!r}")
            buf.append(line)

    if current_lhs is not None:
        rules[current_lhs] = " ".join(buf).strip()
    return rules


def _extract_gbnf_refs(rhs: str) -> set[str]:
    """Extract all non-terminal identifiers referenced outside quoted strings and char classes."""
    stripped: list[str] = []
    in_str = False
    in_cls = False
    i = 0
    while i < len(rhs):
        ch = rhs[i]
        if ch == "\\" and (in_str or in_cls) and i + 1 < len(rhs):
            i += 2
            continue
        if ch == '"' and not in_cls:
            in_str = not in_str
            stripped.append(" ")
        elif ch == "[" and not in_str:
            in_cls = True
            stripped.append(" ")
        elif ch == "]" and not in_str:
            in_cls = False
            stripped.append(" ")
        elif not in_str and not in_cls:
            stripped.append(ch)
        i += 1
    if in_str or in_cls:
        raise AssertionError(f"Unclosed string or character class in GBNF RHS: {rhs!r}")
    return set(re.findall(r"\b[a-z][a-z0-9-]*\b", "".join(stripped)))


class TestFormalGbnfGrammar(unittest.TestCase):
    def setUp(self):
        self.gbnf_path = Path(__file__).resolve().parent.parent / "grammar" / "kine_ssa_v4.gbnf"

    def test_gbnf_syntax_completeness_and_reachability(self):
        self.assertTrue(self.gbnf_path.exists(), f"Missing GBNF file: {self.gbnf_path}")
        text = self.gbnf_path.read_text(encoding="utf-8")
        rules = _parse_gbnf_rules(text)

        self.assertIn("root", rules)
        self.assertGreaterEqual(len(rules), 25)

        # Every referenced non-terminal must be defined, and parentheses must balance
        adj: dict[str, set[str]] = {}
        for lhs, rhs in rules.items():
            self.assertTrue(len(rhs) > 0, f"Empty GBNF rule: {lhs}")
            refs = _extract_gbnf_refs(rhs)
            undefined = refs - set(rules.keys())
            self.assertEqual(undefined, set(), f"Undefined GBNF non-terminals in '{lhs}': {undefined}")
            adj[lhs] = refs

            # Check balanced parentheses outside strings/char classes
            depth = 0
            in_str = False
            in_cls = False
            i = 0
            while i < len(rhs):
                ch = rhs[i]
                if ch == "\\" and (in_str or in_cls) and i + 1 < len(rhs):
                    i += 2
                    continue
                if ch == '"' and not in_cls:
                    in_str = not in_str
                elif ch == "[" and not in_str:
                    in_cls = True
                elif ch == "]" and not in_str:
                    in_cls = False
                elif not in_str and not in_cls:
                    if ch == "(":
                        depth += 1
                    elif ch == ")":
                        depth -= 1
                        self.assertGreaterEqual(depth, 0, f"Unbalanced ')' in rule '{lhs}'")
                i += 1
            self.assertEqual(depth, 0, f"Unbalanced '(' in rule '{lhs}'")

        # Reachability from root (zero dead rules)
        visited: set[str] = set()
        stack = ["root"]
        while stack:
            node = stack.pop()
            if node in visited:
                continue
            visited.add(node)
            stack.extend(adj.get(node, set()) - visited)
        unreachable = set(rules.keys()) - visited
        self.assertEqual(unreachable, set(), f"Unreachable GBNF rules: {unreachable}")

    def test_gbnf_covers_all_v4_sigils_entities_curves_and_features(self):
        text = self.gbnf_path.read_text(encoding="utf-8")
        rules = _parse_gbnf_rules(text)

        # All 6 sigils
        for sigil_token in ('"!canvas"', '"!scene"', '"@"', '"~"', '"#"', '">"', '"?"'):
            self.assertIn(sigil_token, text)

        # All 17 required entity types
        entity_rhs = rules["entity-kind"]
        for kind in (
            "rect",
            "circle",
            "text",
            "path",
            "morph",
            "rig.ik2",
            "sim.particle",
            "chart.bar",
            "chart.line",
            "chart.pie",
            "chart.race",
            "counter",
            "grid",
            "group",
            "inst",
            "cam3d",
            "traj",
        ):
            self.assertIn(f'"{kind}"', entity_rhs, f"Missing entity kind '{kind}'")

        # Guardrail: sim.rigid must NOT be allowed in entity-kind
        self.assertNotIn('"sim.rigid"', entity_rhs)

        # Curves
        curve_rhs = rules["curve-spec"]
        for curve in ('"bezier("', '"spring("', '"exp_zoom("', '"linear"', '"ease"', '"catmull("'):
            self.assertIn(curve, curve_rhs, f"Missing curve '{curve}'")

        # Additive tracks, stagger, pivot, gradients, witness predicates
        self.assertIn('"+"?', rules["track-interval"])
        self.assertIn('"stag="', rules["stagger-prop"])
        self.assertIn('"piv="', rules["pivot-prop"])
        self.assertIn('"lgrad("', rules["linear-grad"])
        self.assertIn('"rgrad("', rules["radial-grad"])
        self.assertIn('"@"' , rules["witness-time"])


if __name__ == "__main__":
    unittest.main()
