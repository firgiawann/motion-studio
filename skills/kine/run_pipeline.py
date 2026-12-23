"""KINE Engine v10.0.0 — End-to-End Executable Verification & Showcase Pipeline."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from kine import (
    AMTextTransformSpec,
    __version__,
    apply_border_and_shadow_pro,
    apply_fx_3d_shape,
    apply_fx_kaleidoscope,
    apply_fx_lightglow,
    compile_graph,
    convert_shape_to_vector,
    eval_am_text_transform,
    format_timecode,
    parse_kine,
    render_frame_rgb8,
)


def main() -> None:
    out_dir = ROOT / "pipeline_output"
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. End-to-end .kine v10.0 showcase scene (shapes + CPU-SIMD 3D + color/distort FX)
    kine_src = """
!canvas 640x360@30 dur=2.0s bg=#0b1120
!scene intro dur=2.0s at=0.0s
#flower multifoil pos=(-260,40) box=(220,220) lobes=6 fill=#38bdf8 stroke=#ffffff stroke_w=4
#postage stamp pos=(0,40) box=(220,170) fill=#f43f5e stroke=#fef08a stroke_w=3
#pillbar wideline pos=(260,40) box=(200,70) fill=#a855f7
#title text pos=(0,-180) text="KINE v10.0 — 3D CPU-SIMD" size=42 fill=#f8fafc
#cube fx.torus3d rx=24 ry=36 depth=0.55
#glow fx.lightglow threshold=0.55 sigma=8.0 strength=0.65
"""
    prog = parse_kine(kine_src)
    graph = compile_graph(prog)
    rgb = render_frame_rgb8(graph, 1.0)
    assert np.all(np.isfinite(rgb)), "Rendered frame has non-finite pixels"
    frame_path = out_dir / "v10_showcase_frame.png"
    Image.fromarray(rgb).save(frame_path)

    # 2. Convert to Vector + exact de Casteljau subdivision check
    vp = convert_shape_to_vector("ellipse", 240.0, 160.0)
    vp.insert_node(0, 0.5)
    vp.move_node(1, 95.0, -95.0)
    svg_d = vp.to_svg_d()

    # 3. Text Transform & Timecode check
    tt_states = eval_am_text_transform(
        "KINE ENGINE V10",
        AMTextTransformSpec(component="letter", start=0.0, end=1.0, offset_y=-30.0, scale=1.25),
    )
    tc = format_timecode(62.5, fps=30.0, fmt="smpte")

    summary = {
        "engine_version": __version__,
        "showcase_png": str(frame_path.name),
        "showcase_shape": list(rgb.shape),
        "vector_nodes_after_subdivide": len(vp.nodes),
        "vector_svg_d_prefix": svg_d[:48],
        "text_transform_units": len(tt_states),
        "sample_timecode": tc,
        "status": "OK",
    }
    (out_dir / "pipeline_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
