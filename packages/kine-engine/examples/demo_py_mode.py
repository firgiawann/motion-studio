"""
KINE Engine v10.2.0 — Native Python Mode (-python) Showcase
Demonstrates zero-overhead native Python scene construction with
Multi-Null Overlapping Camera, Horizon Lock, Modular Expanding Pill UI,
Triad 3D, Master-Slave Trail Coupling, and 5-Layer Optical Stack.
"""

from kine.py_sdk import (
    KineScene,
    apply_triad_3d,
    couple_trail_to_camera,
    create_expanding_pill,
    curves,
    fx,
)

scene = KineScene(size=(640, 360), fps=30, dur="3.0s", bg="#0b1120")

s = scene.scene("py_block_01", dur="3.0s", at="0.0s")

cam = s.use_camera_3d(pos=(0, 0, 1100), fov=45)
(
    cam.add_pan((0.0, 1.4), dx=115, dy=-18, curve=curves.am_main)
    .add_zoom((0.6, 2.0), 1.18, curve=curves.am_main)
    .add_rot((0.6, 1.4), -3.0, curve=curves.am_main)
    .add_rot((1.4, 2.2), 3.0, curve=curves.am_main)  # Horizon Lock = 0.0 deg
    .add_pan((1.3, 2.8), dx=-115, dy=18, curve=curves.am_main)
)

audit = cam.audit(0.65)
assert audit.passed, f"Python camera audit failed: {audit}"

# Layer 1 — Atmosphere & Depth
s.add_fx("bg_grad", fx.fourcolor(c1="#0f172a", c2="#064e3b", c3="#0c4a6e", c4="#090d16", opacity=0.9))
s.add_fx("bg_dots", fx.dots2(spacing=36, radius=1.5, opacity=0.07))

# Master-Slave Trail Coupling
trail = s.path(
    "py_trail",
    d="M -240,60 Q 0,-80 240,40",
    stroke="#34d399",
    stroke_w=6,
    fill="none",
    trim_end=0.0,
)
couple_trail_to_camera(trail, (0.0, 1.4), lead_fraction=0.15, curve=curves.am_ui)

# Hero 3D Badge + Triad 3D
badge = s.node(
    "py_badge",
    "multifoil",
    pos=(-160, -10),
    box=(110, 110),
    lobes=6,
    fill="#34d399",
    stroke="#d1fae5",
    stroke_w=3,
)
badge.anim("scale", (0.1, 0.9), (0.4, 1.0), curve=curves.am_ui)
apply_triad_3d(s, "py_3d", rx=14, ry=-16, depth=8, shadow_len=20)

# Modular Expanding Pill UI
create_expanding_pill(
    s,
    "py_pill",
    pos=(70, 0),
    collapsed_w=72,
    expanded_w=270,
    height=64,
    fill="#f8fafc",
    label="KINE Python",
    label_color="#0f172a",
    font_size=22,
    t_start=0.7,
    t_expand_dur=0.75,
)

# 3D CPU-SIMD Accent + Layer 2/3/5 Optics
s.add_fx("accent_torus", fx.torus3d(rx=24, ry=32, depth=0.45))
s.add_fx("opt_glow", fx.softglow(radius=16, intensity=0.22))
s.add_fx("opt_mb", fx.motionblur(shutter=0.35))
s.add_fx("opt_vignette", fx.vignette(strength=0.08))
s.add_fx("opt_grain", fx.filmgrain(amount=0.015))
