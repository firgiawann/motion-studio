"""Full KINE-SSA v4.0 CPU Linear-Light RGBA32F Tiled Rasterizer & Compositor.

Implements every core KINE-SSA v4.0 rendering subsystem backed by deterministic C99/OpenMP (`libkine_simd.so`):
- True 2-Level Hierarchical Tiled Rasterizer: 64x64 Macro-Tiles -> 16x16 RGBA32F SoA Micro-Tiles,
  Morton Z-order, OpenMP work-stealing, front-to-back opaque culling, analytical SDF, and
  Sheared-Space O(1) Analytical Motion Blur.
- Analytical Trapezoidal Polygon Coverage for closed paths, morphs, pie wedges, and line chart areas.
- Full #cam cam3d 2.5D/3D pipeline: 4D Sutherland-Hodgman frustum clipping, 3x3 planar card homography,
  and Hybrid Painter's + Local BSP depth sorting.
- Velocity-driven directional motion blur on moving layers (text, counters, groups, paths).
- 4-Tier Blur (FIR / Young-van Vliet IIR) + Dual Kawase Bloom + AgX Filmic Tone-Mapping.
- 2-Pass 8-bit LSD Radix Sort + 64x64 Tile-Binned Particle Splatter + 1/4-Res Overdraw Guard.
- Full v4 entity suite: rect (lgrad/rgrad/piv), circle, grid, text (Knuth-Plass + glyph/word stagger),
  true vertical scrolling odometer counter, path, morph, rig.ik2 + RubberHose, sim.particle,
  traj (.kbin), group + inst, chart.bar, chart.line, chart.pie, chart.race, fx.*, and transitions.
"""

from __future__ import annotations

import ctypes
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw

from .audio import AudioFeatureTrack
from .charts import (
    compute_bar_race_frame,
    compute_line_chart_layout,
    compute_pie_chart_layout,
    layout_bar_chart,
)
from .color import generate_blue_noise_lut64, lerp_oklab, parse_color, retire_linear_rgba_to_srgb8
from .coords import (
    Camera3D,
    CanvasSpec,
    Card3DSortItem,
    compute_card_homography,
    so3_exp,
    sort_cards_bsp,
)
from .curves import CURVE_PRESETS, eval_curve, eval_momentum_whip_half
from .dag import (
    CompiledGraph,
    EvaluatedEntity,
    MAX_PARTICLES_CAP,
    evaluate_cam2d_at,
    evaluate_camera_at,
    evaluate_scene_frame,
)
from .fx_vm import (
    analyze_fx_roi,
    apply_fx_blur,
    apply_fx_chroma_aberration,
    apply_fx_glow,
    apply_fx_grade_oklch,
    apply_fx_vignette,
    apply_fx_exposure_flash,
    apply_fx_softglow,
    apply_fx_directional_motion_blur,
    apply_fx_flip3_perspective,
    apply_fx_skew,
    render_procedural_dots_field,
    render_procedural_grid_field,
    apply_blend_mask,
    compile_fx_expr,
    energy_aware_blur_radius,
    run_fx_program,
)
from .geometry import (
    eval_cubic,
    eval_morph,
    flatten_subpath,
    parse_svg_path,
    rubberhose_cubic,
    solve_ik2_soft,
    trim_subpath,
)
from .particles import ParticleEmitterSpec, apply_analytical_bokeh, eval_stateless_particles
from .typography import (
    TextRangeSelector,
    compute_text_animator_units,
    extract_glyph_outlines,
    format_anchored_counter,
    layout_text_on_path,
    layout_text_units,
    load_font,
    measure_text,
    render_odometer_drum,
    render_text_mask,
    slice_graphemes_typewriter,
    snap_baseline_px,
    wrap_text_knuth_plass,
)
from .vector_engine import (
    apply_repeater,
    boolean_op,
    build_stroke_polygons, polygon_signed_area,
    make_arc_poly,
    make_capsule_poly,
    make_circle_poly,
    make_ellipse_poly,
    make_line_poly,
    make_poly_regular,
    make_rect_poly,
    make_star_poly,
    offset_path,
    round_corners,
    wiggle_path,
    band_tapered_stroke_poly,
    make_tapered_stroke,
    make_callout_poly,
    make_arrow_poly,
    make_pie_poly,
    make_plus_poly,
    make_moon_poly,
    make_teardrop_poly,
    make_multifoil_poly,
    make_stamp_poly,
    make_wideline_poly,
    offset_polygon_align,
    eval_keyed_points,
)
from .am_fx import (
    apply_fx_tiles,
    apply_fx_tileshift,
    apply_fx_lightsweep,
    apply_fx_rastertransform,
    apply_fx_stretchaxis,
    apply_fx_offset,
    apply_fx_radialblur,
    apply_fx_chromaticzoomblur,
    apply_fx_spinblur,
    apply_fx_zoomstreaks,
    apply_fx_wavewarp,
    apply_fx_bulge,
    apply_fx_wipe,
    apply_fx_radialwipe,
    apply_fx_fourcolor,
    apply_fx_filmgrain,
    apply_fx_halftone,
    apply_fx_rgbsplit,
    apply_fx_deepglow,
    apply_fx_turbulentdisplace,
    apply_fx_liquidglass,
    apply_fx_displacementmap,
    apply_fx_smoothbevel,
    apply_fx_longshadow,
    apply_fx_edgeglow,
    apply_fx_beat_reactive,
)
from .am_3d_warp import (
    PuppetPin,
    apply_fx_puppet_warp,
    apply_fx_rasterextrude,
    apply_fx_pagecurl,
)
from .am_3d_full import (
    apply_fx_3d_shape,
    apply_fx_fracture3d,
    apply_fx_scatter3d,
)
from .am_masking import (
    apply_clipping_mask,
    apply_fx_chromakey,
    apply_fx_crop,
    apply_fx_differencematte,
    apply_fx_lumakey,
    apply_fx_mattechoker,
    apply_fx_mattefringe,
    apply_fx_solidmatte,
    apply_group_mask,
)
from .am_color_fx import (
    apply_fx_brightnesscontrast,
    apply_fx_bumpmap,
    apply_fx_channelmixer,
    apply_fx_channelremap,
    apply_fx_colorbalance,
    apply_fx_colorize,
    apply_fx_colortemp,
    apply_fx_darkglow,
    apply_fx_duotone,
    apply_fx_gradientmap,
    apply_fx_gradientoverlay,
    apply_fx_highlightsshadows,
    apply_fx_hotcolor,
    apply_fx_hsl,
    apply_fx_invert,
    apply_fx_levels,
    apply_fx_lightglow,
    apply_fx_posterize,
    apply_fx_solarize,
    apply_fx_threshold,
)
from .am_distort_fx import (
    apply_fx_bend,
    apply_fx_brokenglass,
    apply_fx_circularripple,
    apply_fx_curl,
    apply_fx_fractalwarp,
    apply_fx_glitch,
    apply_fx_hextile,
    apply_fx_innerpinch,
    apply_fx_kaleidoscope,
    apply_fx_mirror,
    apply_fx_pixelate,
    apply_fx_pixelsort,
    apply_fx_polarcoords,
    apply_fx_polardisplace,
    apply_fx_ripple,
    apply_fx_swirl,
    apply_fx_viewer360,
)
from .am_extra_fx import (
    apply_fx_ascii,
    apply_fx_blockdissolve,
    apply_fx_boxblur,
    apply_fx_cartoon,
    apply_fx_checker,
    apply_fx_clouds,
    apply_fx_contourlines,
    apply_fx_directionalblur,
    apply_fx_dissolve,
    apply_fx_electricedges,
    apply_fx_emboss,
    apply_fx_fadeinout,
    apply_fx_feather,
    apply_fx_findedges,
    apply_fx_flicker,
    apply_fx_innerglow,
    apply_fx_innershadow,
    apply_fx_iridescence,
    apply_fx_lensblur,
    apply_fx_lensflare,
    apply_fx_lightning,
    apply_fx_linearstreaks,
    apply_fx_mosaic,
    apply_fx_outline,
    apply_fx_pulseopacity,
    apply_fx_radialrays,
    apply_fx_roughenedges,
    apply_fx_scanlines,
    apply_fx_sharpen,
    apply_fx_starfield,
    apply_fx_stripes,
    apply_fx_unsharpmask,
    apply_fx_videofeedback,
    apply_fx_voronoi,
    apply_fx_vortexblur,
)


class KineTilePrim(ctypes.Structure):
    """Exact C99 ABI mirror of KineTilePrim in kine_simd.c (112 bytes)."""

    _fields_ = [
        ("type", ctypes.c_int32),
        ("opaque_full", ctypes.c_int32),
        ("additive", ctypes.c_int32),
        ("_pad", ctypes.c_int32),
        ("x0", ctypes.c_float),
        ("y0", ctypes.c_float),
        ("x1", ctypes.c_float),
        ("y1", ctypes.c_float),
        ("cx", ctypes.c_float),
        ("cy", ctypes.c_float),
        ("hw", ctypes.c_float),
        ("hh", ctypes.c_float),
        ("radius", ctypes.c_float),
        ("stroke_w", ctypes.c_float),
        ("rot_cos", ctypes.c_float),
        ("rot_sin", ctypes.c_float),
        ("r", ctypes.c_float),
        ("g", ctypes.c_float),
        ("b", ctypes.c_float),
        ("a", ctypes.c_float),
        ("r2", ctypes.c_float),
        ("g2", ctypes.c_float),
        ("b2", ctypes.c_float),
        ("a2", ctypes.c_float),
        ("vx", ctypes.c_float),
        ("vy", ctypes.c_float),
        ("grad_dx", ctypes.c_float),
        ("grad_dy", ctypes.c_float),
    ]


def _load_c_accel() -> Optional[ctypes.CDLL]:
    so_path = Path(__file__).parent / "c_accel" / "libkine_simd.so"
    if not so_path.exists():
        return None
    try:
        lib = ctypes.CDLL(str(so_path))
        lib.kine_blend_src_over_f32.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
        lib.kine_splat_particles_f32.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
            ctypes.c_int, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_int,
        ]
        lib.kine_retire_srgb8_dither.argtypes = [
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ]
        lib.kine_tiled_render_primitives_f32.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
            ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(ctypes.c_int),
        ]
        lib.kine_tiled_render_primitives_f32.restype = ctypes.c_int
        lib.kine_rasterize_polygon_analytic_f32.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int,
            ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float,
        ]
        lib.kine_warp_homography_card_f32.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
            ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
            ctypes.c_void_p,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            ctypes.c_float,
        ]
        lib.kine_motion_blur_directional_f32.argtypes = [
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
            ctypes.c_float, ctypes.c_float, ctypes.c_int,
        ]
        lib.kine_blur_4tier_f32.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_float,
        ]
        lib.kine_dual_kawase_bloom_agx_f32.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
            ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_int,
        ]
        lib.kine_particles_radix_tiled_splat_f32.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
            ctypes.c_void_p, ctypes.c_int,
            ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_int,
        ]
        lib.kine_particles_radix_tiled_splat_f32.restype = ctypes.c_int
        if hasattr(lib, "kine_set_blue_noise_lut64"):
            lib.kine_set_blue_noise_lut64.argtypes = [ctypes.c_void_p]
            bn_lut = generate_blue_noise_lut64()
            lib.kine_set_blue_noise_lut64(bn_lut.ctypes.data)
        if hasattr(lib, "kine_blit_sprite_affine_f32"):
            lib.kine_blit_sprite_affine_f32.argtypes = [
                ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float,
                ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float,
                ctypes.c_float, ctypes.c_float,
            ]
        if hasattr(lib, "kine_fx_grade_vignette_f32"):
            lib.kine_fx_grade_vignette_f32.argtypes = [
                ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                ctypes.c_float, ctypes.c_float, ctypes.c_float,
                ctypes.c_float, ctypes.c_float, ctypes.c_float,
            ]
        if hasattr(lib, "kine_fx_grade_oklch_f32"):
            lib.kine_fx_grade_oklch_f32.argtypes = [
                ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float,
            ]
        return lib
    except (OSError, AttributeError):
        return None


_C_LIB = _load_c_accel()


def _apply_pivot(
    pos_x: float,
    pos_y: float,
    piv_x: float,
    piv_y: float,
    scale_x: float,
    scale_y: float,
    rot_deg: float,
) -> Tuple[float, float]:
    """Compute effective entity center in ANC-1000 when rotating/scaling around pivot (piv_x, piv_y)."""
    if abs(piv_x) < 1e-6 and abs(piv_y) < 1e-6:
        return (pos_x, pos_y)
    # Vector from pivot to center is (-piv_x, -piv_y); scale then rotate, then add back pivot
    dx = -piv_x * scale_x
    dy = -piv_y * scale_y
    rad = math.radians(rot_deg)
    c, s = math.cos(rad), math.sin(rad)
    rx = dx * c - dy * s
    ry = dx * s + dy * c
    return (pos_x + piv_x + rx, pos_y + piv_y + ry)


def _blend_rgba_linear(fb: np.ndarray, layer: np.ndarray, x0: int, y0: int, opacity: float = 1.0) -> None:
    """Premultiplied linear-light Porter-Duff SrcOver blend of a sub-RGBA32F buffer onto fb."""
    fh, fw, _ = fb.shape
    lh, lw, _ = layer.shape
    sx0 = max(0, -x0)
    sy0 = max(0, -y0)
    dx0 = max(0, x0)
    dy0 = max(0, y0)
    w = min(lw - sx0, fw - dx0)
    h = min(lh - sy0, fh - dy0)
    if w <= 0 or h <= 0 or opacity <= 1e-5:
        return
    src = layer[sy0 : sy0 + h, sx0 : sx0 + w] * float(opacity)
    sa = src[..., 3:4]
    inv_sa = 1.0 - sa
    dst = fb[dy0 : dy0 + h, dx0 : dx0 + w]
    dst[...] = src + dst * inv_sa


def _w3c_lum(c: np.ndarray) -> np.ndarray:
    return 0.30 * c[..., 0:1] + 0.59 * c[..., 1:2] + 0.11 * c[..., 2:3]


def _w3c_clip_color(c: np.ndarray) -> np.ndarray:
    l = _w3c_lum(c)
    n = np.min(c, axis=-1, keepdims=True)
    x = np.max(c, axis=-1, keepdims=True)
    out = c.copy()
    mask_n = n < 0.0
    if np.any(mask_n):
        denom_n = np.maximum(1e-6, l - n)
        out = np.where(mask_n, l + ((out - l) * l) / denom_n, out)
    mask_x = x > 1.0
    if np.any(mask_x):
        denom_x = np.maximum(1e-6, x - l)
        out = np.where(mask_x, l + ((out - l) * (1.0 - l)) / denom_x, out)
    return np.clip(out, 0.0, 1.0)


def _w3c_set_lum(c: np.ndarray, l: np.ndarray) -> np.ndarray:
    d = l - _w3c_lum(c)
    return _w3c_clip_color(c + d)


def _w3c_sat(c: np.ndarray) -> np.ndarray:
    return np.max(c, axis=-1, keepdims=True) - np.min(c, axis=-1, keepdims=True)


def _w3c_set_sat(c: np.ndarray, s: np.ndarray) -> np.ndarray:
    """Exact W3C Compositing & Blending Level 1 SetSat(C, s) vectorized in NumPy."""
    c_min = np.min(c, axis=-1, keepdims=True)
    c_max = np.max(c, axis=-1, keepdims=True)
    span = c_max - c_min
    return np.where(span > 1e-6, ((c - c_min) * s) / np.maximum(1e-6, span), 0.0)


def _blend_rgba_mode(
    fb: np.ndarray,
    layer: np.ndarray,
    mode: str = "normal",
    opacity: float = 1.0,
) -> None:
    """Composite premultiplied linear-light RGBA32F `layer` onto `fb` using all 29 AbsentMotion blend modes."""
    m = str(mode or "normal").strip().lower().replace("-", "_").replace(" ", "_")
    if m == "normal":
        _blend_rgba_linear(fb, layer, 0, 0, opacity=opacity)
        return
    if opacity <= 1e-5:
        return
    src = layer * float(opacity)
    sa = np.clip(src[..., 3:4], 0.0, 1.0)
    da = np.clip(fb[..., 3:4], 0.0, 1.0)
    if m == "add":
        fb[..., :3] = fb[..., :3] + src[..., :3]
        fb[..., 3:4] = np.clip(da + sa, 0.0, 1.0)
        return
    if m in ("mask", "mask_inv"):
        fb[...] = apply_blend_mask(fb, src, invert=(m == "mask_inv"))
        return
    if m in ("clipping_mask", "src_atop", "clip"):
        fb[...] = apply_clipping_mask(fb, src)
        return
    if m in ("luma_mask", "luma"):
        fb[...] = apply_group_mask(fb, src, mode="luma")
        return
    if m in ("luma_mask_inv", "luma_inv"):
        fb[...] = apply_group_mask(fb, src, mode="luma_inv")
        return
    if m == "exclude_mask":
        fb[...] = apply_group_mask(fb, src, mode="exclude")
        return

    # Unpremultiply safely for W3C blend equation B(Cb, Cs)
    cs = np.where(sa > 1e-6, src[..., :3] / np.maximum(sa, 1e-6), 0.0)
    cb = np.where(da > 1e-6, fb[..., :3] / np.maximum(da, 1e-6), 0.0)
    cb_c = np.clip(cb, 0.0, 1.0)
    cs_c = np.clip(cs, 0.0, 1.0)

    if m == "multiply":
        b = cb * cs
    elif m == "screen":
        b = cb_c + cs_c - cb_c * cs_c
    elif m == "overlay":
        b = np.where(cb_c <= 0.5, 2.0 * cb_c * cs_c, 1.0 - 2.0 * (1.0 - cb_c) * (1.0 - cs_c))
    elif m == "darken":
        b = np.minimum(cb, cs)
    elif m == "darker_color":
        b = np.where(_w3c_lum(cs_c) < _w3c_lum(cb_c), cs_c, cb_c)
    elif m == "linear_burn":
        b = np.clip(cb_c + cs_c - 1.0, 0.0, 1.0)
    elif m == "lighten":
        b = np.maximum(cb, cs)
    elif m == "lighter_color":
        b = np.where(_w3c_lum(cs_c) > _w3c_lum(cb_c), cs_c, cb_c)
    elif m == "linear_dodge":
        b = np.clip(cb_c + cs_c, 0.0, 1.0)
    elif m in ("color_dodge", "dodge"):
        b = np.where(cb_c <= 0.0, 0.0, np.where(cs_c >= 1.0, 1.0, np.minimum(1.0, cb_c / np.maximum(1e-6, 1.0 - cs_c))))
    elif m in ("color_burn", "burn"):
        b = np.where(cb_c >= 1.0, 1.0, np.where(cs_c <= 0.0, 0.0, 1.0 - np.minimum(1.0, (1.0 - cb_c) / np.maximum(1e-6, cs_c))))
    elif m == "hard_light":
        b = np.where(cs_c <= 0.5, 2.0 * cb_c * cs_c, 1.0 - 2.0 * (1.0 - cb_c) * (1.0 - cs_c))
    elif m == "soft_light":
        d_cb = np.where(cb_c <= 0.25, ((16.0 * cb_c - 12.0) * cb_c + 4.0) * cb_c, np.sqrt(np.maximum(0.0, cb_c)))
        b = np.where(
            cs_c <= 0.5,
            cb_c - (1.0 - 2.0 * cs_c) * cb_c * (1.0 - cb_c),
            cb_c + (2.0 * cs_c - 1.0) * (d_cb - cb_c),
        )
    elif m == "soft_overlay":
        ov = np.where(cb_c <= 0.5, 2.0 * cb_c * cs_c, 1.0 - 2.0 * (1.0 - cb_c) * (1.0 - cs_c))
        d_cb = np.where(cb_c <= 0.25, ((16.0 * cb_c - 12.0) * cb_c + 4.0) * cb_c, np.sqrt(np.maximum(0.0, cb_c)))
        sl = np.where(cs_c <= 0.5, cb_c - (1.0 - 2.0 * cs_c) * cb_c * (1.0 - cb_c), cb_c + (2.0 * cs_c - 1.0) * (d_cb - cb_c))
        b = 0.5 * (ov + sl)
    elif m == "vivid_light":
        c_burn = np.where(cs_c <= 0.0, 0.0, 1.0 - np.minimum(1.0, (1.0 - cb_c) / np.maximum(1e-6, 2.0 * cs_c)))
        c_dodge = np.where(cs_c >= 1.0, 1.0, np.minimum(1.0, cb_c / np.maximum(1e-6, 2.0 * (1.0 - cs_c))))
        b = np.where(cs_c <= 0.5, c_burn, c_dodge)
    elif m == "linear_light":
        b = np.clip(cb_c + 2.0 * cs_c - 1.0, 0.0, 1.0)
    elif m == "pin_light":
        b = np.where(cs_c <= 0.5, np.minimum(cb_c, 2.0 * cs_c), np.maximum(cb_c, 2.0 * cs_c - 1.0))
    elif m == "difference":
        b = np.abs(cb - cs)
    elif m in ("exclusion", "exclude"):
        b = cb_c + cs_c - 2.0 * cb_c * cs_c
    elif m == "subtract":
        b = np.clip(cb_c - cs_c, 0.0, 1.0)
    elif m == "divide":
        b = np.where(cs_c <= 1e-6, np.where(cb_c <= 1e-6, 0.0, 1.0), np.clip(cb_c / np.maximum(1e-6, cs_c), 0.0, 1.0))
    elif m == "hue":
        b = _w3c_set_lum(_w3c_set_sat(cs_c, _w3c_sat(cb_c)), _w3c_lum(cb_c))
    elif m == "saturation":
        b = _w3c_set_lum(_w3c_set_sat(cb_c, _w3c_sat(cs_c)), _w3c_lum(cb_c))
    elif m == "color":
        b = _w3c_set_lum(cs_c, _w3c_lum(cb_c))
    elif m == "luminosity":
        b = _w3c_set_lum(cb_c, _w3c_lum(cs_c))
    else:
        _blend_rgba_linear(fb, layer, 0, 0, opacity=opacity)
        return

    out_rgb = src[..., :3] * (1.0 - da) + fb[..., :3] * (1.0 - sa) + (sa * da) * b
    out_a = np.clip(sa + da * (1.0 - sa), 0.0, 1.0)
    fb[..., :3] = np.nan_to_num(out_rgb, nan=0.0, posinf=1.0, neginf=0.0).astype(np.float32)
    fb[..., 3:4] = np.nan_to_num(out_a, nan=0.0, posinf=1.0, neginf=0.0).astype(np.float32)

def _warp_affine_rgba32f(
    src: np.ndarray,
    cx_px: float,
    cy_px: float,
    tx_px: float,
    ty_px: float,
    scale_x: float,
    scale_y: float,
    rot_deg: float,
) -> np.ndarray:
    """Bilinear 2D affine warp of premultiplied RGBA32F framebuffer around pivot (cx_px, cy_px)."""
    h, w, _ = src.shape
    rad = math.radians(-rot_deg)  # screen +Y down -> CCW ANC rotation = -rot_deg in screen coords
    c, s = math.cos(rad), math.sin(rad)
    inv_sx = 1.0 / max(1e-4, float(scale_x))
    inv_sy = 1.0 / max(1e-4, float(scale_y))

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dx = xx - (cx_px + tx_px)
    dy = yy - (cy_px + ty_px)
    # Inverse transform: translate to pivot, inverse rotate, inverse scale, translate back
    rx = (dx * c + dy * s) * inv_sx + cx_px
    ry = (-dx * s + dy * c) * inv_sy + cy_px

    valid = (rx >= 0.0) & (rx <= (w - 1.0)) & (ry >= 0.0) & (ry <= (h - 1.0))
    x0 = np.clip(np.floor(rx).astype(np.int32), 0, w - 1)
    y0 = np.clip(np.floor(ry).astype(np.int32), 0, h - 1)
    x1 = np.minimum(x0 + 1, w - 1)
    y1 = np.minimum(y0 + 1, h - 1)
    fx = (rx - x0)[..., None]
    fy = (ry - y0)[..., None]

    out = (
        src[y0, x0] * ((1.0 - fx) * (1.0 - fy))
        + src[y0, x1] * (fx * (1.0 - fy))
        + src[y1, x0] * ((1.0 - fx) * fy)
        + src[y1, x1] * (fx * fy)
    )
    out = np.where(valid[..., None], out, 0.0).astype(np.float32)
    return out


def _blit_sprite_affine_rgba32f(
    fb: np.ndarray,
    sprite: np.ndarray,
    cx_px: float,
    cy_px: float,
    dst_w_px: float,
    dst_h_px: float,
    rot_deg: float = 0.0,
    opacity: float = 1.0,
    vx_px: float = 0.0,
    vy_px: float = 0.0,
    reveal: float = 1.0,
) -> None:
    """Fast tight-bbox bilinear affine blit of a premultiplied linear RGBA32F sprite onto `fb`."""
    if opacity <= 1e-5 or dst_w_px <= 0.5 or dst_h_px <= 0.5 or reveal <= 1e-4:
        return
    fh, fw, _ = fb.shape
    sh, sw, _ = sprite.shape
    if sh < 1 or sw < 1:
        return

    rad = math.radians(-rot_deg)
    c, s = math.cos(rad), math.sin(rad)
    hw = 0.5 * dst_w_px
    hh = 0.5 * dst_h_px

    # Compute screen-space bounding box of the 4 transformed corners
    ax = abs(hw * c) + abs(hh * s)
    ay = abs(hw * s) + abs(hh * c)
    mb_mag = math.hypot(vx_px, vy_px)
    mb_pad = int(math.ceil(mb_mag * 0.6)) + 2 if (mb_mag >= 1.5 and _C_LIB is not None) else 1

    x0 = max(0, int(math.floor(cx_px - ax)) - mb_pad)
    x1 = min(fw, int(math.ceil(cx_px + ax)) + mb_pad + 1)
    y0 = max(0, int(math.floor(cy_px - ay)) - mb_pad)
    y1 = min(fh, int(math.ceil(cy_px + ay)) + mb_pad + 1)
    if x1 <= x0 or y1 <= y0:
        return

    # v5.3: Automatic 2-tier linear-light mipmap selection for large downscaled sprites
    from .html_elements import select_sprite_mip
    sprite = select_sprite_mip(sprite, dst_w_px, dst_h_px)
    sh, sw, _ = sprite.shape

    # v5.3: Zero-allocation C99/OpenMP fast path (10-20x faster than NumPy mgrid)
    if _C_LIB is not None and hasattr(_C_LIB, "kine_blit_sprite_affine_f32"):
        sp_c = np.ascontiguousarray(sprite, dtype=np.float32)
        max_u_f = float(min(1.0, float(reveal)))
        if mb_mag >= 1.5 and hasattr(_C_LIB, "kine_motion_blur_directional_f32"):
            bw_c = x1 - x0
            bh_c = y1 - y0
            layer_c = np.zeros((bh_c, bw_c, 4), dtype=np.float32)
            _C_LIB.kine_blit_sprite_affine_f32(
                layer_c.ctypes.data, bw_c, bh_c,
                sp_c.ctypes.data, sw, sh,
                0, 0, bw_c, bh_c,
                float(cx_px - x0), float(cy_px - y0),
                float(1.0 / float(dst_w_px)), float(1.0 / float(dst_h_px)),
                float(hw), float(hh), float(c), float(s),
                float(opacity), max_u_f,
            )
            blurred_c = _apply_layer_motion_blur(layer_c, vx_px, vy_px)
            _blend_rgba_linear(fb, blurred_c, x0, y0, 1.0)
        else:
            fb_c = fb if (fb.dtype == np.float32 and fb.flags["C_CONTIGUOUS"]) else np.ascontiguousarray(fb, dtype=np.float32)
            _C_LIB.kine_blit_sprite_affine_f32(
                fb_c.ctypes.data, fw, fh,
                sp_c.ctypes.data, sw, sh,
                x0, y0, x1, y1,
                float(cx_px), float(cy_px),
                float(1.0 / float(dst_w_px)), float(1.0 / float(dst_h_px)),
                float(hw), float(hh), float(c), float(s),
                float(opacity), max_u_f,
            )
            if fb_c is not fb:
                fb[...] = fb_c
        return

    bw = x1 - x0
    bh = y1 - y0
    yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    dx = xx - float(cx_px)
    dy = yy - float(cy_px)

    # Inverse rotate into local sprite pixel space [-hw..hw, -hh..hh]
    lx = dx * c + dy * s
    ly = -dx * s + dy * c

    # Normalized local coords u, v in [0, 1]
    u = (lx + hw) / float(dst_w_px)
    v = (ly + hh) / float(dst_h_px)

    max_u = min(1.0, float(reveal))
    valid = (u >= 0.0) & (u <= max_u) & (v >= 0.0) & (v <= 1.0)
    if not np.any(valid):
        return

    sx_f = u * (sw - 1.0)
    sy_f = v * (sh - 1.0)
    ix0 = np.clip(np.floor(sx_f).astype(np.int32), 0, sw - 1)
    iy0 = np.clip(np.floor(sy_f).astype(np.int32), 0, sh - 1)
    ix1 = np.minimum(ix0 + 1, sw - 1)
    iy1 = np.minimum(iy0 + 1, sh - 1)
    fx = (sx_f - ix0)[..., None]
    fy = (sy_f - iy0)[..., None]

    sampled = (
        sprite[iy0, ix0] * ((1.0 - fx) * (1.0 - fy))
        + sprite[iy0, ix1] * (fx * (1.0 - fy))
        + sprite[iy1, ix0] * ((1.0 - fx) * fy)
        + sprite[iy1, ix1] * (fx * fy)
    )
    sampled = np.where(valid[..., None], sampled, 0.0).astype(np.float32)

    if mb_mag >= 1.5 and _C_LIB is not None and bw >= 4 and bh >= 4:
        sampled = _apply_layer_motion_blur(sampled, vx_px, vy_px)

    src = sampled * float(opacity)
    sa = src[..., 3:4]
    dst = fb[y0:y1, x0:x1]
    dst[...] = src + dst * (1.0 - sa)


def _render_text_u8(text: str, font_name: str, px_size: int, tabular_digits: bool = False) -> np.ndarray:
    img, _ = render_text_mask(text, font_name, px_size, tabular_digits=tabular_digits)
    return np.asarray(img, dtype=np.uint8)


def _blend_mask_linear(
    fb: np.ndarray,
    mask_u8: np.ndarray,
    x0: int,
    y0: int,
    color_lin: Tuple[float, float, float, float],
    opacity: float = 1.0,
) -> None:
    fh, fw, _ = fb.shape
    mh, mw = mask_u8.shape
    sx0 = max(0, -x0)
    sy0 = max(0, -y0)
    dx0 = max(0, x0)
    dy0 = max(0, y0)
    w = min(mw - sx0, fw - dx0)
    h = min(mh - sy0, fh - dy0)
    if w <= 0 or h <= 0:
        return

    a = (mask_u8[sy0 : sy0 + h, sx0 : sx0 + w].astype(np.float32) * (1.0 / 255.0)) * float(
        color_lin[3] * opacity
    )
    inv_a = 1.0 - a
    region = fb[dy0 : dy0 + h, dx0 : dx0 + w]
    region[..., 0] = color_lin[0] * a + region[..., 0] * inv_a
    region[..., 1] = color_lin[1] * a + region[..., 1] * inv_a
    region[..., 2] = color_lin[2] * a + region[..., 2] * inv_a
    region[..., 3] = a + region[..., 3] * inv_a


def _flush_tile_prims(fb: np.ndarray, prims: List[KineTilePrim]) -> int:
    """Flush batched analytical primitives through the C99 64x64 -> 16x16 SoA Tiled Rasterizer."""
    if not prims:
        return 0
    if _C_LIB is not None:
        arr_type = KineTilePrim * len(prims)
        c_arr = arr_type(*prims)
        culled = ctypes.c_int(0)
        h, w, _ = fb.shape
        _C_LIB.kine_tiled_render_primitives_f32(
            fb.ctypes.data,
            int(w),
            int(h),
            ctypes.byref(c_arr),
            len(prims),
            ctypes.byref(culled),
        )
        prims.clear()
        return int(culled.value)
    # Pure Python fallback if libkine_simd.so absent
    h, w, _ = fb.shape
    for p in prims:
        x0 = max(0, int(math.floor(p.x0)))
        y0 = max(0, int(math.floor(p.y0)))
        x1 = min(w, int(math.ceil(p.x1)))
        y1 = min(h, int(math.ceil(p.y1)))
        if x0 >= x1 or y0 >= y1:
            continue
        yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32) + 0.5
        dx = xx - p.cx
        dy = yy - p.cy
        if p.type == 1:
            sd = np.sqrt(dx * dx + dy * dy) - p.radius
        else:
            lx = dx * p.rot_cos + dy * p.rot_sin
            ly = -dx * p.rot_sin + dy * p.rot_cos
            r = min(p.radius, min(p.hw, p.hh))
            qx = np.abs(lx) - (p.hw - r)
            qy = np.abs(ly) - (p.hh - r)
            sd = np.sqrt(np.maximum(qx, 0.0) ** 2 + np.maximum(qy, 0.0) ** 2) + np.minimum(np.maximum(qx, qy), 0.0) - r
        t = np.clip(0.5 - sd, 0.0, 1.0)
        cov = t * t * (3.0 - 2.0 * t)
        sa = cov * p.a
        inv_sa = 1.0 - sa
        reg = fb[y0:y1, x0:x1]
        reg[..., 0] = p.r * sa + reg[..., 0] * inv_sa
        reg[..., 1] = p.g * sa + reg[..., 1] * inv_sa
        reg[..., 2] = p.b * sa + reg[..., 2] * inv_sa
        reg[..., 3] = sa + reg[..., 3] * inv_sa
    prims.clear()
    return 0


def _make_rect_prim(
    canvas: CanvasSpec,
    cx_anc: float,
    cy_anc: float,
    w_anc: float,
    h_anc: float,
    radius_anc: float,
    color_lin: Tuple[float, float, float, float],
    opacity: float,
    rot_deg: float = 0.0,
    vx_px: float = 0.0,
    vy_px: float = 0.0,
    grad_to_lin: Optional[Tuple[float, float, float, float]] = None,
    radial_grad: bool = False,
) -> KineTilePrim:
    hw = max(0.5, canvas.anc_len_to_px(w_anc) * 0.5)
    hh = max(0.5, canvas.anc_len_to_px(h_anc) * 0.5)
    r_px = max(0.0, min(min(hw, hh), canvas.anc_len_to_px(radius_anc)))
    cx, cy = canvas.anc_to_px(cx_anc, cy_anc)
    rad = math.radians(-rot_deg)  # screen +Y is down
    rc, rs = math.cos(rad), math.sin(rad)
    # Tight rotated + motion-blur bounding box
    ext_x = abs(hw * rc) + abs(hh * rs) + abs(vx_px) * 0.35 + 2.0
    ext_y = abs(hw * rs) + abs(hh * rc) + abs(vy_px) * 0.35 + 2.0

    ptype = 0
    r2, g2, b2, a2 = color_lin
    gdx, gdy = 0.0, 1.0
    if grad_to_lin is not None:
        ptype = 5 if radial_grad else 4
        r2, g2, b2, a2 = grad_to_lin
        if radial_grad:
            gdx, gdy = 0.0, 0.0

    eff_a = float(color_lin[3] * opacity)
    eff_a2 = float(a2 * opacity)
    is_opaque_full = (
        1
        if (
            abs(rot_deg) < 1e-3
            and r_px <= 0.5
            and eff_a >= 0.999
            and (grad_to_lin is None or eff_a2 >= 0.999)
            and math.hypot(vx_px, vy_px) < 0.5
        )
        else 0
    )
    return KineTilePrim(
        type=ptype,
        opaque_full=is_opaque_full,
        additive=0,
        _pad=0,
        x0=cx - ext_x,
        y0=cy - ext_y,
        x1=cx + ext_x,
        y1=cy + ext_y,
        cx=cx,
        cy=cy,
        hw=hw,
        hh=hh,
        radius=r_px,
        stroke_w=0.0,
        rot_cos=rc,
        rot_sin=rs,
        r=float(color_lin[0]),
        g=float(color_lin[1]),
        b=float(color_lin[2]),
        a=eff_a,
        r2=float(r2),
        g2=float(g2),
        b2=float(b2),
        a2=eff_a2,
        vx=float(vx_px),
        vy=float(vy_px),
        grad_dx=gdx,
        grad_dy=gdy,
    )


def _make_circle_prim(
    canvas: CanvasSpec,
    cx_anc: float,
    cy_anc: float,
    r_anc: float,
    color_lin: Tuple[float, float, float, float],
    opacity: float,
    vx_px: float = 0.0,
    vy_px: float = 0.0,
) -> KineTilePrim:
    r_px = max(0.5, canvas.anc_len_to_px(r_anc))
    cx, cy = canvas.anc_to_px(cx_anc, cy_anc)
    ext_x = r_px + abs(vx_px) * 0.35 + 2.0
    ext_y = r_px + abs(vy_px) * 0.35 + 2.0
    return KineTilePrim(
        type=1,
        opaque_full=0,
        additive=0,
        _pad=0,
        x0=cx - ext_x,
        y0=cy - ext_y,
        x1=cx + ext_x,
        y1=cy + ext_y,
        cx=cx,
        cy=cy,
        hw=r_px,
        hh=r_px,
        radius=r_px,
        stroke_w=0.0,
        rot_cos=1.0,
        rot_sin=0.0,
        r=float(color_lin[0]),
        g=float(color_lin[1]),
        b=float(color_lin[2]),
        a=float(color_lin[3] * opacity),
        r2=0.0, g2=0.0, b2=0.0, a2=0.0,
        vx=float(vx_px),
        vy=float(vy_px),
        grad_dx=0.0,
        grad_dy=0.0,
    )


def _make_line_prim(
    x0_px: float,
    y0_px: float,
    x1_px: float,
    y1_px: float,
    stroke_w_px: float,
    color_lin: Tuple[float, float, float, float],
    opacity: float,
) -> KineTilePrim:
    pad = stroke_w_px * 0.5 + 2.0
    return KineTilePrim(
        type=3,
        opaque_full=0,
        additive=0,
        _pad=0,
        x0=min(x0_px, x1_px) - pad,
        y0=min(y0_px, y1_px) - pad,
        x1=max(x0_px, x1_px) + pad,
        y1=max(y0_px, y1_px) + pad,
        cx=x0_px,
        cy=y0_px,
        hw=x1_px,
        hh=y1_px,
        radius=0.0,
        stroke_w=max(0.5, stroke_w_px),
        rot_cos=1.0,
        rot_sin=0.0,
        r=float(color_lin[0]),
        g=float(color_lin[1]),
        b=float(color_lin[2]),
        a=float(color_lin[3] * opacity),
        r2=0.0, g2=0.0, b2=0.0, a2=0.0,
        vx=0.0, vy=0.0, grad_dx=0.0, grad_dy=0.0,
    )


def _draw_polygon_analytic(
    fb: np.ndarray,
    pts_px: List[Tuple[float, float]],
    color_lin: Tuple[float, float, float, float],
    opacity: float,
) -> None:
    """Analytical trapezoidal polygon rasterization via C99 (fallback to 2x SS Pillow)."""
    if len(pts_px) < 3 or opacity <= 1e-5:
        return
    h, w, _ = fb.shape
    if _C_LIB is not None:
        vx = np.ascontiguousarray([p[0] for p in pts_px], dtype=np.float32)
        vy = np.ascontiguousarray([p[1] for p in pts_px], dtype=np.float32)
        _C_LIB.kine_rasterize_polygon_analytic_f32(
            fb.ctypes.data,
            int(w),
            int(h),
            vx.ctypes.data,
            vy.ctypes.data,
            len(pts_px),
            float(color_lin[0]),
            float(color_lin[1]),
            float(color_lin[2]),
            float(color_lin[3] * opacity),
        )
        return
    min_x = max(0, int(math.floor(min(p[0] for p in pts_px))) - 2)
    min_y = max(0, int(math.floor(min(p[1] for p in pts_px))) - 2)
    max_x = min(w, int(math.ceil(max(p[0] for p in pts_px))) + 2)
    max_y = min(h, int(math.ceil(max(p[1] for p in pts_px))) + 2)
    rw, rh = max_x - min_x, max_y - min_y
    if rw <= 0 or rh <= 0:
        return
    ss = 2
    img = Image.new("L", (rw * ss, rh * ss), 0)
    draw = ImageDraw.Draw(img)
    draw.polygon([((p[0] - min_x) * ss, (p[1] - min_y) * ss) for p in pts_px], fill=255)
    arr = np.asarray(img.resize((rw, rh), Image.Resampling.BILINEAR), dtype=np.uint8)
    _blend_mask_linear(fb, arr, min_x, min_y, color_lin, opacity)


def _draw_rounded_rect_stroke(
    fb: np.ndarray,
    canvas: CanvasSpec,
    cx_anc: float,
    cy_anc: float,
    w_anc: float,
    h_anc: float,
    radius_anc: float,
    stroke_lin: Tuple[float, float, float, float],
    stroke_w_anc: float,
    opacity: float,
    rot_deg: float = 0.0,
) -> None:
    w_px = max(1, int(round(canvas.anc_len_to_px(w_anc))))
    h_px = max(1, int(round(canvas.anc_len_to_px(h_anc))))
    r_px = max(0, min(min(w_px, h_px) // 2, int(round(canvas.anc_len_to_px(radius_anc)))))
    sw_px = max(1, int(round(canvas.anc_len_to_px(stroke_w_anc))))
    cx_px, cy_px = canvas.anc_to_px(cx_anc, cy_anc)
    ss = 2
    pad = sw_px + 4
    mw, mh = w_px + pad * 2, h_px + pad * 2
    smask_hi = Image.new("L", (mw * ss, mh * ss), 0)
    sdraw = ImageDraw.Draw(smask_hi)
    bbox = (pad * ss, pad * ss, (pad + w_px) * ss - 1, (pad + h_px) * ss - 1)
    if r_px > 0:
        sdraw.rounded_rectangle(bbox, radius=r_px * ss, outline=255, width=sw_px * ss)
    else:
        sdraw.rectangle(bbox, outline=255, width=sw_px * ss)
    smask = smask_hi.resize((mw, mh), Image.Resampling.BILINEAR)
    if abs(rot_deg) > 1e-3:
        smask = smask.rotate(rot_deg, resample=Image.Resampling.BILINEAR, expand=True)
    sarr = np.asarray(smask, dtype=np.uint8)
    _blend_mask_linear(
        fb, sarr, int(round(cx_px - sarr.shape[1] * 0.5)), int(round(cy_px - sarr.shape[0] * 0.5)), stroke_lin, opacity
    )


def _draw_subpaths(
    fb: np.ndarray,
    canvas: CanvasSpec,
    subpaths,
    ox_anc: float,
    oy_anc: float,
    scale_x: float,
    scale_y: float,
    fill_lin: Tuple[float, float, float, float],
    opacity: float,
    stroke_lin: Optional[Tuple[float, float, float, float]] = None,
    stroke_w_anc: float = 0.0,
) -> None:
    if not subpaths:
        return
    polys: List[Tuple[List[Tuple[float, float]], bool]] = []
    for sp in subpaths:
        pts_anc = flatten_subpath(sp, steps_per_seg=12)
        if not pts_anc:
            continue
        pts_px = [canvas.anc_to_px(ox_anc + p[0] * scale_x, oy_anc + p[1] * scale_y) for p in pts_anc]
        polys.append((pts_px, sp.closed))
    if not polys:
        return

    if stroke_w_anc <= 0.0 or fill_lin[3] > 0.0:
        for pts_px, closed in polys:
            if closed and len(pts_px) >= 3:
                _draw_polygon_analytic(fb, pts_px, fill_lin, opacity)

    if stroke_lin is not None and stroke_w_anc > 0.0:
        sw_px = max(1.0, canvas.anc_len_to_px(stroke_w_anc))
        prims: List[KineTilePrim] = []
        for pts_px, closed in polys:
            n = len(pts_px)
            if n < 2:
                continue
            limit = n if closed else n - 1
            for i in range(limit):
                a = pts_px[i]
                b = pts_px[(i + 1) % n]
                prims.append(_make_line_prim(a[0], a[1], b[0], b[1], sw_px, stroke_lin, opacity))
        _flush_tile_prims(fb, prims)


def _splat_particles(
    fb: np.ndarray,
    canvas: CanvasSpec,
    ev_parts,
    cam: Optional[Camera3D] = None,
    additive: bool = True,
) -> None:
    if ev_parts.x.size == 0:
        return
    h, w, _ = fb.shape
    if cam is not None:
        pts3 = np.stack([ev_parts.x, ev_parts.y, ev_parts.z], axis=-1).astype(np.float64)
        sx_anc, sy_anc, depth_d = cam.project_points(pts3)
        valid = depth_d > 10.0
        if not np.any(valid):
            return
        sx_anc = sx_anc[valid]
        sy_anc = sy_anc[valid]
        depth_d = depth_d[valid]
        r_anc = ev_parts.r[valid] * (cam.focal_anc1000 / np.maximum(10.0, depth_d))
        alpha = ev_parts.alpha[valid]
        coc_anc = cam.circle_of_confusion_anc(depth_d)
        r_px = (r_anc * canvas.height / 1000.0).astype(np.float32)
        coc_px = (coc_anc * canvas.height / 1000.0).astype(np.float32)
        r_px, alpha = apply_analytical_bokeh(r_px, alpha, coc_px)
        px = np.ascontiguousarray((sx_anc + 500.0 * canvas.aspect) * canvas.height / 1000.0, dtype=np.float32)
        py = np.ascontiguousarray((500.0 - sy_anc) * canvas.height / 1000.0, dtype=np.float32)
        z_for_sort = -depth_d  # farther depth_d = smaller z_for_sort = drawn first
        z_min, z_max = float(np.min(z_for_sort)), float(np.max(z_for_sort))
        keys = np.rint(np.clip((z_for_sort - z_min) / max(1e-5, z_max - z_min), 0.0, 1.0) * 65535.0).astype(np.uint16)
    else:
        px = np.ascontiguousarray((ev_parts.x + 500.0 * canvas.aspect) * canvas.height / 1000.0, dtype=np.float32)
        py = np.ascontiguousarray((500.0 - ev_parts.y) * canvas.height / 1000.0, dtype=np.float32)
        r_px = np.ascontiguousarray(ev_parts.r * canvas.height / 1000.0, dtype=np.float32)
        alpha = np.ascontiguousarray(ev_parts.alpha, dtype=np.float32)
        keys = np.ascontiguousarray(ev_parts.depth_keys_u16(), dtype=np.uint16)

    cr, cg, cb, _ = ev_parts.color_lin
    if _C_LIB is not None:
        _C_LIB.kine_particles_radix_tiled_splat_f32(
            fb.ctypes.data,
            int(w),
            int(h),
            px.ctypes.data,
            py.ctypes.data,
            r_px.ctypes.data,
            alpha.ctypes.data,
            keys.ctypes.data,
            int(px.size),
            float(cr),
            float(cg),
            float(cb),
            1 if additive else 0,
        )
        return

    order = np.argsort(keys, kind="stable")
    for idx_p in order:
        cx, cy, r, a = float(px[idx_p]), float(py[idx_p]), float(r_px[idx_p]), float(alpha[idx_p])
        if r <= 0.25 or a <= 1e-4:
            continue
        x0, x1 = max(0, int(math.floor(cx - r))), min(w - 1, int(math.ceil(cx + r)))
        y0, y1 = max(0, int(math.floor(cy - r))), min(h - 1, int(math.ceil(cy + r)))
        if x0 > x1 or y0 > y1:
            continue
        yy, xx = np.mgrid[y0 : y1 + 1, x0 : x1 + 1]
        d2 = (xx + 0.5 - cx) ** 2 + (yy + 0.5 - cy) ** 2
        wt = np.maximum(0.0, 1.0 - d2 / (r * r)) ** 2 * a
        reg = fb[y0 : y1 + 1, x0 : x1 + 1]
        if additive:
            reg[..., 0] += cr * wt
            reg[..., 1] += cg * wt
            reg[..., 2] += cb * wt
            reg[..., 3] = np.clip(reg[..., 3] + wt, 0.0, 1.0)
        else:
            inv_w = 1.0 - wt
            reg[..., 0] = cr * wt + reg[..., 0] * inv_w
            reg[..., 1] = cg * wt + reg[..., 1] * inv_w
            reg[..., 2] = cb * wt + reg[..., 2] * inv_w
            reg[..., 3] = wt + reg[..., 3] * inv_w


def _parse_gradient_prop(ent: EvaluatedEntity) -> Tuple[Optional[Tuple[float, float, float, float]], bool]:
    """Parse grad_to=#hex, lgrad=(#a,#b), or rgrad=(#a,#b)."""
    if "rgrad" in ent.props:
        rg = ent.props["rgrad"]
        if isinstance(rg, (tuple, list)) and len(rg) >= 2:
            return (parse_color(str(rg[1])), True)
        return (parse_color(str(rg)), True)
    if "lgrad" in ent.props:
        lg = ent.props["lgrad"]
        if isinstance(lg, (tuple, list)) and len(lg) >= 2:
            return (parse_color(str(lg[1])), False)
        return (parse_color(str(lg)), False)
    if "grad_to" in ent.props:
        return (parse_color(str(ent.props["grad_to"])), False)
    return (None, False)


def _apply_layer_motion_blur(layer: np.ndarray, vx_px: float, vy_px: float) -> np.ndarray:
    """Apply C99 velocity-driven sheared-space directional motion blur to a premultiplied RGBA32F layer."""
    spd = math.hypot(vx_px, vy_px)
    if spd < 1.5 or _C_LIB is None:
        return layer
    h, w, _ = layer.shape
    samples = min(13, max(5, int(round(spd * 0.6)) | 1))
    dst = np.empty_like(layer)
    _C_LIB.kine_motion_blur_directional_f32(
        layer.ctypes.data, dst.ctypes.data, int(w), int(h), float(vx_px), float(vy_px), int(samples)
    )
    return dst



def _parse_dash_prop(val: Any) -> Optional[List[float]]:
    if val is None:
        return None
    if isinstance(val, (tuple, list)):
        out = [float(x) for x in val if float(x) > 0.0]
        return out if out else None
    if isinstance(val, str):
        parts = [p.strip() for p in val.replace(";", ",").split(",") if p.strip()]
        out = []
        for p in parts:
            try:
                v = float(p)
                if v > 0.0:
                    out.append(v)
            except ValueError:
                pass
        return out if out else None
    return None


def _entity_has_vector_mods(ent: EvaluatedEntity) -> bool:
    p = ent.props
    return any(
        k in p and p[k] not in (None, False, 0, 0.0, "")
        for k in ("round_corners", "offset_path", "wiggle_amp", "dash", "taper_start", "taper_end", "cap", "join")
    )


def _entity_local_vector_polys(
    ent: EvaluatedEntity,
    entity_map: Dict[str, EvaluatedEntity],
    depth: int = 0,
) -> Tuple[List[np.ndarray], bool]:
    """Generate local ANC polygons + closed flag for any v5 vector primitive or boolean op."""
    if depth > 6:
        return ([], True)
    p = ent.props
    kind = ent.kind
    polys: List[np.ndarray] = []
    closed = True

    if kind == "rect":
        rr = float(p.get("r", p.get("rad", 0.0)))
        polys = make_rect_poly(ent.box_w, ent.box_h, r=rr)
    elif kind == "circle":
        rad = float(p.get("r", p.get("radius", ent.box_w * 0.5)))
        polys = make_circle_poly(max(0.5, rad), steps=64)
    elif kind == "ellipse":
        rx = float(p.get("rx", ent.box_w * 0.5))
        ry = float(p.get("ry", ent.box_h * 0.5))
        polys = make_ellipse_poly(max(0.5, rx), max(0.5, ry), steps=64)
    elif kind in ("arc", "ring"):
        rad = float(p.get("r", p.get("radius", min(ent.box_w, ent.box_h) * 0.5)))
        sd = float(p.get("start_deg", 0.0))
        ed = float(p.get("end_deg", 270.0))
        th = float(p.get("thickness", 16.0 if kind == "ring" else 0.0))
        polys, closed = make_arc_poly(max(0.5, rad), sd, ed, thickness=th, steps=64)
    elif kind == "poly":
        sides = max(3, int(float(p.get("sides", 6))))
        rad = float(p.get("r", p.get("radius", min(ent.box_w, ent.box_h) * 0.5)))
        cr = float(p.get("corner_r", 0.0))
        polys = make_poly_regular(sides, max(0.5, rad), corner_r=cr)
    elif kind == "star":
        pts = max(3, int(float(p.get("points", 5))))
        ro = float(p.get("r_outer", p.get("r", min(ent.box_w, ent.box_h) * 0.5)))
        ri = float(p.get("r_inner", ro * 0.45))
        cr = float(p.get("corner_r", 0.0))
        polys = make_star_poly(pts, max(0.5, ro), max(0.2, ri), corner_r=cr)
    elif kind == "capsule":
        polys = make_capsule_poly(ent.box_w, ent.box_h)
    elif kind == "callout":
        cr = float(p.get("corner_r", p.get("r", 16.0)))
        tx = float(p.get("tail_x", 0.0))
        ty = float(p.get("tail_y", -ent.box_h * 0.85))
        tw = float(p.get("tail_w", 28.0))
        polys = [np.asarray(make_callout_poly(ent.box_w, ent.box_h, corner_radius=cr, tail_x=tx, tail_y=ty, tail_width=tw), dtype=np.float64)]
    elif kind == "arrow":
        alen = float(p.get("length", ent.box_w))
        sw = float(p.get("shaft_w", ent.box_h * 0.35))
        hw = float(p.get("head_w", ent.box_h))
        hl = float(p.get("head_len", alen * 0.35))
        polys = [np.asarray(make_arrow_poly(length=alen, shaft_w=sw, head_w=hw, head_len=hl), dtype=np.float64)]
    elif kind == "pie":
        rad = float(p.get("r", p.get("radius", min(ent.box_w, ent.box_h) * 0.5)))
        sd = float(p.get("start_deg", 0.0))
        ed = float(p.get("end_deg", 270.0))
        polys = [np.asarray(make_pie_poly(max(0.5, rad), start_deg=sd, end_deg=ed), dtype=np.float64)]
    elif kind == "plus":
        stem = float(p.get("stem_size", min(ent.box_w, ent.box_h) * 0.3))
        polys = [np.asarray(make_plus_poly(ent.box_w, ent.box_h, stem_size=stem), dtype=np.float64)]
    elif kind == "moon":
        rad = float(p.get("r", p.get("radius", min(ent.box_w, ent.box_h) * 0.5)))
        ph = float(p.get("phase", 0.45))
        polys = [np.asarray(make_moon_poly(max(0.5, rad), phase=ph), dtype=np.float64)]
    elif kind == "teardrop":
        polys = [np.asarray(make_teardrop_poly(ent.box_w, ent.box_h), dtype=np.float64)]
    elif kind == "multifoil":
        lobes = max(3, int(float(p.get("lobes", 5))))
        ir = float(p.get("inner_ratio", 0.58))
        polys = [np.asarray(make_multifoil_poly(ent.box_w, ent.box_h, lobes=lobes, inner_ratio=ir), dtype=np.float64)]
    elif kind == "stamp":
        nx = max(2, int(float(p.get("notches_x", 8))))
        ny = max(2, int(float(p.get("notches_y", 6))))
        nd = float(p.get("notch_depth", 0.06))
        polys = [np.asarray(make_stamp_poly(ent.box_w, ent.box_h, notches_x=nx, notches_y=ny, notch_depth=nd), dtype=np.float64)]
    elif kind == "wideline":
        th = float(p.get("thickness", 0.22))
        polys = [np.asarray(make_wideline_poly(ent.box_w, ent.box_h, thickness=th), dtype=np.float64)]
    elif kind == "triangle":
        rad = float(p.get("r", p.get("radius", min(ent.box_w, ent.box_h) * 0.5)))
        polys = make_poly_regular(3, max(0.5, rad), corner_r=float(p.get("corner_r", 0.0)))
    elif kind == "penta":
        rad = float(p.get("r", p.get("radius", min(ent.box_w, ent.box_h) * 0.5)))
        polys = make_poly_regular(5, max(0.5, rad), corner_r=float(p.get("corner_r", 0.0)))
    elif kind == "quad":
        polys = make_rect_poly(ent.box_w, ent.box_h, r=float(p.get("r", 0.0)))
    elif kind == "cross":
        stem = float(p.get("stem_size", min(ent.box_w, ent.box_h) * 0.3))
        polys = [np.asarray(make_plus_poly(ent.box_w, ent.box_h, stem_size=stem), dtype=np.float64)]
    elif kind == "line":
        p1 = p.get("p1", (-ent.box_w * 0.5, 0.0))
        p2 = p.get("p2", (ent.box_w * 0.5, 0.0))
        pt1 = (float(p1[0]), float(p1[1])) if isinstance(p1, (tuple, list)) and len(p1) >= 2 else (-100.0, 0.0)
        pt2 = (float(p2[0]), float(p2[1])) if isinstance(p2, (tuple, list)) and len(p2) >= 2 else (100.0, 0.0)
        polys = make_line_poly(pt1, pt2)
        closed = False
    elif kind == "path":
        d_str = str(p.get("d", ""))
        if d_str:
            sps = parse_svg_path(d_str)
            ts = float(p.get("trim.start", 0.0))
            te = float(p.get("trim.end", 1.0))
            if ts > 1e-4 or te < 0.9999:
                sps = [trim_subpath(sp, ts, te) for sp in sps]
            for sp in sps:
                pts_a = flatten_subpath(sp, steps_per_seg=12)
                if len(pts_a) >= 2:
                    polys.append(np.asarray(pts_a, dtype=np.float64))
                    closed = sp.closed
    elif kind == "bool":
        a_id = str(p.get("a", "")).lstrip("#")
        b_id = str(p.get("b", "")).lstrip("#")
        op = str(p.get("op", "union")).strip().lower()
        ent_a = entity_map.get(a_id)
        ent_b = entity_map.get(b_id)
        if ent_a is not None and ent_b is not None:
            pa_loc, _ = _entity_local_vector_polys(ent_a, entity_map, depth + 1)
            pb_loc, _ = _entity_local_vector_polys(ent_b, entity_map, depth + 1)
            pa_rel = _transform_polys_anc(pa_loc, ent_a.pos_x - ent.pos_x, ent_a.pos_y - ent.pos_y, ent_a.scale_x, ent_a.scale_y, ent_a.rot_deg)
            pb_rel = _transform_polys_anc(pb_loc, ent_b.pos_x - ent.pos_x, ent_b.pos_y - ent.pos_y, ent_b.scale_x, ent_b.scale_y, ent_b.rot_deg)
            polys = boolean_op(pa_rel, pb_rel, op=op)
            closed = True

    if not polys:
        return ([], closed)

    # Apply non-destructive v5 vector modifiers
    rc_val = float(p.get("round_corners", 0.0))
    if rc_val > 1e-3:
        polys = [round_corners(pl, rc_val, closed=closed) for pl in polys if len(pl) >= 3]
    off_val = float(p.get("offset_path", 0.0))
    if abs(off_val) > 1e-3 and closed:
        join_m = str(p.get("join", "round")).strip().lower()
        polys = offset_path(polys, off_val, join=join_m)
    wig_amp = float(p.get("wiggle_amp", 0.0))
    if wig_amp > 1e-3:
        wig_freq = float(p.get("wiggle_freq", 4.0))
        wig_seed = int(float(p.get("wiggle_seed", 0)))
        polys = [wiggle_path(pl, amp=wig_amp, freq=wig_freq, seed=wig_seed, closed=closed) for pl in polys if len(pl) >= 2]

    return (polys, closed)


def _transform_polys_anc(
    polys: List[np.ndarray],
    tx: float,
    ty: float,
    sx: float,
    sy: float,
    rot_deg: float,
) -> List[np.ndarray]:
    rad = math.radians(rot_deg)
    c, s = math.cos(rad), math.sin(rad)
    out: List[np.ndarray] = []
    for pl in polys:
        if len(pl) == 0:
            continue
        x = pl[:, 0] * sx
        y = pl[:, 1] * sy
        rx = x * c - y * s + tx
        ry = x * s + y * c + ty
        out.append(np.stack([rx, ry], axis=-1))
    return out


def _render_vector_polys_to_fb(
    fb: np.ndarray,
    canvas: CanvasSpec,
    polys_anc: List[np.ndarray],
    closed: bool,
    ent: EvaluatedEntity,
    opacity_mult: float = 1.0,
) -> None:
    eff_op = max(0.0, min(1.0, ent.opacity * opacity_mult))
    if eff_op <= 1e-4 or not polys_anc:
        return
    p = ent.props
    fill_str = str(p.get("fill", "")).strip().lower()
    has_fill = closed and fill_str not in ("none", "transparent") and ent.fill_lin[3] > 1e-4
    if ent.kind == "line":
        has_fill = False
    if ent.kind == "arc" and not closed:
        has_fill = False

    if has_fill:
        for pl in polys_anc:
            if len(pl) >= 3:
                pts_px = [canvas.anc_to_px(float(pt[0]), float(pt[1])) for pt in pl]
                _draw_polygon_analytic(fb, pts_px, ent.fill_lin, eff_op)

    sw_anc = float(p.get("stroke_w", 0.0))
    if (ent.kind == "line" or (ent.kind == "arc" and not closed)) and sw_anc <= 0.0:
        sw_anc = 4.0
    if sw_anc > 1e-4:
        stroke_lin = p.get("_stroke_lin")
        if stroke_lin is None:
            stroke_lin = parse_color(str(p["stroke"])) if "stroke" in p else ent.fill_lin
        cap = str(p.get("cap", "round")).strip().lower()
        join = str(p.get("join", "round")).strip().lower()
        miter_lim = float(p.get("miter_limit", 4.0))
        dash = _parse_dash_prop(p.get("dash"))
        dash_off = float(p.get("dash_offset", 0.0))
        taper_s = float(p.get("taper_start", 0.0))
        taper_e = float(p.get("taper_end", 0.0))
        stroke_align = str(p.get("stroke_align", "centered")).strip().lower()
        use_band = bool(p.get("taper_band", False)) or ("width_start" in p or "width_end" in p)
        for pl in polys_anc:
            if len(pl) < 2:
                continue
            pl_use = np.asarray(offset_polygon_align(pl, sw_anc, align=stroke_align), dtype=np.float64) if (closed and stroke_align in ("inside", "outside")) else pl
            if use_band and not closed:
                ws = float(p.get("width_start", sw_anc * (1.0 - max(0.0, min(0.95, taper_s)))))
                we = float(p.get("width_end", sw_anc * (1.0 - max(0.0, min(0.95, taper_e)))))
                tp = float(p.get("taper_power", 1.0))
                band_poly = np.asarray(make_tapered_stroke(pl_use, width_start=ws, width_end=we, taper_power=tp), dtype=np.float64)
                stroke_polys = [band_poly] if len(band_poly) >= 3 else []
            else:
                stroke_polys = build_stroke_polygons(
                    pl_use,
                    width=sw_anc,
                    closed=closed,
                    cap=cap,
                    join=join,
                    miter_limit=miter_lim,
                    dash=dash,
                    dash_offset=dash_off,
                    taper_start=taper_s,
                    taper_end=taper_e,
                )
            if (
                closed
                and len(stroke_polys) >= 2
                and any(polygon_signed_area(sp) < 0.0 for sp in stroke_polys)
            ):
                outer_fb = np.zeros_like(fb)
                inner_fb = np.zeros_like(fb)
                white_lin = (1.0, 1.0, 1.0, 1.0)
                for sp in stroke_polys:
                    if len(sp) < 3:
                        continue
                    pts_px = [canvas.anc_to_px(float(pt[0]), float(pt[1])) for pt in sp]
                    if polygon_signed_area(sp) >= 0.0:
                        _draw_polygon_analytic(outer_fb, pts_px, white_lin, 1.0)
                    else:
                        _draw_polygon_analytic(inner_fb, pts_px, white_lin, 1.0)
                ring_a = np.clip(outer_fb[..., 3:4] - inner_fb[..., 3:4], 0.0, 1.0) * (eff_op * float(stroke_lin[3]))
                src_rgb = np.array(stroke_lin[:3], dtype=np.float32).reshape(1, 1, 3) * ring_a
                inv_a = 1.0 - ring_a
                fb[..., :3] = src_rgb + fb[..., :3] * inv_a
                fb[..., 3:4] = ring_a + fb[..., 3:4] * inv_a
            else:
                for sp in stroke_polys:
                    if len(sp) >= 3:
                        pts_px = [canvas.anc_to_px(float(pt[0]), float(pt[1])) for pt in sp]
                        _draw_polygon_analytic(fb, pts_px, stroke_lin, eff_op)


def _apply_entity_blur(layer: np.ndarray, sigma_px: float) -> np.ndarray:
    if sigma_px <= 0.15:
        return layer
    if _C_LIB is not None:
        out = np.ascontiguousarray(layer.copy(), dtype=np.float32)
        _C_LIB.kine_blur_4tier_f32(out.ctypes.data, int(out.shape[1]), int(out.shape[0]), float(sigma_px))
        return out
    return apply_fx_blur(layer, sigma=sigma_px)


def _apply_entity_shadow(
    fb: np.ndarray,
    ent_fb: np.ndarray,
    canvas: CanvasSpec,
    shadow_prop: Any,
) -> None:
    """Render drop shadow behind entity using its alpha channel."""
    if not isinstance(shadow_prop, (tuple, list)) or len(shadow_prop) < 4:
        return
    dx_anc = float(shadow_prop[0])
    dy_anc = float(shadow_prop[1])
    blur_anc = max(0.0, float(shadow_prop[2]))
    col_str = str(shadow_prop[4]) if len(shadow_prop) >= 5 else str(shadow_prop[3])
    try:
        scol = parse_color(col_str)
    except ValueError:
        scol = (0.0, 0.0, 0.0, 0.45)
    alpha = np.clip(ent_fb[..., 3], 0.0, 1.0)
    if float(np.max(alpha)) <= 1e-5:
        return
    sh_fb = np.zeros_like(ent_fb)
    sa = alpha * float(scol[3])
    sh_fb[..., 0] = scol[0] * sa
    sh_fb[..., 1] = scol[1] * sa
    sh_fb[..., 2] = scol[2] * sa
    sh_fb[..., 3] = sa
    sigma_px = canvas.anc_len_to_px(blur_anc) * 0.5
    if sigma_px > 0.15:
        sh_fb = _apply_entity_blur(sh_fb, sigma_px)
    dx_px = int(round(canvas.anc_len_to_px(dx_anc)))
    dy_px = int(round(-canvas.anc_len_to_px(dy_anc)))
    _blend_rgba_linear(fb, sh_fb, dx_px, dy_px, 1.0)



from collections import OrderedDict as _OrderedDict

_NATIVE_IMG_CACHE: "_OrderedDict[Tuple[Any, ...], np.ndarray]" = _OrderedDict()
_NATIVE_IMG_CACHE_MAX_ITEMS = 32
_NATIVE_IMG_CACHE_MAX_BYTES = 96 * 1024 * 1024      # 96 MB hard RAM cap per worker (anti-OOM)
_NATIVE_IMG_CACHE_SINGLE_CAP = 32 * 1024 * 1024     # Do not cache huge transient zoom frames > 32 MB
_NATIVE_IMG_CACHE_BYTES = 0


def _clear_native_img_cache() -> None:
    global _NATIVE_IMG_CACHE_BYTES
    _NATIVE_IMG_CACHE.clear()
    _NATIVE_IMG_CACHE_BYTES = 0


def _load_native_img_sprite_linear(
    img_path: Path,
    dst_w_px: int,
    dst_h_px: int,
    fit: str = "contain",
    radius_px: float = 0.0,
    border_rgba: Optional[Tuple[int, int, int, int]] = None,
    border_w_px: int = 0,
) -> np.ndarray:
    """Load raster PNG/JPEG into premultiplied linear-light RGBA32F sprite with byte-bounded LRU cache."""
    global _NATIVE_IMG_CACHE_BYTES
    from PIL import Image, ImageDraw
    from .color import srgb_to_linear

    st_mtime = img_path.stat().st_mtime_ns
    tw = max(2, min(8192, int(round(dst_w_px))))
    th = max(2, min(8192, int(round(dst_h_px))))
    key = (str(img_path), st_mtime, tw, th, fit, round(radius_px, 1), border_rgba, int(border_w_px))
    cached = _NATIVE_IMG_CACHE.get(key)
    if cached is not None:
        _NATIVE_IMG_CACHE.move_to_end(key)
        return cached

    with Image.open(img_path) as raw_im:
        im = raw_im.convert("RGBA")

    iw, ih = im.size
    if fit == "fill":
        canvas_im = im.resize((tw, th), Image.Resampling.LANCZOS)
    elif fit == "cover":
        scale_f = max(tw / max(1, iw), th / max(1, ih))
        rw = max(tw, int(round(iw * scale_f)))
        rh = max(th, int(round(ih * scale_f)))
        resized = im.resize((rw, rh), Image.Resampling.LANCZOS)
        x0 = max(0, (rw - tw) // 2)
        y0 = max(0, (rh - th) // 2)
        canvas_im = resized.crop((x0, y0, x0 + tw, y0 + th))
    else:
        # contain (default): preserve full image without cropping
        scale_f = min(tw / max(1, iw), th / max(1, ih))
        rw = max(1, int(round(iw * scale_f)))
        rh = max(1, int(round(ih * scale_f)))
        resized = im.resize((rw, rh), Image.Resampling.LANCZOS)
        canvas_im = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
        canvas_im.paste(resized, ((tw - rw) // 2, (th - rh) // 2), resized)

    if radius_px > 0.5:
        mask = Image.new("L", (tw, th), 0)
        md = ImageDraw.Draw(mask)
        md.rounded_rectangle([0, 0, tw - 1, th - 1], radius=min(radius_px, 0.5 * min(tw, th)), fill=255)
        old_a = np.asarray(canvas_im.getchannel("A"), dtype=np.uint16)
        m_arr = np.asarray(mask, dtype=np.uint16)
        new_a = ((old_a * m_arr) // 255).astype(np.uint8)
        canvas_im.putalpha(Image.fromarray(new_a, mode="L"))

    if border_rgba is not None and border_w_px > 0:
        bd = ImageDraw.Draw(canvas_im)
        if radius_px > 0.5:
            bd.rounded_rectangle([0, 0, tw - 1, th - 1], radius=min(radius_px, 0.5 * min(tw, th)), outline=border_rgba, width=int(border_w_px))
        else:
            bd.rectangle([0, 0, tw - 1, th - 1], outline=border_rgba, width=int(border_w_px))

    arr = np.asarray(canvas_im, dtype=np.float32) / 255.0
    lin = np.empty_like(arr, dtype=np.float32)
    alpha = arr[..., 3:4]
    lin[..., :3] = srgb_to_linear(arr[..., :3]) * alpha
    lin[..., 3:4] = alpha

    nbytes = int(lin.nbytes)
    if nbytes <= _NATIVE_IMG_CACHE_SINGLE_CAP:
        while _NATIVE_IMG_CACHE and (
            len(_NATIVE_IMG_CACHE) >= _NATIVE_IMG_CACHE_MAX_ITEMS
            or (_NATIVE_IMG_CACHE_BYTES + nbytes) > _NATIVE_IMG_CACHE_MAX_BYTES
        ):
            _, evicted = _NATIVE_IMG_CACHE.popitem(last=False)
            _NATIVE_IMG_CACHE_BYTES = max(0, _NATIVE_IMG_CACHE_BYTES - int(evicted.nbytes))
        _NATIVE_IMG_CACHE[key] = lin
        _NATIVE_IMG_CACHE_BYTES += nbytes
    return lin


def _render_single_entity(
    fb: np.ndarray,
    graph: CompiledGraph,
    canvas: CanvasSpec,
    ent: EvaluatedEntity,
    t: float,
    tile_batch: List[KineTilePrim],
    entity_map: Dict[str, EvaluatedEntity],
    audio_track: Optional[AudioFeatureTrack] = None,
    cam: Optional[Camera3D] = None,
) -> None:
    """Render one evaluated entity onto `fb` (batching SDF primitives into `tile_batch`)."""
    if ent.opacity <= 1e-4:
        return

    cx_anc, cy_anc = _apply_pivot(
        ent.pos_x, ent.pos_y, ent.piv_x, ent.piv_y, ent.scale_x, ent.scale_y, ent.rot_deg
    )
    fps = max(1, canvas.fps)
    allow_mb = bool(ent.props.get("motion_blur", True))
    vx_px = canvas.anc_len_to_px(ent.vel_x / fps) if allow_mb else 0.0
    vy_px = -canvas.anc_len_to_px(ent.vel_y / fps) if allow_mb else 0.0  # screen +Y down

    if ent.kind == "rect":
        if _entity_has_vector_mods(ent):
            _flush_tile_prims(fb, tile_batch)
            polys, closed = _entity_local_vector_polys(ent, entity_map)
            polys_w = _transform_polys_anc(polys, cx_anc, cy_anc, ent.scale_x, ent.scale_y, ent.rot_deg)
            _render_vector_polys_to_fb(fb, canvas, polys_w, closed, ent)
            return
        grad_to, is_rad = _parse_gradient_prop(ent)
        fill_c = ent.fill_lin
        if "rgrad" in ent.props and isinstance(ent.props["rgrad"], (tuple, list)):
            fill_c = parse_color(str(ent.props["rgrad"][0]))
        elif "lgrad" in ent.props and isinstance(ent.props["lgrad"], (tuple, list)):
            fill_c = parse_color(str(ent.props["lgrad"][0]))
        r_corner = float(ent.props.get("r", ent.props.get("rad", 0.0)))
        if str(ent.props.get("fill", "")).strip().lower() not in ("none", "transparent"):
            tile_batch.append(
                _make_rect_prim(
                    canvas,
                    cx_anc,
                    cy_anc,
                    ent.box_w * ent.scale_x,
                    ent.box_h * ent.scale_y,
                    r_corner * min(ent.scale_x, ent.scale_y),
                    fill_c,
                    ent.opacity,
                    rot_deg=ent.rot_deg,
                    vx_px=vx_px,
                    vy_px=vy_px,
                    grad_to_lin=grad_to,
                    radial_grad=is_rad,
                )
            )
        if ("stroke" in ent.props or "_stroke_lin" in ent.props) and float(ent.props.get("stroke_w", 0.0)) > 0.0:
            _flush_tile_prims(fb, tile_batch)
            st_lin = ent.props.get("_stroke_lin") or parse_color(str(ent.props["stroke"]))
            _draw_rounded_rect_stroke(
                fb,
                canvas,
                cx_anc,
                cy_anc,
                ent.box_w * ent.scale_x,
                ent.box_h * ent.scale_y,
                r_corner * min(ent.scale_x, ent.scale_y),
                st_lin,
                float(ent.props["stroke_w"]),
                ent.opacity,
                rot_deg=ent.rot_deg,
            )

    elif ent.kind == "circle":
        if _entity_has_vector_mods(ent) or float(ent.props.get("stroke_w", 0.0)) > 0.0 or abs(ent.scale_x - ent.scale_y) > 1e-3:
            _flush_tile_prims(fb, tile_batch)
            polys, closed = _entity_local_vector_polys(ent, entity_map)
            polys_w = _transform_polys_anc(polys, cx_anc, cy_anc, ent.scale_x, ent.scale_y, ent.rot_deg)
            _render_vector_polys_to_fb(fb, canvas, polys_w, closed, ent)
            return
        _r_prop = float(ent.props.get("r", 0.0))
        _rad_prop = float(ent.props.get("radius", 0.0))
        rad_anc = (_r_prop if _r_prop > 1e-4 else (_rad_prop if _rad_prop > 1e-4 else ent.box_w * 0.5)) * max(ent.scale_x, ent.scale_y)
        if str(ent.props.get("fill", "")).strip().lower() not in ("none", "transparent") and ent.fill_lin[3] > 1e-4:
            tile_batch.append(
                _make_circle_prim(canvas, cx_anc, cy_anc, rad_anc, ent.fill_lin, ent.opacity, vx_px=vx_px, vy_px=vy_px)
            )

    elif ent.kind in ("ellipse", "arc", "ring", "poly", "star", "capsule", "line", "bool", "callout", "arrow", "pie", "plus", "cross", "moon", "teardrop", "multifoil", "stamp", "wideline", "triangle", "penta", "quad"):
        _flush_tile_prims(fb, tile_batch)
        polys, closed = _entity_local_vector_polys(ent, entity_map)
        polys_w = _transform_polys_anc(polys, cx_anc, cy_anc, ent.scale_x, ent.scale_y, ent.rot_deg)
        _render_vector_polys_to_fb(fb, canvas, polys_w, closed, ent)

    elif ent.kind == "repeater":
        _flush_tile_prims(fb, tile_batch)
        src_ref = str(ent.props.get("of", "")).lstrip("#")
        src_ent = entity_map.get(src_ref)
        if src_ent is None:
            return
        base_polys, closed = _entity_local_vector_polys(src_ent, entity_map)
        if not base_polys:
            return
        cnt = max(1, int(float(ent.props.get("count", 5))))
        mode = str(ent.props.get("mode", "linear")).strip().lower()
        default_sp = (0.0, 0.0) if mode == "radial" else (40.0, 0.0)
        sp_raw = ent.props.get("step_pos", default_sp)
        step_pos = (float(sp_raw[0]), float(sp_raw[1])) if isinstance(sp_raw, (tuple, list)) and len(sp_raw) >= 2 else default_sp
        step_rot = float(ent.props.get("step_rot", ent.props.get("step_rot_deg", 0.0)))
        step_scale = float(ent.props.get("step_scale", 1.0))
        step_op = float(ent.props.get("step_opacity", 1.0))
        rad_rep = float(ent.props.get("radius", ent.props.get("r", 120.0)))
        cols_rep = max(1, int(float(ent.props.get("cols", 4))))
        copies = apply_repeater(
            base_polys,
            count=cnt,
            mode=mode,
            step_pos=step_pos,
            step_rot_deg=step_rot,
            step_scale=step_scale,
            step_opacity=step_op,
            radius=rad_rep,
            cols=cols_rep,
        )
        # Render each repeated copy with parent/repeater transform
        draw_ent = ent if ("fill" in ent.props or "stroke" in ent.props) else src_ent
        for copy_polys, copy_op in copies:
            polys_w = _transform_polys_anc(copy_polys, cx_anc, cy_anc, ent.scale_x, ent.scale_y, ent.rot_deg)
            _render_vector_polys_to_fb(fb, canvas, polys_w, closed, draw_ent, opacity_mult=copy_op * ent.opacity / max(1e-4, draw_ent.opacity))

    elif ent.kind == "grid":
        gw = (ent.box_w if "box" in ent.props else 1000.0 * canvas.aspect) * ent.scale_x
        gh = (ent.box_h if "box" in ent.props else 1000.0) * ent.scale_y
        if "step" in ent.props:
            step_anc = max(10.0, float(ent.props["step"]))
            cols = max(1, int(round(gw / step_anc)))
            rows = max(1, int(round(gh / step_anc)))
        else:
            cols = max(1, int(ent.props.get("cols", 8)))
            rows = max(1, int(ent.props.get("rows", 5)))
        sw_px = max(1.0, canvas.anc_len_to_px(float(ent.props.get("stroke_w", 1.5))))
        left, right = cx_anc - gw * 0.5, cx_anc + gw * 0.5
        bot, top = cy_anc - gh * 0.5, cy_anc + gh * 0.5
        for c_i in range(cols + 1):
            gx = left + gw * (c_i / float(cols))
            p0 = canvas.anc_to_px(gx, bot)
            p1 = canvas.anc_to_px(gx, top)
            tile_batch.append(_make_line_prim(p0[0], p0[1], p1[0], p1[1], sw_px, ent.fill_lin, ent.opacity))
        for r_i in range(rows + 1):
            gy = bot + gh * (r_i / float(rows))
            p0 = canvas.anc_to_px(left, gy)
            p1 = canvas.anc_to_px(right, gy)
            tile_batch.append(_make_line_prim(p0[0], p0[1], p1[0], p1[1], sw_px, ent.fill_lin, ent.opacity))

    elif ent.kind == "text":
        _flush_tile_prims(fb, tile_batch)
        txt = str(ent.props.get("txt", "")).replace("\\n", "\n")
        if not txt:
            return
        # Typewriter reveal & blinking cursor
        if "reveal" in ent.props or "cursor" in ent.props:
            rev = float(ent.props.get("reveal", 1.0))
            cur_ch = str(ent.props.get("cursor", ""))
            cur_hz = float(ent.props.get("cursor_blink", 0.0))
            if rev < 0.9999 or cur_ch:
                txt = slice_graphemes_typewriter(txt, reveal=rev, cursor=cur_ch, cursor_blink_hz=cur_hz, t=t)
                if not txt:
                    return

        font_name = str(ent.props.get("font", "sans-bold"))
        size_anc = float(ent.props.get("size", 56.0)) * ent.scale_y
        px_size = max(8, int(round(canvas.anc_len_to_px(size_anc))))
        max_w_px = int(round(canvas.anc_len_to_px(ent.box_w * ent.scale_x))) if "box" in ent.props else 0

        # Text-on-Path (path=#id, path_offset=...)
        if "path" in ent.props:
            p_ref = str(ent.props["path"]).lstrip("#")
            p_ent = entity_map.get(p_ref)
            if p_ent is not None:
                p_polys, _ = _entity_local_vector_polys(p_ent, entity_map)
                if p_polys:
                    p_world = _transform_polys_anc(p_polys, p_ent.pos_x, p_ent.pos_y, p_ent.scale_x, p_ent.scale_y, p_ent.rot_deg)
                    pts_px = np.asarray([canvas.anc_to_px(float(pt[0]), float(pt[1])) for pt in p_world[0]], dtype=np.float64)
                    path_off_px = canvas.anc_len_to_px(float(ent.props.get("path_offset", 0.0)))
                    trk_px = canvas.anc_len_to_px(float(ent.props.get("tracking", 0.0)))
                    align_m = str(ent.props.get("path_align", "tangent")).strip().lower()
                    placed = layout_text_on_path(txt, pts_px, float(px_size), path_offset=path_off_px, tracking_px=trk_px, align=align_m, font_name=font_name)
                    fnt = load_font(font_name, px_size)
                    asc, desc = fnt.getmetrics()
                    lh = max(px_size, asc + desc + 4)
                    for ch, gx, gy, ang_deg in placed:
                        if not ch.strip():
                            continue
                        bb = fnt.getbbox(ch)
                        gw = max(4, (bb[2] - min(0, bb[0])) + 4)
                        xoff = -min(0, bb[0])
                        g_img = Image.new("L", (gw, lh), 0)
                        ImageDraw.Draw(g_img).text((xoff, 2), ch, fill=255, font=fnt)
                        if abs(ang_deg) > 1e-3:
                            g_img = g_img.rotate(-ang_deg, resample=Image.Resampling.BILINEAR, expand=True)
                        g_arr = np.asarray(g_img, dtype=np.uint8)
                        _blend_mask_linear(
                            fb, g_arr, int(round(gx - g_arr.shape[1] * 0.5)), int(round(gy - g_arr.shape[0] * 0.5)), ent.fill_lin, ent.opacity
                        )
                    return

        # Full v5 Text Animator (glyph.* / word.* / line.* + Range Selector + scale/rot/blur/fill/opacity)
        if ent.stagger_tracks:
            if any(tr.prop.startswith("line.") for tr in ent.stagger_tracks):
                unit_mode = "line"
            elif any(tr.prop.startswith("word.") for tr in ent.stagger_tracks):
                unit_mode = "word"
            else:
                unit_mode = "glyph"
            units = layout_text_units(txt, font_name=font_name, size_anc=size_anc, canvas=canvas, mode=unit_mode)
            if units:
                total_w = max(canvas.anc_len_to_px(u.x_offset + u.width) for u in units)
                total_h = max(canvas.anc_len_to_px(u.y_offset + u.height) for u in units)
                cx_px, cy_px = canvas.anc_to_px(cx_anc, cy_anc)
                base_x = cx_px - total_w * 0.5
                base_y = cy_px - total_h * 0.5
                fnt = load_font(font_name, px_size)
                asc, desc = fnt.getmetrics()
                line_h = max(px_size, asc + desc + 4)
                n_units = len(units)
                for u in units:
                    du_x = 0.0
                    du_y = 0.0
                    du_scale = 1.0
                    du_rot = 0.0
                    du_op = ent.opacity
                    du_blur = 0.0
                    du_fill = ent.fill_lin
                    for tr in ent.stagger_tracks:
                        stag_s = float(tr.props.get("stag", 0.03))
                        order = str(tr.props.get("order", "forward")).strip().lower()
                        eff_idx = (n_units - 1 - u.index) if order == "reverse" else (abs(u.index - (n_units - 1) * 0.5) if order == "center_out" else u.index)
                        t0_u = tr.t0 + eff_idx * stag_s
                        t1_u = tr.t1 + eff_idx * stag_s
                        dur_u = max(1e-5, t1_u - t0_u)
                        spec = graph.program.curves.get(tr.curve_name, CURVE_PRESETS["snap"])
                        sub_p = tr.prop.split(".", 1)[-1]
                        if sub_p == "fill":
                            c0 = parse_color(str(tr.v_from))
                            c1 = parse_color(str(tr.v_to))
                            u_p = 0.0 if t <= t0_u else (1.0 if t >= t1_u else eval_curve(spec, (t - t0_u) / dur_u).p)
                            du_fill = lerp_oklab(c0, c1, max(0.0, min(1.0, u_p)))
                            continue
                        if t <= t0_u:
                            val = float(tr.v_from)
                        elif t >= t1_u:
                            val = float(tr.v_to)
                        else:
                            j = eval_curve(spec, (t - t0_u) / dur_u)
                            val = float(tr.v_from) + (float(tr.v_to) - float(tr.v_from)) * j.p
                        if sub_p == "y":
                            du_y += -canvas.anc_len_to_px(val)
                        elif sub_p == "x":
                            du_x += canvas.anc_len_to_px(val)
                        elif sub_p == "scale":
                            du_scale *= max(0.05, val)
                        elif sub_p == "rot":
                            du_rot += val
                        elif sub_p == "opacity":
                            du_op *= max(0.0, min(1.0, val))
                        elif sub_p == "blur":
                            du_blur = max(du_blur, canvas.anc_len_to_px(max(0.0, val)))
                    if du_op <= 1e-4 or not u.text.strip():
                        continue
                    bb = fnt.getbbox(u.text)
                    gw_u = max(4, (bb[2] - min(0, bb[0])) + 4)
                    x_off_u = -min(0, bb[0])
                    g_img = Image.new("L", (gw_u, line_h), 0)
                    ImageDraw.Draw(g_img).text((x_off_u, 2), u.text, fill=255, font=fnt)
                    if abs(du_scale - 1.0) > 1e-3:
                        nw = max(2, int(round(g_img.width * du_scale)))
                        nh = max(2, int(round(g_img.height * du_scale)))
                        g_img = g_img.resize((nw, nh), Image.Resampling.BILINEAR)
                    if abs(du_rot) > 1e-3:
                        g_img = g_img.rotate(du_rot, resample=Image.Resampling.BILINEAR, expand=True)
                    mask = np.asarray(g_img, dtype=np.uint8)
                    ux_px = canvas.anc_len_to_px(u.x_offset) + canvas.anc_len_to_px(u.width) * 0.5
                    uy_px = canvas.anc_len_to_px(u.y_offset) + canvas.anc_len_to_px(u.height) * 0.5
                    dx_pos = int(round(base_x + ux_px + du_x - mask.shape[1] * 0.5))
                    dy_pos = int(round(base_y + uy_px + du_y - mask.shape[0] * 0.5))
                    if du_blur > 0.25:
                        pad = int(math.ceil(du_blur * 2.5)) + 2
                        tmp_l = np.zeros((mask.shape[0] + pad * 2, mask.shape[1] + pad * 2, 4), dtype=np.float32)
                        _blend_mask_linear(tmp_l, mask, pad, pad, du_fill, du_op)
                        tmp_l = _apply_entity_blur(tmp_l, du_blur)
                        _blend_rgba_linear(fb, tmp_l, dx_pos - pad, dy_pos - pad, 1.0)
                    else:
                        _blend_mask_linear(fb, mask, dx_pos, dy_pos, du_fill, du_op)
                return

        # Vector Bezier Glyph Outlines when outline=true, stroke_w>0, or trim.end<1 (crisp at any zoom!)
        wants_outline = (
            ent.props.get("outline") in (True, "true", "True", 1)
            or float(ent.props.get("stroke_w", 0.0)) > 0.0
            or float(ent.props.get("trim.end", 1.0)) < 0.9999
            or float(ent.props.get("trim.start", 0.0)) > 1e-4
        )
        if wants_outline:
            lines_out = txt.splitlines() or [txt]
            line_step = size_anc * 1.25
            total_h_anc = line_step * max(1, len(lines_out))
            ts = max(0.0, min(1.0, float(ent.props.get("trim.start", 0.0))))
            te = max(ts, min(1.0, float(ent.props.get("trim.end", 1.0))))
            sw_anc = float(ent.props.get("stroke_w", 2.5 if ent.props.get("outline") in (True, "true", "True", 1) else 0.0))
            sw_px = max(1.0, canvas.anc_len_to_px(sw_anc)) if sw_anc > 0.0 else 0.0
            stroke_lin = parse_color(str(ent.props["stroke"])) if "stroke" in ent.props else ent.fill_lin
            fill_outline = ent.props.get("outline_fill", ent.props.get("outline") not in (True, "true", "True", 1))
            rot_r = math.radians(ent.rot_deg)
            rc, rs = math.cos(rot_r), math.sin(rot_r)
            has_rot = abs(ent.rot_deg) > 1e-3
            outline_prims: List[KineTilePrim] = []
            any_glyph = False
            for li, line_txt in enumerate(lines_out):
                if not line_txt:
                    continue
                glyphs = extract_glyph_outlines(line_txt, font_name=font_name, scale=size_anc, samples_per_curve=10)
                if not glyphs:
                    continue
                any_glyph = True
                total_adv = sum(g.advance_em for g in glyphs)
                ox_base = cx_anc - 0.5 * total_adv * ent.scale_x
                oy_line = cy_anc + 0.5 * total_h_anc - (li + 0.85) * line_step
                for g in glyphs:
                    for poly in g.contours_polylines:
                        if len(poly) < 2:
                            continue
                        pts_px = []
                        for pt in poly:
                            ax = ox_base + pt[0] * ent.scale_x
                            ay = oy_line + pt[1] * ent.scale_y
                            if has_rot:
                                dx, dy = ax - cx_anc, ay - cy_anc
                                ax = cx_anc + dx * rc - dy * rs
                                ay = cy_anc + dx * rs + dy * rc
                            pts_px.append(canvas.anc_to_px(ax, ay))
                        if fill_outline and len(pts_px) >= 3 and ts <= 1e-4 and te >= 0.9999:
                            _draw_polygon_analytic(fb, pts_px, ent.fill_lin, ent.opacity)
                        if sw_px > 0.0:
                            n_pts = len(pts_px)
                            i0 = int(math.floor(ts * (n_pts - 1)))
                            i1 = max(i0 + 1, int(math.ceil(te * (n_pts - 1))))
                            for idx_p in range(i0, min(n_pts - 1, i1)):
                                a = pts_px[idx_p]
                                b = pts_px[idx_p + 1]
                                outline_prims.append(_make_line_prim(a[0], a[1], b[0], b[1], sw_px, stroke_lin, ent.opacity))
            if any_glyph:
                if outline_prims:
                    _flush_tile_prims(fb, outline_prims)
                return

        # Multiline Knuth-Plass balanced wrapping when text exceeds box width
        if max_w_px > 20 and "\n" not in txt:
            m_single = measure_text(txt, font_name, size_anc, canvas)
            if canvas.anc_len_to_px(m_single.typo_w_anc) > max_w_px:
                lines = wrap_text_knuth_plass(txt, max_w_px, font_name=font_name, px_size=px_size)
                txt = "\n".join(lines)

        mask = _render_text_u8(txt, font_name=font_name, px_size=px_size)
        if abs(ent.rot_deg) > 1e-3:
            mask = np.asarray(
                Image.fromarray(mask, mode="L").rotate(ent.rot_deg, resample=Image.Resampling.BILINEAR, expand=True),
                dtype=np.uint8,
            )
        cx_px, cy_px = canvas.anc_to_px(cx_anc, cy_anc)
        is_static = math.hypot(vx_px, vy_px) < 0.5
        top_y = snap_baseline_px(cy_px - mask.shape[0] * 0.5, px_size, is_static=is_static)
        left_x = int(round(cx_px - mask.shape[1] * 0.5))
        if not is_static and math.hypot(vx_px, vy_px) >= 1.5 and _C_LIB is not None:
            pad_x = int(math.ceil(abs(vx_px) * 0.4)) + 2
            pad_y = int(math.ceil(abs(vy_px) * 0.4)) + 2
            lh, lw = mask.shape[0] + pad_y * 2, mask.shape[1] + pad_x * 2
            layer = np.zeros((lh, lw, 4), dtype=np.float32)
            _blend_mask_linear(layer, mask, pad_x, pad_y, ent.fill_lin, ent.opacity)
            blurred = _apply_layer_motion_blur(layer, vx_px, vy_px)
            _blend_rgba_linear(fb, blurred, left_x - pad_x, int(round(top_y)) - pad_y, 1.0)
        else:
            _blend_mask_linear(fb, mask, left_x, int(round(top_y)), ent.fill_lin, ent.opacity)

    elif ent.kind == "counter":
        _flush_tile_prims(fb, tile_batch)
        val = float(ent.props.get("value", ent.props.get("val", 0.0)))
        fmt = str(ent.props.get("fmt", "$#,###"))
        font_name = str(ent.props.get("font", "mono-bold"))
        px_size = max(10, int(round(canvas.anc_len_to_px(float(ent.props.get("size", 64.0)) * ent.scale_y))))
        # Use True Vertical Scrolling Odometer Drum!
        odo_img, _ = render_odometer_drum(val, font_name=font_name, px_size=px_size, fmt=fmt)
        mask = np.asarray(odo_img, dtype=np.uint8)
        cx_px, cy_px = canvas.anc_to_px(cx_anc, cy_anc)
        _blend_mask_linear(
            fb, mask, int(round(cx_px - mask.shape[1] * 0.5)), int(round(cy_px - mask.shape[0] * 0.5)), ent.fill_lin, ent.opacity
        )

    elif ent.kind == "path":
        _flush_tile_prims(fb, tile_batch)
        d_str = str(ent.props.get("d", ""))
        if not d_str or ent.props.get("hidden", False):
            return
        if _entity_has_vector_mods(ent):
            polys, closed = _entity_local_vector_polys(ent, entity_map)
            polys_w = _transform_polys_anc(polys, cx_anc, cy_anc, ent.scale_x, ent.scale_y, ent.rot_deg)
            _render_vector_polys_to_fb(fb, canvas, polys_w, closed, ent)
            return
        sps = parse_svg_path(d_str)
        ts, te = float(ent.props.get("trim.start", 0.0)), float(ent.props.get("trim.end", 1.0))
        if ts > 1e-4 or te < 0.9999:
            sps = [trim_subpath(sp, ts, te) for sp in sps]
        stroke_lin = ent.props.get("_stroke_lin") or (parse_color(str(ent.props["stroke"])) if "stroke" in ent.props else None)
        _draw_subpaths(
            fb, canvas, sps, cx_anc, cy_anc, ent.scale_x, ent.scale_y,
            ent.fill_lin, ent.opacity, stroke_lin=stroke_lin, stroke_w_anc=float(ent.props.get("stroke_w", 0.0)),
        )

    elif ent.kind == "morph":
        _flush_tile_prims(fb, tile_batch)
        pairs = graph.morph_cache.get(ent.id)
        if not pairs:
            return
        sps = eval_morph(pairs, float(ent.props.get("t", 0.0)))
        stroke_lin = parse_color(str(ent.props["stroke"])) if "stroke" in ent.props else None
        _draw_subpaths(
            fb, canvas, sps, cx_anc, cy_anc, ent.scale_x, ent.scale_y,
            ent.fill_lin, ent.opacity, stroke_lin=stroke_lin, stroke_w_anc=float(ent.props.get("stroke_w", 0.0)),
        )

    elif ent.kind == "rig.ik2":
        _flush_tile_prims(fb, tile_batch)
        root = ent.props.get("root", (ent.pos_x, ent.pos_y))
        target = ent.props.get("target", (ent.pos_x + 200.0, ent.pos_y))
        l1, l2 = float(ent.props.get("l1", 140.0)), float(ent.props.get("l2", 140.0))
        bend = str(ent.props.get("bend", "ccw")).lower()
        soft = float(ent.props.get("soft", 0.06))
        style = str(ent.props.get("style", "rubberhose"))
        sw_px = max(2.0, canvas.anc_len_to_px(float(ent.props.get("stroke_w", 18.0))))
        r_pt = (float(root[0]), float(root[1]))
        t_pt = (float(target[0]), float(target[1]))
        res = solve_ik2_soft(r_pt, t_pt, l1, l2, bend=bend, soft_ratio=soft)
        if style == "rubberhose":
            seg = rubberhose_cubic(res, bendiness=float(ent.props.get("bendiness", ent.props.get("roundness", 0.65))))
            pts_px = [canvas.anc_to_px(*eval_cubic(seg, i / 24.0)) for i in range(25)]
            elbow_px = canvas.anc_to_px(*eval_cubic(seg, 0.5))
        else:
            pts_px = [canvas.anc_to_px(*res.root), canvas.anc_to_px(*res.elbow), canvas.anc_to_px(*res.effector)]
            elbow_px = pts_px[1]
        for i in range(len(pts_px) - 1):
            tile_batch.append(_make_line_prim(pts_px[i][0], pts_px[i][1], pts_px[i + 1][0], pts_px[i + 1][1], sw_px, ent.fill_lin, ent.opacity))
        joint_col = parse_color(str(ent.props.get("joint_fill", "#F8FAFC")))
        jr = max(3.0, canvas.anc_len_to_px(float(ent.props.get("stroke_w", 18.0)) * 0.45))
        for jx, jy in (pts_px[0], elbow_px, pts_px[-1]):
            tile_batch.append(
                KineTilePrim(
                    type=1, opaque_full=0, additive=0, _pad=0,
                    x0=jx - jr - 2, y0=jy - jr - 2, x1=jx + jr + 2, y1=jy + jr + 2,
                    cx=jx, cy=jy, hw=jr, hh=jr, radius=jr, stroke_w=0.0, rot_cos=1.0, rot_sin=0.0,
                    r=joint_col[0], g=joint_col[1], b=joint_col[2], a=joint_col[3] * ent.opacity,
                    r2=0, g2=0, b2=0, a2=0, vx=0, vy=0, grad_dx=0, grad_dy=0,
                )
            )
        _flush_tile_prims(fb, tile_batch)

    elif ent.kind == "sim.particle":
        _flush_tile_prims(fb, tile_batch)
        vel = ent.props.get("vel", (0.0, 320.0))
        vx, vy = (float(vel[0]), float(vel[1])) if isinstance(vel, (tuple, list)) and len(vel) >= 2 else (0.0, 320.0)
        spec = ParticleEmitterSpec(
            pos_x=cx_anc, pos_y=cy_anc, pos_z=ent.pos_z,
            count=min(MAX_PARTICLES_CAP, int(ent.props.get("count", 250))),
            seed=int(ent.props.get("seed", 42)),
            life=float(ent.props.get("life", 1.2)),
            emit_start=float(ent.props.get("emit_start", 0.0)),
            emit_dur=float(ent.props.get("emit_dur", 0.4)),
            vel_x=vx, vel_y=vy,
            spread_deg=float(ent.props.get("spread", 45.0)),
            grav_y=float(ent.props.get("grav", -420.0)),
            drag=float(ent.props.get("drag", 0.35)),
            radius=float(ent.props.get("r", 5.5)),
            z_spread=float(ent.props.get("z_spread", 0.0)),
            color_lin=ent.fill_lin,
        )
        ev_p = eval_stateless_particles(
            spec, t,
            audio_i1=audio_track.force_i1 if audio_track is not None else None,
            audio_i2=audio_track.force_i2 if audio_track is not None else None,
            audio_force_y=float(ent.props.get("audio_force", 0.0)),
            max_particles_cap=MAX_PARTICLES_CAP,
        )
        _splat_particles(fb, canvas, ev_p, cam=cam, additive=bool(ent.props.get("additive", True)))

    elif ent.kind == "traj":
        # Playback of pre-baked `.kbin` rigid-body trajectories OR 1s PhysicsCheckpointPool
        kb = graph.kbin_tracks.get(ent.id)
        rad_anc = float(ent.props.get("r", ent.props.get("radius", 32.0)))
        if kb is not None:
            kb_fps, arr = kb
            f_idx = max(0, min(arr.shape[0] - 1, int(round(t * kb_fps))))
            for b_i in range(arr.shape[1]):
                bx, by, bvx, bvy = float(arr[f_idx, b_i, 0]), float(arr[f_idx, b_i, 1]), float(arr[f_idx, b_i, 2]), float(arr[f_idx, b_i, 3])
                tile_batch.append(
                    _make_circle_prim(
                        canvas, bx, by, rad_anc, ent.fill_lin, ent.opacity,
                        vx_px=canvas.anc_len_to_px(bvx / max(1, canvas.fps)),
                        vy_px=-canvas.anc_len_to_px(bvy / max(1, canvas.fps)),
                    )
                )
        elif ent.id in graph.physics_pools:
            state = graph.physics_pools[ent.id].state_at(t)
            for b_i in range(state.shape[0]):
                bx, by, bvx, bvy = float(state[b_i, 0]), float(state[b_i, 1]), float(state[b_i, 2]), float(state[b_i, 3])
                tile_batch.append(
                    _make_circle_prim(
                        canvas, bx, by, rad_anc, ent.fill_lin, ent.opacity,
                        vx_px=canvas.anc_len_to_px(bvx / max(1, canvas.fps)),
                        vy_px=-canvas.anc_len_to_px(bvy / max(1, canvas.fps)),
                    )
                )

    elif ent.kind == "chart.bar":
        _flush_tile_prims(fb, tile_batch)
        data_ref = str(ent.props.get("data", "")).lstrip("#")
        table = graph.data_tables.get(data_ref)
        if table is None:
            return
        x_col = str(ent.props.get("x", table.columns[0]))
        y_col = str(ent.props.get("y", table.columns[1] if len(table.columns) > 1 else table.columns[0]))
        reveal = max(0.0, min(1.0, float(ent.props.get("reveal", 1.0))))
        labels = [str(row.get(x_col, "")) for row in table.rows]
        values = [float(row.get(y_col, 0.0)) for row in table.rows]
        layout = layout_bar_chart(
            labels, values, cx_anc, cy_anc,
            ent.box_w * ent.scale_x, ent.box_h * ent.scale_y,
            canvas, reveal=reveal,
        )
        axis_col = parse_color(str(ent.props.get("axis_color", "#94A3B8")))
        grid_col = parse_color(str(ent.props.get("grid_color", "#334155")))
        bar_to = parse_color(str(ent.props["grad_to"])) if "grad_to" in ent.props else None
        text_col = parse_color(str(ent.props.get("label_color", "#F8FAFC")))
        span_v = max(1e-6, layout.axis_max - layout.axis_min)
        for tv in layout.ticks:
            frac = (tv - layout.axis_min) / span_v
            if layout.orientation == "vertical":
                y_anc = layout.plot_bottom + frac * (layout.plot_top - layout.plot_bottom)
                p0 = canvas.anc_to_px(layout.plot_left, y_anc)
                p1 = canvas.anc_to_px(layout.plot_right, y_anc)
            else:
                x_anc = layout.plot_left + frac * (layout.plot_right - layout.plot_left)
                p0 = canvas.anc_to_px(x_anc, layout.plot_bottom)
                p1 = canvas.anc_to_px(x_anc, layout.plot_top)
            tile_batch.append(_make_line_prim(p0[0], p0[1], p1[0], p1[1], 1.5, grid_col, ent.opacity * 0.65))
        for b in layout.bars:
            if b.w > 0.5 and b.h > 0.5:
                tile_batch.append(
                    _make_rect_prim(canvas, b.x, b.y, b.w, b.h, 8.0, ent.fill_lin, ent.opacity, grad_to_lin=bar_to)
                )
        _flush_tile_prims(fb, tile_batch)
        lbl_px = max(12, int(round(canvas.anc_len_to_px(layout.label_size_anc))))
        for tv in layout.ticks:
            frac = (tv - layout.axis_min) / span_v
            if layout.orientation == "vertical":
                y_anc = layout.plot_bottom + frac * (layout.plot_top - layout.plot_bottom)
                lx, ly = canvas.anc_to_px(layout.plot_left - 18.0, y_anc)
                tmask = _render_text_u8(f"{tv:,.0f}", "mono", lbl_px)
                _blend_mask_linear(fb, tmask, int(round(lx - tmask.shape[1])), int(round(ly - tmask.shape[0] * 0.5)), axis_col, ent.opacity)
        for b in layout.bars:
            lx_px, ly_px = canvas.anc_to_px(b.label_x, b.label_y)
            cmask = _render_text_u8(b.label, "sans-bold", lbl_px)
            if b.horizontal:
                _blend_mask_linear(fb, cmask, int(round(lx_px - cmask.shape[1])), int(round(ly_px - cmask.shape[0] * 0.5)), text_col, ent.opacity)
            else:
                _blend_mask_linear(fb, cmask, int(round(lx_px - cmask.shape[1] * 0.5)), int(round(ly_px - cmask.shape[0] * 0.5)), text_col, ent.opacity)
            vx_px2, vy_px2 = canvas.anc_to_px(b.value_x, b.value_y)
            vmask = _render_text_u8(f"{b.value:,.0f}", "mono-bold", lbl_px)
            _blend_mask_linear(fb, vmask, int(round(vx_px2 - vmask.shape[1] * 0.5)), int(round(vy_px2 - vmask.shape[0] * 0.5)), text_col, ent.opacity * reveal)

    elif ent.kind == "chart.line":
        _flush_tile_prims(fb, tile_batch)
        data_ref = str(ent.props.get("data", "")).lstrip("#")
        table = graph.data_tables.get(data_ref)
        if table is None:
            return
        x_col = str(ent.props.get("x", table.columns[0]))
        y_col = str(ent.props.get("y", table.columns[1] if len(table.columns) > 1 else table.columns[0]))
        progress = max(0.0, min(1.0, float(ent.props.get("reveal", ent.props.get("trim.end", 1.0)))))
        x_labels = [str(row.get(x_col, "")) for row in table.rows]
        y_vals = [float(row.get(y_col, 0.0)) for row in table.rows]
        layout = compute_line_chart_layout(
            {y_col: y_vals}, x_labels=x_labels, center_x=cx_anc, center_y=cy_anc,
            box_w=ent.box_w * ent.scale_x, box_h=ent.box_h * ent.scale_y,
            canvas=canvas, progress=progress, smooth=bool(ent.props.get("smooth", True)),
            include_area=bool(ent.props.get("area", True)),
        )
        grid_col = parse_color(str(ent.props.get("grid_color", "#334155")))
        axis_col = parse_color(str(ent.props.get("axis_color", "#94A3B8")))
        sw_px = max(2.0, canvas.anc_len_to_px(float(ent.props.get("stroke_w", 4.0))))
        for tv, y_anc in layout.y_tick_positions:
            p0 = canvas.anc_to_px(layout.plot_left, y_anc)
            p1 = canvas.anc_to_px(layout.plot_right, y_anc)
            tile_batch.append(_make_line_prim(p0[0], p0[1], p1[0], p1[1], 1.5, grid_col, ent.opacity * 0.55))
        _flush_tile_prims(fb, tile_batch)
        for ser in layout.series:
            if ser.area_polygon and bool(ent.props.get("area", True)):
                area_px = [canvas.anc_to_px(px_a, py_a) for px_a, py_a in ser.area_polygon]
                _draw_polygon_analytic(fb, area_px, ent.fill_lin, ent.opacity * 0.22)
            pts_px = [canvas.anc_to_px(px_a, py_a) for px_a, py_a in ser.curve_points]
            for i in range(len(pts_px) - 1):
                tile_batch.append(_make_line_prim(pts_px[i][0], pts_px[i][1], pts_px[i + 1][0], pts_px[i + 1][1], sw_px, ent.fill_lin, ent.opacity))
            for mk in ser.markers:
                if mk.visible:
                    tile_batch.append(_make_circle_prim(canvas, mk.x, mk.y, 7.0, ent.fill_lin, ent.opacity))
        _flush_tile_prims(fb, tile_batch)
        lbl_px = max(12, int(round(canvas.anc_len_to_px(layout.label_size_anc))))
        for tv, y_anc in layout.y_tick_positions:
            lx, ly = canvas.anc_to_px(layout.plot_left - 16.0, y_anc)
            tmask = _render_text_u8(f"{tv:,.0f}", "mono", lbl_px)
            _blend_mask_linear(fb, tmask, int(round(lx - tmask.shape[1])), int(round(ly - tmask.shape[0] * 0.5)), axis_col, ent.opacity)
        for xl, x_anc in layout.x_tick_positions:
            lx, ly = canvas.anc_to_px(x_anc, layout.plot_bottom - 26.0)
            tmask = _render_text_u8(str(xl), "sans-bold", lbl_px)
            _blend_mask_linear(fb, tmask, int(round(lx - tmask.shape[1] * 0.5)), int(round(ly - tmask.shape[0] * 0.5)), axis_col, ent.opacity)

    elif ent.kind == "chart.pie":
        _flush_tile_prims(fb, tile_batch)
        data_ref = str(ent.props.get("data", "")).lstrip("#")
        table = graph.data_tables.get(data_ref)
        if table is None:
            return
        lbl_col = str(ent.props.get("x", table.columns[0]))
        val_col = str(ent.props.get("y", table.columns[1] if len(table.columns) > 1 else table.columns[0]))
        progress = max(0.0, min(1.0, float(ent.props.get("reveal", 1.0))))
        inner_r = float(ent.props.get("inner_ratio", 0.45))
        rad_anc = float(ent.props.get("r", min(ent.box_w, ent.box_h) * 0.45)) * min(ent.scale_x, ent.scale_y)
        pie_labels = [str(row.get(lbl_col, "")) for row in table.rows]
        pie_vals = [float(row.get(val_col, 0.0)) for row in table.rows]
        layout = compute_pie_chart_layout(
            pie_labels, pie_vals, center_x=cx_anc, center_y=cy_anc,
            outer_radius=rad_anc, inner_ratio=inner_r, progress=progress,
        )
        palette = ["#38BDF8", "#818CF8", "#34D399", "#FBBF24", "#F472B6", "#FB7185"]
        text_col = parse_color(str(ent.props.get("label_color", "#F8FAFC")))
        leader_col = parse_color(str(ent.props.get("axis_color", "#94A3B8")))
        for idx_w, w_geom in enumerate(layout.wedges):
            if abs(w_geom.sweep_angle_deg) <= 1e-3 or len(w_geom.polygon_points) < 3:
                continue
            col = parse_color(palette[idx_w % len(palette)])
            poly_px = [canvas.anc_to_px(px_a, py_a) for px_a, py_a in w_geom.polygon_points]
            _draw_polygon_analytic(fb, poly_px, col, ent.opacity)
            p_anc = canvas.anc_to_px(w_geom.anchor_x, w_geom.anchor_y)
            p_elb = canvas.anc_to_px(w_geom.elbow_x, w_geom.elbow_y)
            p_lbl = canvas.anc_to_px(w_geom.label_x, w_geom.label_y)
            tile_batch.append(_make_line_prim(p_anc[0], p_anc[1], p_elb[0], p_elb[1], 1.5, leader_col, ent.opacity * 0.75))
            tile_batch.append(_make_line_prim(p_elb[0], p_elb[1], p_lbl[0], p_lbl[1], 1.5, leader_col, ent.opacity * 0.75))
        _flush_tile_prims(fb, tile_batch)
        lbl_px = max(12, int(round(canvas.anc_len_to_px(layout.label_size_anc))))
        for w_geom in layout.wedges:
            if abs(w_geom.sweep_angle_deg) <= 1e-3:
                continue
            lx, ly = canvas.anc_to_px(w_geom.label_x, w_geom.label_y)
            tmask = _render_text_u8(f"{w_geom.label} {w_geom.percentage_text}", "sans-bold", lbl_px)
            if w_geom.align == "left":
                _blend_mask_linear(fb, tmask, int(round(lx + 4)), int(round(ly - tmask.shape[0] * 0.5)), text_col, ent.opacity)
            else:
                _blend_mask_linear(fb, tmask, int(round(lx - tmask.shape[1] - 4)), int(round(ly - tmask.shape[0] * 0.5)), text_col, ent.opacity)

    elif ent.kind == "chart.race":
        _flush_tile_prims(fb, tile_batch)
        data_ref = str(ent.props.get("data", "")).lstrip("#")
        table = graph.data_tables.get(data_ref)
        if table is None or not table.rows:
            return
        cols = table.columns
        time_col = str(ent.props.get("time_col", cols[0]))
        lbl_col = str(ent.props.get("x", cols[1] if len(cols) > 1 else cols[0]))
        val_col = str(ent.props.get("y", cols[2] if len(cols) > 2 else cols[-1]))
        snap_map: Dict[float, Dict[str, float]] = {}
        for row in table.rows:
            try:
                t_val = float(row.get(time_col, 0.0))
                lbl = str(row.get(lbl_col, ""))
                val = float(row.get(val_col, 0.0))
                snap_map.setdefault(t_val, {})[lbl] = val
            except (TypeError, ValueError):
                continue
        if not snap_map:
            return
        snapshots = sorted(snap_map.items(), key=lambda kv: kv[0])
        # Map progress/t or scene time onto snapshot time span
        t_min_s, t_max_s = snapshots[0][0], snapshots[-1][0]
        if "t" in ent.props and float(ent.props.get("t", 0.0)) > 0.0:
            race_time = t_min_s + max(0.0, min(1.0, float(ent.props["t"]))) * (t_max_s - t_min_s)
        elif "reveal" in ent.props and float(ent.props.get("reveal", 1.0)) < 1.0:
            race_time = t_min_s + max(0.0, min(1.0, float(ent.props["reveal"]))) * (t_max_s - t_min_s)
        else:
            dur = max(1e-4, graph.program.duration)
            race_time = t_min_s + max(0.0, min(1.0, t / dur)) * (t_max_s - t_min_s)
        top_k = max(1, int(ent.props.get("top_k", 6)))
        race_frame = compute_bar_race_frame(
            snapshots,
            time=race_time,
            center_x=cx_anc,
            center_y=cy_anc,
            box_w=ent.box_w * ent.scale_x,
            box_h=ent.box_h * ent.scale_y,
            canvas=canvas,
            top_k=top_k,
        )
        palette = ["#38BDF8", "#818CF8", "#34D399", "#FBBF24", "#F472B6", "#FB7185", "#2DD4BF", "#A78BFA"]
        grid_col = parse_color(str(ent.props.get("grid_color", "#334155")))
        text_col = parse_color(str(ent.props.get("label_color", "#F8FAFC")))
        span_v = max(1e-6, race_frame.axis_max - race_frame.axis_min)
        for tv in race_frame.ticks:
            frac = (tv - race_frame.axis_min) / span_v
            x_anc = race_frame.plot_left + frac * (race_frame.plot_right - race_frame.plot_left)
            p0 = canvas.anc_to_px(x_anc, race_frame.plot_bottom)
            p1 = canvas.anc_to_px(x_anc, race_frame.plot_top)
            tile_batch.append(_make_line_prim(p0[0], p0[1], p1[0], p1[1], 1.5, grid_col, ent.opacity * 0.55))
        for idx_b, rb in enumerate(race_frame.bars):
            if rb.w > 0.5 and rb.h > 0.5 and rb.opacity > 1e-3:
                col_idx = abs(hash(rb.label)) % len(palette)
                col = parse_color(palette[col_idx])
                tile_batch.append(
                    _make_rect_prim(canvas, rb.x, rb.y, rb.w, rb.h, 8.0, col, ent.opacity * rb.opacity)
                )
        _flush_tile_prims(fb, tile_batch)
        lbl_px = max(12, int(round(canvas.anc_len_to_px(race_frame.label_size_anc))))
        for rb in race_frame.bars:
            if rb.opacity <= 1e-3:
                continue
            lx_px, ly_px = canvas.anc_to_px(rb.label_x, rb.label_y)
            cmask = _render_text_u8(rb.label, "sans-bold", lbl_px)
            _blend_mask_linear(fb, cmask, int(round(lx_px - cmask.shape[1])), int(round(ly_px - cmask.shape[0] * 0.5)), text_col, ent.opacity * rb.opacity)
            vx_px2, vy_px2 = canvas.anc_to_px(rb.value_x, rb.value_y)
            vmask = _render_text_u8(f"{rb.value:,.0f}", "mono-bold", lbl_px)
            _blend_mask_linear(fb, vmask, int(round(vx_px2)), int(round(vy_px2 - vmask.shape[0] * 0.5)), text_col, ent.opacity * rb.opacity)

    elif ent.kind == "group" or ent.kind == "inst":
        _flush_tile_prims(fb, tile_batch)
        target_ent = entity_map.get(str(ent.props.get("of", "")).lstrip("#")) if ent.kind == "inst" else ent
        if target_ent is None:
            return
        members_raw = str(target_ent.props.get("members", ""))
        member_ids = [m.strip().lstrip("#") for m in members_raw.split(",") if m.strip()]
        if not member_ids:
            return
        # Flat pre-composition render-to-texture with optional inst fill override
        override_fill = (
            ent.kind == "inst" and ("fill" in ent.props or "color" in ent.props)
        )
        sub_fb = np.zeros_like(fb)
        sub_batch: List[KineTilePrim] = []
        for mid in member_ids:
            m_ent = entity_map.get(mid)
            if m_ent is not None:
                if override_fill:
                    m_ent = EvaluatedEntity(
                        id=m_ent.id, kind=m_ent.kind, z=m_ent.z,
                        pos_x=m_ent.pos_x, pos_y=m_ent.pos_y, pos_z=m_ent.pos_z,
                        vel_x=m_ent.vel_x, vel_y=m_ent.vel_y,
                        box_w=m_ent.box_w, box_h=m_ent.box_h,
                        scale_x=m_ent.scale_x, scale_y=m_ent.scale_y,
                        rot_deg=m_ent.rot_deg, opacity=m_ent.opacity,
                        fill_lin=ent.fill_lin, props=dict(m_ent.props),
                        rot_x=m_ent.rot_x, rot_y=m_ent.rot_y,
                        piv_x=m_ent.piv_x, piv_y=m_ent.piv_y,
                        stagger_tracks=m_ent.stagger_tracks,
                    )
                _render_single_entity(sub_fb, graph, canvas, m_ent, t, sub_batch, entity_map, audio_track, cam=None)
        _flush_tile_prims(sub_fb, sub_batch)
        has_affine = (
            abs(ent.scale_x - 1.0) > 1e-4
            or abs(ent.scale_y - 1.0) > 1e-4
            or abs(ent.rot_deg) > 1e-3
        )
        if has_affine:
            piv_px_x, piv_px_y = canvas.anc_to_px(ent.piv_x, ent.piv_y)
            tx_px = canvas.anc_len_to_px(ent.pos_x)
            ty_px = -canvas.anc_len_to_px(ent.pos_y)
            sub_fb = _warp_affine_rgba32f(
                sub_fb, piv_px_x, piv_px_y, tx_px, ty_px, ent.scale_x, ent.scale_y, ent.rot_deg
            )
            if math.hypot(vx_px, vy_px) >= 1.5 and _C_LIB is not None:
                sub_fb = _apply_layer_motion_blur(sub_fb, vx_px, vy_px)
            _blend_rgba_linear(fb, sub_fb, 0, 0, ent.opacity)
        else:
            dx_px = int(round(canvas.anc_len_to_px(ent.pos_x)))
            dy_px = int(round(-canvas.anc_len_to_px(ent.pos_y)))
            if math.hypot(vx_px, vy_px) >= 1.5 and _C_LIB is not None:
                sub_fb = _apply_layer_motion_blur(sub_fb, vx_px, vy_px)
            _blend_rgba_linear(fb, sub_fb, dx_px, dy_px, ent.opacity)

    elif ent.kind in ("img", "image"):
        _flush_tile_prims(fb, tile_batch)
        from .dag import resolve_jailed_path

        raw_src = str(ent.props.get("src", "")).strip()
        if not raw_src:
            return
        if raw_src.startswith("file://"):
            raw_src = raw_src[7:]
        img_p = Path(raw_src)
        if not img_p.is_absolute():
            img_p = resolve_jailed_path(raw_src, graph.base_dir)
        if not img_p.exists():
            return

        fit_mode = str(ent.props.get("fit", "contain")).strip().lower()
        if fit_mode not in ("contain", "cover", "fill"):
            fit_mode = "contain"
        total_w_anc = max(1.0, ent.box_w * abs(ent.scale_x))
        total_h_anc = max(1.0, ent.box_h * abs(ent.scale_y))
        dst_w_px = canvas.anc_len_to_px(total_w_anc)
        dst_h_px = canvas.anc_len_to_px(total_h_anc)
        rad_px = canvas.anc_len_to_px(float(ent.props.get("r", ent.props.get("radius", 0.0))))
        bw_px = int(round(canvas.anc_len_to_px(float(ent.props.get("stroke_w", ent.props.get("border_w", 0.0))))))
        b_col_raw = ent.props.get("stroke", ent.props.get("border", None))
        b_rgba = None
        if b_col_raw and bw_px > 0:
            r_c, g_c, b_c, a_c = parse_color(str(b_col_raw))
            b_rgba = (
                int(round(max(0.0, min(1.0, r_c)) * 255)),
                int(round(max(0.0, min(1.0, g_c)) * 255)),
                int(round(max(0.0, min(1.0, b_c)) * 255)),
                int(round(max(0.0, min(1.0, a_c)) * 255)),
            )

        sprite = _load_native_img_sprite_linear(
            img_path=img_p,
            dst_w_px=max(2, int(round(dst_w_px))),
            dst_h_px=max(2, int(round(dst_h_px))),
            fit=fit_mode,
            radius_px=rad_px,
            border_rgba=b_rgba,
            border_w_px=bw_px,
        )
        cx_px, cy_px = canvas.anc_to_px(cx_anc, cy_anc)
        rev = float(ent.props.get("reveal", 1.0))
        _blit_sprite_affine_rgba32f(
            fb,
            sprite,
            cx_px=cx_px,
            cy_px=cy_px,
            dst_w_px=dst_w_px,
            dst_h_px=dst_h_px,
            rot_deg=ent.rot_deg,
            opacity=ent.opacity,
            vx_px=vx_px,
            vy_px=vy_px,
            reveal=rev,
        )

    elif ent.kind == "html":
        _flush_tile_prims(fb, tile_batch)
        from .html_elements import render_html_sprite_linear, substitute_html_vars
        from .dag import resolve_jailed_path

        raw_html = ""
        tpl_ref = str(ent.props.get("template", ent.props.get("tpl", ""))).strip().lstrip("#")
        if tpl_ref and tpl_ref in graph.program.html_templates:
            raw_html = graph.program.html_templates[tpl_ref]
        elif "src" in ent.props and ent.props["src"]:
            p = resolve_jailed_path(str(ent.props["src"]), graph.base_dir)
            if p.exists():
                raw_html = p.read_text(encoding="utf-8")
        elif "html" in ent.props and ent.props["html"]:
            raw_html = str(ent.props["html"])
        if not raw_html:
            return

        raw_txt_flag = ent.props.get("raw_txt") in (True, "true", "True", 1)
        body_html = substitute_html_vars(raw_html, ent.props, raw_txt=raw_txt_flag)
        local_css = substitute_html_vars(str(ent.props.get("css", "")), ent.props, raw_txt=True)
        pad_anc = float(ent.props.get("pad", 0.0))
        oversample = float(ent.props.get("oversample", 1.5))
        px_per_anc = canvas.height / 1000.0
        cache_dir = (graph.base_dir / ".kine_html_cache") if graph.base_dir is not None else None

        eff_scale = max(1.0, abs(ent.scale_x), abs(ent.scale_y))
        sprite = render_html_sprite_linear(
            body_html=body_html,
            box_w_anc=ent.box_w,
            box_h_anc=ent.box_h,
            px_per_anc=px_per_anc,
            global_css=graph.program.html_css,
            local_css=local_css,
            pad_anc=pad_anc,
            oversample=oversample,
            cache_dir=cache_dir,
            effective_scale=eff_scale,
        )
        cx_px, cy_px = canvas.anc_to_px(cx_anc, cy_anc)
        total_w_anc = (ent.box_w + 2.0 * pad_anc) * abs(ent.scale_x)
        total_h_anc = (ent.box_h + 2.0 * pad_anc) * abs(ent.scale_y)
        dst_w_px = canvas.anc_len_to_px(total_w_anc)
        dst_h_px = canvas.anc_len_to_px(total_h_anc)
        rev = float(ent.props.get("reveal", 1.0))
        _blit_sprite_affine_rgba32f(
            fb,
            sprite,
            cx_px=cx_px,
            cy_px=cy_px,
            dst_w_px=dst_w_px,
            dst_h_px=dst_h_px,
            rot_deg=ent.rot_deg,
            opacity=ent.opacity,
            vx_px=vx_px,
            vy_px=vy_px,
            reveal=rev,
        )

    elif ent.kind == "comp":
        _flush_tile_prims(fb, tile_batch)
        comp_id = str(ent.props.get("src", ent.props.get("comp", ""))).strip().lstrip("#")
        if not comp_id or comp_id not in graph.chunks:
            return
        comp_chunk = graph.chunks[comp_id]
        comp_dur = max(1e-4, comp_chunk.duration)
        if "time_remap" in ent.props:
            t_comp = float(ent.props["time_remap"])
        else:
            start_off = float(ent.props.get("start", 0.0))
            speed = float(ent.props.get("speed", 1.0))
            t_comp = (t - start_off) * speed
        loop_m = str(ent.props.get("loop", "")).strip().lower()
        if loop_m == "cycle" and comp_dur > 1e-4:
            t_comp = t_comp % comp_dur
        elif loop_m == "pingpong" and comp_dur > 1e-4:
            cy = int(math.floor(t_comp / comp_dur))
            rem = t_comp - cy * comp_dur
            t_comp = (comp_dur - rem) if (cy % 2 == 1) else rem
        t_comp = max(0.0, min(comp_dur, t_comp))
        scale_comp = canvas.height / max(1.0, float(graph.canvas.height))
        sub_fb = _render_scene_linear(graph, comp_id, t_comp, scale=scale_comp, audio_track=audio_track, is_comp=True)
        has_affine = (
            abs(ent.scale_x - 1.0) > 1e-4
            or abs(ent.scale_y - 1.0) > 1e-4
            or abs(ent.rot_deg) > 1e-3
        )
        if has_affine:
            piv_px_x, piv_px_y = canvas.anc_to_px(ent.piv_x, ent.piv_y)
            tx_px = canvas.anc_len_to_px(ent.pos_x)
            ty_px = -canvas.anc_len_to_px(ent.pos_y)
            sub_fb = _warp_affine_rgba32f(
                sub_fb, piv_px_x, piv_px_y, tx_px, ty_px, ent.scale_x, ent.scale_y, ent.rot_deg
            )
            if math.hypot(vx_px, vy_px) >= 1.5 and _C_LIB is not None:
                sub_fb = _apply_layer_motion_blur(sub_fb, vx_px, vy_px)
            _blend_rgba_linear(fb, sub_fb, 0, 0, ent.opacity)
        else:
            dx_px = int(round(canvas.anc_len_to_px(ent.pos_x)))
            dy_px = int(round(-canvas.anc_len_to_px(ent.pos_y)))
            if math.hypot(vx_px, vy_px) >= 1.5 and _C_LIB is not None:
                sub_fb = _apply_layer_motion_blur(sub_fb, vx_px, vy_px)
            _blend_rgba_linear(fb, sub_fb, dx_px, dy_px, ent.opacity)

    elif ent.kind == "fx.blur":
        _flush_tile_prims(fb, tile_batch)
        raw_sigma = float(ent.props.get("sigma", 6.0)) * (canvas.height / 1080.0)
        peak_luma = float(np.max(fb[..., :3])) if fb.size > 0 else 1.0
        _ = energy_aware_blur_radius(raw_sigma, l_max=max(1.0, peak_luma)) if ent.props.get("energy_aware", True) else 0
        sigma = raw_sigma
        if _C_LIB is not None and sigma > 0.15:
            _C_LIB.kine_blur_4tier_f32(fb.ctypes.data, int(fb.shape[1]), int(fb.shape[0]), float(sigma))
        else:
            fb[...] = apply_fx_blur(fb, sigma=sigma)

    elif ent.kind == "fx.glow":
        _flush_tile_prims(fb, tile_batch)
        thr = float(ent.props.get("threshold", 0.65))
        inten = float(ent.props.get("intensity", 0.75))
        rad = float(ent.props.get("sigma", 12.0)) * (canvas.height / 1080.0)
        agx = 1 if bool(ent.props.get("agx", True)) else 0
        if _C_LIB is not None:
            _C_LIB.kine_dual_kawase_bloom_agx_f32(
                fb.ctypes.data, int(fb.shape[1]), int(fb.shape[0]), float(thr), float(inten), float(rad), agx
            )
        else:
            fb[...] = apply_fx_glow(fb, threshold=thr, sigma=rad, intensity=inten)

    elif ent.kind == "fx.vignette":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_vignette(fb, strength=float(ent.props.get("strength", 0.35)), radius=float(ent.props.get("radius", 0.75)))

    elif ent.kind == "fx.chroma":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_chroma_aberration(fb, shift_px=float(ent.props.get("shift", 3.0)) * (canvas.height / 1080.0))

    elif ent.kind == "fx.grade":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_grade_oklch(
            fb,
            exposure=float(ent.props.get("exposure", 1.0)),
            contrast=float(ent.props.get("contrast", 1.0)),
            saturation=float(ent.props.get("saturation", ent.props.get("sat", 1.0))),
            hue_shift_deg=float(ent.props.get("hue_shift_deg", ent.props.get("hue", 0.0))),
        )

    elif ent.kind in ("fx.exposure", "fx.exposure_flash"):
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_exposure_flash(
            fb,
            exposure_ev=float(ent.props.get("ev", ent.props.get("exposure", 0.0))),
            shoulder=float(ent.props.get("shoulder", 1.0)),
        )

    elif ent.kind == "fx.softglow":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_softglow(
            fb,
            threshold=float(ent.props.get("threshold", 0.55)),
            sigma=float(ent.props.get("sigma", 16.0)) * (canvas.height / 1080.0),
            intensity=float(ent.props.get("intensity", 0.65)),
        )

    elif ent.kind in ("fx.motionblur", "fx.motion_blur"):
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_directional_motion_blur(
            fb,
            vx_px=float(ent.props.get("vx", 0.0)) * (canvas.height / 1080.0),
            vy_px=float(ent.props.get("vy", 0.0)) * (canvas.height / 1080.0),
            tune=float(ent.props.get("tune", 1.0)),
            samples=int(ent.props.get("samples", 9)),
        )

    elif ent.kind == "fx.flip3":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_flip3_perspective(
            fb,
            tilt_x_deg=float(ent.props.get("tilt_x", ent.props.get("rx", 0.0))),
            tilt_y_deg=float(ent.props.get("tilt_y", ent.props.get("ry", 0.0))),
            fov_px=float(ent.props.get("fov", 1200.0)) * (canvas.height / 1080.0),
        )

    elif ent.kind == "fx.skew":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_skew(
            fb,
            skew_x_deg=float(ent.props.get("skew_x", ent.props.get("sx", 0.0))),
            skew_y_deg=float(ent.props.get("skew_y", ent.props.get("sy", 0.0))),
        )

    elif ent.kind in ("fx.dots", "fx.dots2"):
        _flush_tile_prims(fb, tile_batch)
        dots_fb = render_procedural_dots_field(
            int(fb.shape[1]),
            int(fb.shape[0]),
            spacing_px=float(ent.props.get("spacing", 48.0)) * (canvas.height / 1080.0),
            radius_px=float(ent.props.get("radius", 2.5)) * (canvas.height / 1080.0),
            phase_x=float(ent.props.get("phase_x", ent.props.get("phase", 0.0))),
            phase_y=float(ent.props.get("phase_y", 0.0)),
            color_lin=ent.fill_lin,
            opacity=ent.opacity,
        )
        _blend_rgba_linear(fb, dots_fb, 0, 0, 1.0)

    elif ent.kind in ("fx.grid", "fx.grid2"):
        _flush_tile_prims(fb, tile_batch)
        grid_fb = render_procedural_grid_field(
            int(fb.shape[1]),
            int(fb.shape[0]),
            spacing_px=float(ent.props.get("spacing", 64.0)) * (canvas.height / 1080.0),
            line_w=float(ent.props.get("line_w", 1.5)) * (canvas.height / 1080.0),
            phase_x=float(ent.props.get("phase_x", ent.props.get("phase", 0.0))),
            phase_y=float(ent.props.get("phase_y", 0.0)),
            color_lin=ent.fill_lin,
            opacity=ent.opacity,
        )
        _blend_rgba_linear(fb, grid_fb, 0, 0, 1.0)

    elif ent.kind in ("fx.expr", "fx.custom"):
        _flush_tile_prims(fb, tile_batch)
        expr = str(ent.props.get("expr", ent.props.get("code", "r")))
        prog_fx = compile_fx_expr(expr)
        roi = analyze_fx_roi(prog_fx)
        target_ref = str(ent.props.get("target", "")).lstrip("#")
        if target_ref and target_ref in entity_map and roi.tier in ("LOCAL_POINT", "LOCAL_BOUNDED") and not roi.requires_l2_barrier:
            tgt = entity_map[target_ref]
            tcx, tcy = canvas.anc_to_px(tgt.pos_x, tgt.pos_y)
            thw = canvas.anc_len_to_px(0.5 * tgt.box_w * tgt.scale_x) + 4
            thh = canvas.anc_len_to_px(0.5 * tgt.box_h * tgt.scale_y) + 4
            fh, fw, _ = fb.shape
            # Core target ROI (write-back region)
            rx0 = max(0, int(math.floor(tcx - thw)))
            ry0 = max(0, int(math.floor(tcy - thh)))
            rx1 = min(fw, int(math.ceil(tcx + thw)))
            ry1 = min(fh, int(math.ceil(tcy + thh)))
            # Halo-padded read region for LOCAL_BOUNDED gather shaders
            hx0 = max(0, rx0 - int(roi.pad_x))
            hy0 = max(0, ry0 - int(roi.pad_y))
            hx1 = min(fw, rx1 + int(roi.pad_x))
            hy1 = min(fh, ry1 + int(roi.pad_y))
            if rx1 > rx0 and ry1 > ry0 and hx1 > hx0 and hy1 > hy0:
                sub_in = np.ascontiguousarray(fb[hy0:hy1, hx0:hx1], dtype=np.float32)
                fx_out = run_fx_program(prog_fx, sub_in, t=t)
                iy0, iy1 = ry0 - hy0, ry1 - hy0
                ix0, ix1 = rx0 - hx0, rx1 - hx0
                if fx_out.ndim == 2:
                    crop = fx_out[iy0:iy1, ix0:ix1]
                    fb[ry0:ry1, rx0:rx1, 0] = crop
                    fb[ry0:ry1, rx0:rx1, 1] = crop
                    fb[ry0:ry1, rx0:rx1, 2] = crop
                else:
                    fb[ry0:ry1, rx0:rx1] = fx_out[iy0:iy1, ix0:ix1]
        else:
            fx_out = run_fx_program(prog_fx, fb, t=t)
            if fx_out.ndim == 2:
                fb[..., 0] = fx_out
                fb[..., 1] = fx_out
                fb[..., 2] = fx_out
            else:
                fb[...] = fx_out

    elif ent.kind == "fx.tiles":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_tiles(
            fb,
            crop=float(ent.props.get("crop", 1.0)),
            mirror=bool(ent.props.get("mirror", True)),
            offset_x=float(ent.props.get("offset_x", 0.0)),
            offset_y=float(ent.props.get("offset_y", 0.0)),
            angle_deg=float(ent.props.get("angle", 0.0)),
        )

    elif ent.kind == "fx.tileshift":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_tileshift(
            fb,
            count=int(float(ent.props.get("count", 8))),
            strength=float(ent.props.get("strength", 0.08)),
            seed=int(float(ent.props.get("seed", 1337))),
            phase=float(ent.props.get("phase", t)),
        )

    elif ent.kind == "fx.lightsweep":
        _flush_tile_prims(fb, tile_batch)
        col_lin = ent.fill_lin[:3] if "fill" in ent.props else (1.0, 0.98, 0.92)
        fb[...] = apply_fx_lightsweep(
            fb,
            progress=float(ent.props.get("progress", 0.5)),
            angle_deg=float(ent.props.get("angle", 35.0)),
            width_frac=float(ent.props.get("width", 0.18)),
            intensity=float(ent.props.get("intensity", 0.85)),
            color_lin=col_lin,
        )

    elif ent.kind == "fx.rastertransform":
        _flush_tile_prims(fb, tile_batch)
        sc_px = canvas.height / 1080.0
        fb[...] = apply_fx_rastertransform(
            fb,
            scale=float(ent.props.get("scale", 1.0)),
            angle_deg=float(ent.props.get("angle", 0.0)),
            offset_x_px=float(ent.props.get("offset_x", 0.0)) * sc_px,
            offset_y_px=float(ent.props.get("offset_y", 0.0)) * sc_px,
            alpha=float(ent.props.get("alpha", 1.0)),
            fill_orig=bool(ent.props.get("fill_orig", False)),
            mask_to_layer=bool(ent.props.get("mask", False)),
        )

    elif ent.kind == "fx.stretchaxis":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_stretchaxis(
            fb,
            scale=float(ent.props.get("scale", 1.35)),
            angle_deg=float(ent.props.get("angle", 0.0)),
            mask_to_layer=bool(ent.props.get("mask", False)),
        )

    elif ent.kind == "fx.offset":
        _flush_tile_prims(fb, tile_batch)
        sc_px = canvas.height / 1080.0
        fb[...] = apply_fx_offset(
            fb,
            offset_x_px=float(ent.props.get("offset_x", ent.props.get("x", 0.0))) * sc_px,
            offset_y_px=float(ent.props.get("offset_y", ent.props.get("y", 0.0))) * sc_px,
            seam_feather=float(ent.props.get("seam_feather", 0.0)),
        )

    elif ent.kind == "fx.radialblur":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_radialblur(
            fb,
            strength=float(ent.props.get("strength", 0.12)),
            cx_norm=float(ent.props.get("cx", 0.5)),
            cy_norm=float(ent.props.get("cy", 0.5)),
            samples=int(float(ent.props.get("samples", 12))),
        )

    elif ent.kind == "fx.chromaticzoomblur":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_chromaticzoomblur(
            fb,
            strength=float(ent.props.get("strength", 0.14)),
            chroma_split=float(ent.props.get("chroma", 0.35)),
            cx_norm=float(ent.props.get("cx", 0.5)),
            cy_norm=float(ent.props.get("cy", 0.5)),
            samples=int(float(ent.props.get("samples", 12))),
        )

    elif ent.kind == "fx.spinblur":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_spinblur(
            fb,
            angle_deg=float(ent.props.get("angle", 12.0)),
            cx_norm=float(ent.props.get("cx", 0.5)),
            cy_norm=float(ent.props.get("cy", 0.5)),
            samples=int(float(ent.props.get("samples", 12))),
        )

    elif ent.kind == "fx.zoomstreaks":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_zoomstreaks(
            fb,
            strength=float(ent.props.get("strength", 0.22)),
            threshold=float(ent.props.get("threshold", 0.45)),
            cx_norm=float(ent.props.get("cx", 0.5)),
            cy_norm=float(ent.props.get("cy", 0.5)),
            samples=int(float(ent.props.get("samples", 14))),
        )

    elif ent.kind == "fx.wavewarp":
        _flush_tile_prims(fb, tile_batch)
        sc_px = canvas.height / 1080.0
        fb[...] = apply_fx_wavewarp(
            fb,
            phase=float(ent.props.get("phase", t * 2.0)),
            angle_deg=float(ent.props.get("angle", 0.0)),
            spacing_px=float(ent.props.get("spacing", 48.0)) * sc_px,
            magnitude_px=float(ent.props.get("magnitude", 12.0)) * sc_px,
        )

    elif ent.kind == "fx.bulge":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_bulge(
            fb,
            strength=float(ent.props.get("strength", 0.35)),
            radius_frac=float(ent.props.get("radius", 0.45)),
            cx_norm=float(ent.props.get("cx", 0.5)),
            cy_norm=float(ent.props.get("cy", 0.5)),
        )

    elif ent.kind == "fx.wipe":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_wipe(
            fb,
            start=float(ent.props.get("start", 0.0)),
            end=float(ent.props.get("end", 1.0)),
            angle_deg=float(ent.props.get("angle", 0.0)),
            feather=float(ent.props.get("feather", 0.04)),
        )

    elif ent.kind == "fx.radialwipe":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_radialwipe(
            fb,
            progress=float(ent.props.get("progress", 0.5)),
            start_angle_deg=float(ent.props.get("start_angle", 0.0)),
            feather_deg=float(ent.props.get("feather", 4.0)),
        )

    elif ent.kind == "fx.fourcolor":
        _flush_tile_prims(fb, tile_batch)
        c1 = parse_color(str(ent.props.get("c1", "#ff3b6b")))
        c2 = parse_color(str(ent.props.get("c2", "#3b82f6")))
        c3 = parse_color(str(ent.props.get("c3", "#10b981")))
        c4 = parse_color(str(ent.props.get("c4", "#f59e0b")))
        fb[...] = apply_fx_fourcolor(
            fb,
            c1=c1, c2=c2, c3=c3, c4=c4,
            blend_amt=float(ent.props.get("blend", 0.85)),
        )

    elif ent.kind == "fx.filmgrain":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_filmgrain(
            fb,
            amount=float(ent.props.get("amount", 0.06)),
            seed=int(float(ent.props.get("seed", int(t * 60)))),
            monochrome=bool(ent.props.get("monochrome", True)),
        )

    elif ent.kind == "fx.halftone":
        _flush_tile_prims(fb, tile_batch)
        sc_px = canvas.height / 1080.0
        fb[...] = apply_fx_halftone(
            fb,
            dot_size_px=float(ent.props.get("dot_size", 6.0)) * sc_px,
            angle_deg=float(ent.props.get("angle", 45.0)),
            contrast=float(ent.props.get("contrast", 1.2)),
        )

    elif ent.kind == "fx.rgbsplit":
        _flush_tile_prims(fb, tile_batch)
        sc_px = canvas.height / 1080.0
        fb[...] = apply_fx_rgbsplit(
            fb,
            offset_px=float(ent.props.get("offset", 6.0)) * sc_px,
            angle_deg=float(ent.props.get("angle", 0.0)),
        )

    elif ent.kind == "fx.deepglow":
        _flush_tile_prims(fb, tile_batch)
        sc_px = canvas.height / 1080.0
        tint_lin = parse_color(str(ent.props["tint"]))[:3] if "tint" in ent.props else (1.0, 1.0, 1.0)
        fb[...] = apply_fx_deepglow(
            fb,
            radius_px=float(ent.props.get("radius", 32.0)) * sc_px,
            exposure_ev=float(ent.props.get("exposure", 1.2)),
            falloff=float(ent.props.get("falloff", 0.65)),
            opacity=float(ent.props.get("opacity", ent.opacity)),
            original=float(ent.props.get("original", 1.0)),
            tint_lin=tint_lin,
            tint_amount=float(ent.props.get("tint_amount", 0.0 if "tint" not in ent.props else 0.5)),
        )

    elif ent.kind == "fx.turbulentdisplace":
        _flush_tile_prims(fb, tile_batch)
        sc_px = canvas.height / 1080.0
        fb[...] = apply_fx_turbulentdisplace(
            fb,
            amount_px=float(ent.props.get("amount", 18.0)) * sc_px,
            scale_px=float(ent.props.get("scale", 96.0)) * sc_px,
            evolution=float(ent.props.get("evolution", t * 0.5)),
            octaves=int(float(ent.props.get("octaves", 3))),
        )

    elif ent.kind == "fx.liquidglass":
        _flush_tile_prims(fb, tile_batch)
        sc_px = canvas.height / 1080.0
        fb[...] = apply_fx_liquidglass(
            fb,
            shape_mask_lin=fb,
            refraction_px=float(ent.props.get("refraction", 18.0)) * sc_px,
            frost_sigma=float(ent.props.get("frost", 4.0)) * sc_px,
            rim_intensity=float(ent.props.get("rim", 0.45)),
            chroma_px=float(ent.props.get("chroma", 2.0)) * sc_px,
        )

    elif ent.kind == "fx.smoothbevel":
        _flush_tile_prims(fb, tile_batch)
        sc_px = canvas.height / 1080.0
        fb[...] = apply_fx_smoothbevel(
            fb,
            depth_px=float(ent.props.get("depth", 6.0)) * sc_px,
            light_angle_deg=float(ent.props.get("angle", 45.0)),
            strength=float(ent.props.get("strength", 0.7)),
        )

    elif ent.kind == "fx.longshadow":
        _flush_tile_prims(fb, tile_batch)
        sc_px = canvas.height / 1080.0
        sh_col = parse_color(str(ent.props.get("color", "#000000")))[:3]
        fb[...] = apply_fx_longshadow(
            fb,
            length_px=float(ent.props.get("length", 64.0)) * sc_px,
            angle_deg=float(ent.props.get("angle", 135.0)),
            shadow_color_lin=sh_col,
            opacity=float(ent.props.get("opacity", 0.55)),
            steps=int(float(ent.props.get("steps", 24))),
        )

    elif ent.kind == "fx.edgeglow":
        _flush_tile_prims(fb, tile_batch)
        sc_px = canvas.height / 1080.0
        ec = parse_color(str(ent.props.get("color", "#38bdf8")))[:3]
        fb[...] = apply_fx_edgeglow(
            fb,
            threshold=float(ent.props.get("threshold", 0.12)),
            glow_sigma=float(ent.props.get("sigma", 6.0)) * sc_px,
            intensity=float(ent.props.get("intensity", 1.4)),
            edge_color_lin=ec,
            darken_bg=float(ent.props.get("darken", 0.35)),
        )

    elif ent.kind in (
        "fx.beatshake", "fx.beatflash", "fx.beatpulse", "fx.beatglow",
        "fx.beatzoom", "fx.beatchroma", "fx.beatrgb", "fx.beatblur", "fx.beatspin",
    ):
        _flush_tile_prims(fb, tile_batch)
        mode_name = ent.kind.split(".", 1)[1]
        beat_times = list(audio_track.beat_times) if (audio_track is not None and hasattr(audio_track, "beat_times") and len(audio_track.beat_times) > 0) else None
        fb[...] = apply_fx_beat_reactive(
            fb,
            mode=mode_name,
            t_sec=t,
            strength=float(ent.props.get("strength", 1.0)),
            beat_times=beat_times,
            bpm=float(ent.props.get("bpm", 120.0)),
            decay=float(ent.props.get("decay", 7.0)),
            offset=float(ent.props.get("offset", 0.0)),
        )

    elif ent.kind == "fx.rasterextrude":
        _flush_tile_prims(fb, tile_batch)
        sc_px = canvas.height / 1080.0
        side_col = parse_color(str(ent.props.get("side_color", "#1e293b")))[:3]
        fb[...] = apply_fx_rasterextrude(
            fb,
            depth_px=float(ent.props.get("depth", 24.0)) * sc_px,
            yaw_deg=float(ent.props.get("yaw", 22.0)),
            pitch_deg=float(ent.props.get("pitch", -14.0)),
            steps=int(float(ent.props.get("steps", 18))),
            side_color_lin=side_col,
        )

    elif ent.kind == "fx.pagecurl":
        _flush_tile_prims(fb, tile_batch)
        sc_px = canvas.height / 1080.0
        bt = parse_color(str(ent.props.get("back_tint", "#cbd5e1")))[:3]
        fb[...] = apply_fx_pagecurl(
            fb,
            progress=float(ent.props.get("progress", 0.35)),
            angle_deg=float(ent.props.get("angle", 45.0)),
            radius_px=float(ent.props.get("radius", 90.0)) * sc_px,
            back_tint_lin=bt,
        )

    elif ent.kind == "fx.puppetwarp":
        _flush_tile_prims(fb, tile_batch)
        raw_pins = ent.props.get("pins", [])
        pins_obj: List[PuppetPin] = []
        if isinstance(raw_pins, (list, tuple)):
            for rp in raw_pins:
                if isinstance(rp, PuppetPin):
                    pins_obj.append(rp)
                elif isinstance(rp, dict):
                    pins_obj.append(PuppetPin(
                        rest_x=float(rp.get("rx", rp.get("rest_x", 0.5))),
                        rest_y=float(rp.get("ry", rp.get("rest_y", 0.5))),
                        x=float(rp.get("x", rp.get("cx", 0.5))),
                        y=float(rp.get("y", rp.get("cy", 0.5))),
                        rotation_deg=float(rp.get("rot", rp.get("rotation_deg", 0.0))),
                        scale=float(rp.get("scale", 1.0)),
                    ))
        if pins_obj:
            fb[...] = apply_fx_puppet_warp(fb, pins=pins_obj, falloff=float(ent.props.get("falloff", 0.5)))

    # ── KINE v10.0 — Complete 21-Effect 3D CPU-SIMD FX ──
    elif ent.kind in (
        "fx.box3d", "fx.cube3d", "fx.hollowbox3d", "fx.cylinder3d",
        "fx.ellipsoid3d", "fx.spherize3d", "fx.torus3d", "fx.pyramid3d",
        "fx.octahedron3d", "fx.heart3d", "fx.hexprism3d", "fx.starprism3d",
        "fx.starpolyhedron3d", "fx.cross3d", "fx.ring3d", "fx.tunnel3d",
    ):
        _flush_tile_prims(fb, tile_batch)
        shape_name = ent.kind.split(".", 1)[1]
        fb[...] = apply_fx_3d_shape(
            fb,
            shape=shape_name,
            rot_x=float(ent.props.get("rx", ent.props.get("rot_x", 18.0))),
            rot_y=float(ent.props.get("ry", ent.props.get("rot_y", 28.0))),
            rot_z=float(ent.props.get("rz", ent.props.get("rot_z", 0.0))),
            p1=float(ent.props["p1"]) if "p1" in ent.props else None,
            p2=float(ent.props["p2"]) if "p2" in ent.props else None,
            p3=float(ent.props["p3"]) if "p3" in ent.props else None,
            cam_dist=float(ent.props.get("cam_dist", 2.35)),
            fov_scale=float(ent.props.get("fov_scale", 1.15)),
            ambient=float(ent.props.get("ambient", 0.25)),
            specular=float(ent.props.get("specular", 0.35)),
        )
    elif ent.kind == "fx.fracture3d":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_fracture3d(
            fb,
            progress=float(ent.props.get("progress", 0.35)),
            cols=int(float(ent.props.get("cols", 6))),
            rows=int(float(ent.props.get("rows", 4))),
            spread_px=float(ent.props.get("spread", 120.0)),
            z_depth=float(ent.props.get("z_depth", 0.6)),
            spin_deg=float(ent.props.get("spin", 180.0)),
            gravity_px=float(ent.props.get("gravity", 80.0)),
            seed=int(float(ent.props.get("seed", 42))),
        )
    elif ent.kind == "fx.scatter3d":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_scatter3d(
            fb,
            amount=float(ent.props.get("amount", 0.4)),
            cols=int(float(ent.props.get("cols", 6))),
            rows=int(float(ent.props.get("rows", 4))),
            z_spread=float(ent.props.get("z_spread", 0.8)),
            seed=int(float(ent.props.get("seed", 7))),
        )

    # ── KINE v10.0 — Masking & Keying FX ──
    elif ent.kind == "fx.chromakey":
        _flush_tile_prims(fb, tile_batch)
        kc = parse_color(str(ent.props.get("color", "#00ff00")))[:3]
        fb[...] = apply_fx_chromakey(fb, key_color_lin=kc, threshold=float(ent.props.get("threshold", 0.28)), feather=float(ent.props.get("feather", 0.08)), spill_suppress=float(ent.props.get("despill", 0.6)))
    elif ent.kind == "fx.lumakey":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_lumakey(fb, low=float(ent.props.get("low", 0.1)), high=float(ent.props.get("high", 0.9)), feather=float(ent.props.get("feather", 0.05)), invert=bool(ent.props.get("invert", False)))
    elif ent.kind == "fx.differencematte":
        _flush_tile_prims(fb, tile_batch)
        rc = parse_color(str(ent.props.get("color", "#000000")))[:3]
        fb[...] = apply_fx_differencematte(fb, ref_color_lin=rc, threshold=float(ent.props.get("threshold", 0.15)), feather=float(ent.props.get("feather", 0.05)))
    elif ent.kind == "fx.mattechoker":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_mattechoker(fb, choke=float(ent.props.get("choke", 0.3)), feather_px=float(ent.props.get("soften", 2.0)))
    elif ent.kind == "fx.mattefringe":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_mattefringe(fb, shrink_px=int(float(ent.props.get("width", 2))))
    elif ent.kind == "fx.solidmatte":
        _flush_tile_prims(fb, tile_batch)
        sc = parse_color(str(ent.props.get("color", "#ffffff")))[:3]
        fb[...] = apply_fx_solidmatte(fb, color_lin=sc)
    elif ent.kind == "fx.crop":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_crop(fb, left=float(ent.props.get("left", 0.0)), right=float(ent.props.get("right", 0.0)), top=float(ent.props.get("top", 0.0)), bottom=float(ent.props.get("bottom", 0.0)), feather=float(ent.props.get("feather", 0.0)))

    # ── KINE v10.0 — Complete Color & Light FX ──
    elif ent.kind == "fx.levels":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_levels(fb, in_black=float(ent.props.get("in_black", 0.0)), in_white=float(ent.props.get("in_white", 1.0)), gamma=float(ent.props.get("gamma", 1.0)), out_black=float(ent.props.get("out_black", 0.0)), out_white=float(ent.props.get("out_white", 1.0)))
    elif ent.kind == "fx.hsl":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_hsl(fb, hue_shift_deg=float(ent.props.get("hue", 0.0)), saturation=float(ent.props.get("sat", 0.0)), lightness=float(ent.props.get("light", 0.0)))
    elif ent.kind == "fx.colorbalance":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_colorbalance(fb, shadows=(float(ent.props.get("sr", 0.0)), float(ent.props.get("sg", 0.0)), float(ent.props.get("sb", 0.0))), midtones=(float(ent.props.get("mr", 0.0)), float(ent.props.get("mg", 0.0)), float(ent.props.get("mb", 0.0))), highlights=(float(ent.props.get("hr", 0.0)), float(ent.props.get("hg", 0.0)), float(ent.props.get("hb", 0.0))))
    elif ent.kind == "fx.colortemp":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_colortemp(fb, temperature=float(ent.props.get("temp", 0.0)), tint=float(ent.props.get("tint", 0.0)))
    elif ent.kind == "fx.duotone":
        _flush_tile_prims(fb, tile_batch)
        c1 = parse_color(str(ent.props.get("dark", "#0f172a")))[:3]
        c2 = parse_color(str(ent.props.get("light", "#38bdf8")))[:3]
        fb[...] = apply_fx_duotone(fb, dark_lin=c1, light_lin=c2, mix=float(ent.props.get("mix", 1.0)))
    elif ent.kind == "fx.gradientmap":
        _flush_tile_prims(fb, tile_batch)
        c0 = parse_color(str(ent.props.get("c1", "#0f172a")))[:3]
        c1 = parse_color(str(ent.props.get("c2", "#6366f1")))[:3]
        c2 = parse_color(str(ent.props.get("c3", "#f8fafc")))[:3]
        fb[...] = apply_fx_gradientmap(fb, c0_lin=c0, c1_lin=c1, c2_lin=c2, mix=float(ent.props.get("mix", 1.0)))
    elif ent.kind == "fx.gradientoverlay":
        _flush_tile_prims(fb, tile_batch)
        c0 = parse_color(str(ent.props.get("c1", "#6366f1")))[:3]
        c1 = parse_color(str(ent.props.get("c2", "#ec4899")))[:3]
        fb[...] = apply_fx_gradientoverlay(fb, c0_lin=c0, c1_lin=c1, angle_deg=float(ent.props.get("angle", 45.0)), mix=float(ent.props.get("opacity", 0.5)))
    elif ent.kind == "fx.highlightsshadows":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_highlightsshadows(fb, highlights=float(ent.props.get("highlights", 0.0)), shadows=float(ent.props.get("shadows", 0.0)))
    elif ent.kind == "fx.channelmixer":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_channelmixer(fb)
    elif ent.kind == "fx.invert":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_invert(fb, amount=float(ent.props.get("mix", 1.0)))
    elif ent.kind == "fx.colorize":
        _flush_tile_prims(fb, tile_batch)
        tc = parse_color(str(ent.props.get("color", "#38bdf8")))[:3]
        fb[...] = apply_fx_colorize(fb, tint_lin=tc, amount=float(ent.props.get("amount", 0.7)))
    elif ent.kind == "fx.hotcolor":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_hotcolor(fb, strength=float(ent.props.get("strength", 0.8)))
    elif ent.kind == "fx.posterize":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_posterize(fb, levels=int(float(ent.props.get("levels", 6))))
    elif ent.kind == "fx.solarize":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_solarize(fb, threshold=float(ent.props.get("threshold", 0.5)))
    elif ent.kind == "fx.threshold":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_threshold(fb, threshold=float(ent.props.get("cutoff", 0.5)), feather=float(ent.props.get("feather", 0.02)))
    elif ent.kind == "fx.brightnesscontrast":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_brightnesscontrast(fb, brightness=float(ent.props.get("brightness", 0.0)), contrast=float(ent.props.get("contrast", 0.0)))
    elif ent.kind == "fx.bumpmap":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_bumpmap(fb, strength=float(ent.props.get("strength", 2.0)), light_angle_deg=float(ent.props.get("azimuth", 45.0)))
    elif ent.kind == "fx.darkglow":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_darkglow(fb, radius_px=float(ent.props.get("sigma", 8.0)), strength=float(ent.props.get("strength", 0.6)))
    elif ent.kind == "fx.lightglow":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_lightglow(fb, radius_px=float(ent.props.get("sigma", 10.0)), threshold=float(ent.props.get("threshold", 0.6)), intensity=float(ent.props.get("strength", 0.9)))
    elif ent.kind == "fx.channelremap":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_channelremap(fb, r_src=str(ent.props.get("r", "r")), g_src=str(ent.props.get("g", "g")), b_src=str(ent.props.get("b", "b")), a_src=str(ent.props.get("a", "a")))

    # ── KINE v10.0 — Complete Distortion & Warp FX ──
    elif ent.kind == "fx.fractalwarp":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_fractalwarp(fb, magnitude_px=float(ent.props.get("magnitude", 18.0)), scale_px=float(ent.props.get("scale", 48.0)), phase=float(ent.props.get("phase", t)), octaves=int(float(ent.props.get("octaves", 3))))
    elif ent.kind == "fx.kaleidoscope":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_kaleidoscope(fb, slices=int(float(ent.props.get("segments", 6))), angle_deg=float(ent.props.get("angle", 0.0)))
    elif ent.kind == "fx.polarcoords":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_polarcoords(fb, amount=float(ent.props.get("mix", 1.0)), inverse=bool(ent.props.get("inverse", False)))
    elif ent.kind == "fx.ripple":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_ripple(fb, frequency=float(ent.props.get("freq", 8.0)), amplitude_px=float(ent.props.get("amp", 10.0)), phase=float(ent.props.get("phase", t * 3.0)), angle_deg=float(ent.props.get("angle", 0.0)))
    elif ent.kind == "fx.circularripple":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_circularripple(fb, frequency=float(ent.props.get("freq", 10.0)), amplitude_px=float(ent.props.get("amp", 12.0)), phase=float(ent.props.get("phase", t * 4.0)))
    elif ent.kind == "fx.bend":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_bend(fb, angle_deg=float(ent.props.get("angle", 30.0)), axis=str(ent.props.get("axis", "x")))
    elif ent.kind == "fx.swirl":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_swirl(fb, angle_deg=float(ent.props.get("angle", 90.0)), radius_frac=float(ent.props.get("radius", 0.5)))
    elif ent.kind == "fx.curl":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_curl(fb, strength=float(ent.props.get("strength", 0.45)), radius_frac=float(ent.props.get("radius", 0.5)))
    elif ent.kind == "fx.mirror":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_mirror(fb, angle_deg=float(ent.props.get("angle", 0.0)), offset_norm=float(ent.props.get("offset", 0.0)))
    elif ent.kind == "fx.pixelate":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_pixelate(fb, block_px=int(float(ent.props.get("cell", 8))))
    elif ent.kind == "fx.pixelsort":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_pixelsort(fb, threshold=float(ent.props.get("threshold", 0.35)), vertical=(str(ent.props.get("axis", "x")).lower() == "y"))
    elif ent.kind == "fx.glitch":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_glitch(fb, strength=float(ent.props.get("intensity", 0.5)), slices=int(float(ent.props.get("slices", 14))), seed=int(float(ent.props.get("seed", int(t * 30)))))
    elif ent.kind == "fx.brokenglass":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_brokenglass(fb, cells=int(float(ent.props.get("shards", 18))), refract_px=float(ent.props.get("displace", 12.0)), seed=int(float(ent.props.get("seed", 11))))
    elif ent.kind == "fx.hextile":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_hextile(fb, size_px=float(ent.props.get("cell", 24.0)))
    elif ent.kind == "fx.viewer360":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_viewer360(fb, yaw_deg=float(ent.props.get("yaw", 0.0)), pitch_deg=float(ent.props.get("pitch", 0.0)), fov_deg=float(ent.props.get("fov", 90.0)))
    elif ent.kind == "fx.polardisplace":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_polardisplace(fb, radius_px=float(ent.props.get("radial", 10.0)), angle_deg=float(ent.props.get("angular", 8.0)))
    elif ent.kind == "fx.innerpinch":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_innerpinch(fb, strength=float(ent.props.get("strength", 0.45)), radius_frac=float(ent.props.get("radius", 0.5)))

    # ── KINE v10.0 — Blur, Drawing/Edge, Procedural, Opacity & Repeat Extra FX ──
    elif ent.kind == "fx.boxblur":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_boxblur(fb, radius_px=int(float(ent.props.get("radius", 4))))
    elif ent.kind == "fx.lensblur":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_lensblur(fb, radius_px=float(ent.props.get("radius", 5.0)), highlight_gain=float(ent.props.get("boost", 0.5)))
    elif ent.kind == "fx.directionalblur":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_directionalblur(fb, strength_px=float(ent.props.get("length", 14.0)), angle_deg=float(ent.props.get("angle", 0.0)))
    elif ent.kind == "fx.sharpen":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_sharpen(fb, amount=float(ent.props.get("strength", 0.8)))
    elif ent.kind == "fx.unsharpmask":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_unsharpmask(fb, amount=float(ent.props.get("amount", 1.2)), radius_px=float(ent.props.get("sigma", 2.0)), threshold=float(ent.props.get("threshold", 0.02)))
    elif ent.kind == "fx.mosaic":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_mosaic(fb, tiles_x=int(float(ent.props.get("tiles_x", 16))), tiles_y=int(float(ent.props.get("tiles_y", 9))))
    elif ent.kind == "fx.vortexblur":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_vortexblur(fb, angle_deg=float(ent.props.get("angle", 12.0)), samples=int(float(ent.props.get("samples", 9))))
    elif ent.kind == "fx.linearstreaks":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_linearstreaks(fb, length_px=float(ent.props.get("length", 20.0)), angle_deg=float(ent.props.get("angle", 0.0)), threshold=float(ent.props.get("threshold", 0.6)))
    elif ent.kind == "fx.innerglow":
        _flush_tile_prims(fb, tile_batch)
        gc = parse_color(str(ent.props.get("color", "#38bdf8")))[:3]
        fb[...] = apply_fx_innerglow(fb, radius_px=float(ent.props.get("sigma", 8.0)), color_lin=gc, intensity=float(ent.props.get("strength", 0.8)))
    elif ent.kind == "fx.innershadow":
        _flush_tile_prims(fb, tile_batch)
        sc = parse_color(str(ent.props.get("color", "#000000")))[:3]
        fb[...] = apply_fx_innershadow(fb, dx_px=float(ent.props.get("dx", 4.0)), dy_px=float(ent.props.get("dy", 4.0)), blur_px=float(ent.props.get("sigma", 6.0)), color_lin=sc, opacity=float(ent.props.get("opacity", 0.65)))
    elif ent.kind == "fx.outline":
        _flush_tile_prims(fb, tile_batch)
        oc = parse_color(str(ent.props.get("color", "#ffffff")))[:3]
        fb[...] = apply_fx_outline(fb, width_px=int(float(ent.props.get("width", 3))), color_lin=oc)
    elif ent.kind == "fx.findedges":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_findedges(fb, strength=float(ent.props.get("gain", 2.0)), invert=bool(ent.props.get("invert", False)))
    elif ent.kind == "fx.emboss":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_emboss(fb, angle_deg=float(ent.props.get("angle", 45.0)), strength=float(ent.props.get("strength", 1.5)))
    elif ent.kind == "fx.electricedges":
        _flush_tile_prims(fb, tile_batch)
        ec = parse_color(str(ent.props.get("color", "#38bdf8")))[:3]
        fb[...] = apply_fx_electricedges(fb, color_lin=ec, intensity=float(ent.props.get("intensity", 1.5)), phase=float(ent.props.get("phase", t * 5.0)))
    elif ent.kind == "fx.roughenedges":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_roughenedges(fb, amount_px=float(ent.props.get("amount", 4.0)), scale_px=float(ent.props.get("scale", 12.0)), phase=float(ent.props.get("phase", t)))
    elif ent.kind == "fx.cartoon":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_cartoon(fb, levels=int(float(ent.props.get("levels", 5))), edge_strength=float(ent.props.get("edge", 0.7)))
    elif ent.kind == "fx.contourlines":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_contourlines(fb, bands=int(float(ent.props.get("levels", 8))))
    elif ent.kind == "fx.ascii":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_ascii(fb, cell_px=int(float(ent.props.get("cell", 8))))
    elif ent.kind == "fx.clouds":
        _flush_tile_prims(fb, tile_batch)
        c1 = parse_color(str(ent.props.get("c1", "#0f172a")))[:3]
        c2 = parse_color(str(ent.props.get("c2", "#f8fafc")))[:3]
        fb[...] = apply_fx_clouds(fb, scale_px=float(ent.props.get("scale", 64.0)), evolution=float(ent.props.get("phase", t)), blend=float(ent.props.get("opacity", 0.6)), c1=c1, c2=c2)
    elif ent.kind == "fx.voronoi":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_voronoi(fb, cells=int(float(ent.props.get("cells", 16))), seed=int(float(ent.props.get("seed", 9))), blend=float(ent.props.get("opacity", 0.5)))
    elif ent.kind == "fx.lightning":
        _flush_tile_prims(fb, tile_batch)
        lc = parse_color(str(ent.props.get("color", "#7dd3fc")))[:3]
        fb[...] = apply_fx_lightning(fb, phase=float(ent.props.get("phase", t)), color_lin=lc, intensity=float(ent.props.get("intensity", 1.2)))
    elif ent.kind == "fx.lensflare":
        _flush_tile_prims(fb, tile_batch)
        fc = parse_color(str(ent.props.get("color", "#fef08a")))[:3]
        fb[...] = apply_fx_lensflare(fb, cx_norm=float(ent.props.get("cx", 0.3)), cy_norm=float(ent.props.get("cy", 0.3)), intensity=float(ent.props.get("intensity", 0.9)), color_lin=fc)
    elif ent.kind == "fx.radialrays":
        _flush_tile_prims(fb, tile_batch)
        rc = parse_color(str(ent.props.get("color", "#fde68a")))[:3]
        fb[...] = apply_fx_radialrays(fb, count=int(float(ent.props.get("rays", 12))), phase_deg=float(ent.props.get("phase", t * 20.0)), intensity=float(ent.props.get("intensity", 0.5)), color_lin=rc)
    elif ent.kind == "fx.starfield":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_starfield(fb, density=float(ent.props.get("density", 0.004)), seed=int(float(ent.props.get("seed", 19))))
    elif ent.kind == "fx.scanlines":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_scanlines(fb, spacing_px=int(float(ent.props.get("pitch", 4))), opacity=float(ent.props.get("darkness", 0.35)))
    elif ent.kind == "fx.stripes":
        _flush_tile_prims(fb, tile_batch)
        sc = parse_color(str(ent.props.get("color", "#ffffff")))[:3]
        fb[...] = apply_fx_stripes(fb, count=int(float(ent.props.get("freq", 12))), angle_deg=float(ent.props.get("angle", 45.0)), opacity=float(ent.props.get("opacity", 0.25)), color_lin=sc)
    elif ent.kind == "fx.checker":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_checker(fb, size_px=int(float(ent.props.get("cell", 24))), opacity=float(ent.props.get("opacity", 0.3)))
    elif ent.kind == "fx.iridescence":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_iridescence(fb, phase=float(ent.props.get("shift", t)), strength=float(ent.props.get("strength", 0.45)))
    elif ent.kind == "fx.blockdissolve":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_blockdissolve(fb, progress=float(ent.props.get("progress", 0.4)), block_px=int(float(ent.props.get("block", 12))), seed=int(float(ent.props.get("seed", 5))))
    elif ent.kind == "fx.dissolve":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_dissolve(fb, progress=float(ent.props.get("progress", 0.3)), seed=int(float(ent.props.get("seed", 5))))
    elif ent.kind == "fx.feather":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_feather(fb, radius_px=float(ent.props.get("margin", 24.0)))
    elif ent.kind == "fx.flicker":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_flicker(fb, t_sec=t, freq=float(ent.props.get("freq", 12.0)), strength=float(ent.props.get("strength", 0.5)))
    elif ent.kind == "fx.pulseopacity":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_pulseopacity(fb, t_sec=t, freq=float(ent.props.get("freq", 2.0)), min_op=float(ent.props.get("min_alpha", 0.3)))
    elif ent.kind == "fx.fadeinout":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_fadeinout(fb, t_sec=t, dur_sec=float(ent.props.get("duration", 4.0)), in_sec=float(ent.props.get("fade_in", 0.5)), out_sec=float(ent.props.get("fade_out", 0.5)))
    elif ent.kind == "fx.videofeedback":
        _flush_tile_prims(fb, tile_batch)
        fb[...] = apply_fx_videofeedback(fb, iterations=int(float(ent.props.get("iterations", 4))), scale_step=float(ent.props.get("scale", 0.94)), rot_step_deg=float(ent.props.get("rot", 3.0)), decay=float(ent.props.get("decay", 0.72)))

def _render_entity_3d_card(
    fb: np.ndarray,
    graph: CompiledGraph,
    canvas: CanvasSpec,
    cam: Camera3D,
    ent: EvaluatedEntity,
    t: float,
    entity_map: Dict[str, EvaluatedEntity],
    audio_track: Optional[AudioFeatureTrack] = None,
) -> None:
    """Render a 3D-oriented entity to a local RGBA32F card (with DOF padding/blur) and warp via C99 3x3 Homography."""
    w_anc = max(16.0, ent.box_w * ent.scale_x)
    h_anc = max(16.0, ent.box_h * ent.scale_y)
    if ent.kind == "grid" and "box" not in ent.props:
        w_anc = max(16.0, 1000.0 * canvas.aspect * ent.scale_x)
        h_anc = max(16.0, 1000.0 * ent.scale_y)
    elif ent.kind == "circle":
        _r0 = float(ent.props.get("r", ent.props.get("radius", 0.0)))
        if _r0 > 1e-4:
            _sw0 = float(ent.props.get("stroke_w", 0.0))
            _d_anc = 2.0 * _r0 + _sw0 + 4.0
            w_anc = max(w_anc, _d_anc * ent.scale_x)
            h_anc = max(h_anc, _d_anc * ent.scale_y)
    elif ent.kind == "ellipse":
        _rx0 = float(ent.props.get("rx", ent.box_w * 0.5))
        _ry0 = float(ent.props.get("ry", ent.box_h * 0.5))
        _sw0 = float(ent.props.get("stroke_w", 0.0))
        w_anc = max(w_anc, (2.0 * _rx0 + _sw0 + 4.0) * ent.scale_x)
        h_anc = max(h_anc, (2.0 * _ry0 + _sw0 + 4.0) * ent.scale_y)
    elif ent.kind == "text" and "box" not in ent.props:
        _txt0 = str(ent.props.get("txt", "")).replace("\\n", "\n")
        _sz0 = float(ent.props.get("size", 56.0)) * ent.scale_y
        if _txt0:
            try:
                _tm = measure_text(_txt0, str(ent.props.get("font", "sans-bold")), max(1.0, _sz0), canvas)
                w_anc = max(w_anc, _tm.ink_w_anc * 1.25 + 48.0)
                h_anc = max(h_anc, _tm.ink_h_anc * 1.45 + 48.0)
            except Exception:
                w_anc = max(w_anc, max(200.0, len(_txt0) * _sz0 * 0.72 + 48.0))
                h_anc = max(h_anc, max(80.0, _sz0 * 1.8 + 48.0))

    # Compute camera 3D Depth-of-Field (DOF) blur sigma & transparent halo padding BEFORE homography
    sigma_dof = 0.0
    pad_anc = 0.0
    if cam.aperture_fstop > 1e-4:
        V = cam.view_matrix()
        eye_pos = V @ np.array([ent.pos_x, ent.pos_y, ent.pos_z, 1.0], dtype=np.float64)
        depth_card = max(10.0, float(-eye_pos[2]))
        coc_anc = float(cam.circle_of_confusion_anc(np.array([depth_card], dtype=np.float64))[0])
        sigma_dof = canvas.anc_len_to_px(coc_anc) * 0.45
        if sigma_dof > 0.35:
            pad_anc = min(max(w_anc, h_anc) * 0.5, max(8.0, coc_anc * 1.5))

    padded_w_anc = w_anc + 2.0 * pad_anc
    padded_h_anc = h_anc + 2.0 * pad_anc
    src_w = max(16, min(2048, int(round(canvas.anc_len_to_px(padded_w_anc)))))
    src_h = max(16, min(2048, int(round(canvas.anc_len_to_px(padded_h_anc)))))

    hom = compute_card_homography(
        cam, canvas, ent.pos_x, ent.pos_y, ent.pos_z, ent.rot_x, ent.rot_y, ent.rot_deg,
        padded_w_anc, padded_h_anc, src_w, src_h,
    )
    if hom is None:
        return
    h_inv, (x0, y0, x1, y1), _, _ = hom

    # Render entity centered inside padded local CanvasSpec so card edges blur smoothly into transparent alpha
    local_canvas = CanvasSpec(width=src_w, height=src_h, fps=canvas.fps)
    scale_to_local = 1000.0 / max(1e-4, padded_h_anc)
    local_ent = EvaluatedEntity(
        id=ent.id,
        kind=ent.kind,
        z=ent.z,
        pos_x=0.0,
        pos_y=0.0,
        pos_z=0.0,
        vel_x=0.0,
        vel_y=0.0,
        box_w=w_anc * scale_to_local,
        box_h=h_anc * scale_to_local,
        scale_x=1.0,
        scale_y=1.0,
        rot_deg=0.0,
        opacity=1.0,
        fill_lin=ent.fill_lin,
        props=dict(ent.props),
    )
    if ent.kind == "text":
        _base_sz = float(local_ent.props.get("size", 56.0))
        local_ent.props["size"] = _base_sz * ent.scale_y * scale_to_local
    elif "size" in local_ent.props:
        local_ent.props["size"] = float(local_ent.props["size"]) * scale_to_local
    if ent.kind == "grid":
        local_ent.props["box"] = (local_ent.box_w, local_ent.box_h)
        if "step" in local_ent.props:
            local_ent.props["step"] = float(local_ent.props["step"]) * max(ent.scale_x, ent.scale_y) * scale_to_local
    if "rad" in local_ent.props:
        local_ent.props["rad"] = float(local_ent.props["rad"]) * max(ent.scale_x, ent.scale_y) * scale_to_local
    if "r" in local_ent.props:
        local_ent.props["r"] = float(local_ent.props["r"]) * max(ent.scale_x, ent.scale_y) * scale_to_local
    if "radius" in local_ent.props:
        local_ent.props["radius"] = float(local_ent.props["radius"]) * max(ent.scale_x, ent.scale_y) * scale_to_local
    if "rx" in local_ent.props:
        local_ent.props["rx"] = float(local_ent.props["rx"]) * ent.scale_x * scale_to_local
    if "ry" in local_ent.props:
        local_ent.props["ry"] = float(local_ent.props["ry"]) * ent.scale_y * scale_to_local
    if "stroke_w" in local_ent.props:
        local_ent.props["stroke_w"] = float(local_ent.props["stroke_w"]) * scale_to_local

    card_fb = np.zeros((src_h, src_w, 4), dtype=np.float32)
    batch: List[KineTilePrim] = []
    _render_single_entity(card_fb, graph, local_canvas, local_ent, t, batch, entity_map, audio_track, cam=None)
    _flush_tile_prims(card_fb, batch)

    if sigma_dof > 0.35:
        if _C_LIB is not None:
            _C_LIB.kine_blur_4tier_f32(card_fb.ctypes.data, int(src_w), int(src_h), float(sigma_dof))
        else:
            card_fb = apply_fx_blur(card_fb, sigma=sigma_dof)

    if _C_LIB is not None:
        h_inv_c = np.ascontiguousarray(h_inv, dtype=np.float32)
        _C_LIB.kine_warp_homography_card_f32(
            fb.ctypes.data, int(canvas.width), int(canvas.height),
            card_fb.ctypes.data, int(src_w), int(src_h),
            h_inv_c.ctypes.data,
            int(x0), int(y0), int(x1), int(y1),
            float(ent.opacity),
        )
    else:
        op = float(ent.opacity)
        if op <= 1e-5 or src_w <= 0 or src_h <= 0:
            return
        bx0 = max(0, int(x0))
        by0 = max(0, int(y0))
        bx1 = min(int(canvas.width), int(x1))
        by1 = min(int(canvas.height), int(y1))
        if bx0 >= bx1 or by0 >= by1:
            return
        h_flat = np.asarray(h_inv, dtype=np.float32).reshape(-1)
        h00, h01, h02 = float(h_flat[0]), float(h_flat[1]), float(h_flat[2])
        h10, h11, h12 = float(h_flat[3]), float(h_flat[4]), float(h_flat[5])
        h20, h21, h22 = float(h_flat[6]), float(h_flat[7]), float(h_flat[8])

        px = np.arange(bx0, bx1, dtype=np.float32)[None, :] + 0.5
        py = np.arange(by0, by1, dtype=np.float32)[:, None] + 0.5
        w_den = h20 * px + h21 * py + h22
        valid_w = np.abs(w_den) >= 1e-6
        safe_w = np.where(valid_w, w_den, 1.0)
        inv_w = np.where(valid_w, 1.0 / safe_w, 0.0)
        u = (h00 * px + h01 * py + h02) * inv_w
        v = (h10 * px + h11 * py + h12) * inv_w

        in_bounds = (
            valid_w
            & (u >= -0.5)
            & (v >= -0.5)
            & (u <= float(src_w) + 0.5)
            & (v <= float(src_h) + 0.5)
        )
        if not np.any(in_bounds):
            return

        edge_u = np.minimum(np.clip(u + 0.5, 0.0, 1.0), np.clip(float(src_w) + 0.5 - u, 0.0, 1.0))
        edge_v = np.minimum(np.clip(v + 0.5, 0.0, 1.0), np.clip(float(src_h) + 0.5 - v, 0.0, 1.0))
        edge_aa = np.where(in_bounds, edge_u * edge_v, 0.0)
        mask = edge_aa > 1e-5
        if not np.any(mask):
            return

        su = np.clip(u[mask] - 0.5, 0.0, float(src_w - 1))
        sv = np.clip(v[mask] - 0.5, 0.0, float(src_h - 1))
        ix0 = np.floor(su).astype(np.int32)
        iy0 = np.floor(sv).astype(np.int32)
        ix1 = np.minimum(ix0 + 1, src_w - 1)
        iy1 = np.minimum(iy0 + 1, src_h - 1)
        fx = (su - ix0)[:, None]
        fy = (sv - iy0)[:, None]

        p00 = card_fb[iy0, ix0]
        p10 = card_fb[iy0, ix1]
        p01 = card_fb[iy1, ix0]
        p11 = card_fb[iy1, ix1]
        w00 = (1.0 - fx) * (1.0 - fy)
        w10 = fx * (1.0 - fy)
        w01 = (1.0 - fx) * fy
        w11 = fx * fy

        scale_a = (op * edge_aa[mask])[:, None]
        src_rgba = (p00 * w00 + p10 * w10 + p01 * w01 + p11 * w11) * scale_a
        sa = src_rgba[:, 3:4]
        roi = fb[by0:by1, bx0:bx1]
        dst_pixels = roi[mask]
        roi[mask] = np.where(sa > 1e-5, src_rgba + dst_pixels * (1.0 - sa), dst_pixels)


def _render_scene_linear(
    graph: CompiledGraph,
    scene_id: str,
    t: float,
    scale: float = 1.0,
    audio_track: Optional[AudioFeatureTrack] = None,
    is_comp: bool = False,
) -> np.ndarray:
    """Render a single scene into a linear premultiplied RGBA32F framebuffer."""
    w = max(16, int(round(graph.canvas.width * scale)))
    h = max(16, int(round(graph.canvas.height * scale)))
    canvas = CanvasSpec(width=w, height=h, fps=graph.canvas.fps)

    scene_decl = graph.program.scenes.get(scene_id)
    scene_bg = scene_decl.props.get("bg") if (scene_decl is not None and "bg" in scene_decl.props) else graph.program.bg_color
    bg_str = str(scene_bg).strip().lower()
    is_transparent_bg = is_comp or bg_str in ("transparent", "none", "rgba(0,0,0,0)") or bool(getattr(graph.program, "alpha", False))
    if is_transparent_bg:
        fb = np.zeros((h, w, 4), dtype=np.float32)
    else:
        bg_lin = parse_color(str(scene_bg))
        fb = np.empty((h, w, 4), dtype=np.float32)
        bg_a = float(bg_lin[3])
        fb[..., 0] = bg_lin[0] * bg_a
        fb[..., 1] = bg_lin[1] * bg_a
        fb[..., 2] = bg_lin[2] * bg_a
        fb[..., 3] = bg_a

    _, entities = evaluate_scene_frame(graph, t, scene_id=scene_id, audio_track=audio_track, include_global=not is_comp)
    cam = evaluate_camera_at(graph, scene_id, t, audio_track=audio_track)
    cam2d = evaluate_cam2d_at(graph, scene_id, t, audio_track=audio_track) if cam is None else None
    entity_map = {e.id: e for e in entities}

    # Hide entities that are members of a `group`, `bool`, `repeater`, or used exclusively as `mask`/`matte` sources
    grouped_members = set()
    for e in entities:
        if e.props.get("hidden") in (True, "true", "True", 1) or e.props.get("visible") in (False, "false", "False", 0):
            grouped_members.add(e.id)
        if e.kind == "group":
            for m in str(e.props.get("members", "")).split(","):
                if m.strip():
                    grouped_members.add(m.strip().lstrip("#"))
        elif e.kind in ("bool", "morph"):
            for bk in ("a", "b"):
                bid = str(e.props.get(bk, "")).strip().lstrip("#")
                if bid and bid in entity_map and not bool(entity_map[bid].props.get("visible", False)):
                    grouped_members.add(bid)
        elif e.kind == "repeater":
            rid = str(e.props.get("of", "")).strip().lstrip("#")
            if rid and rid in entity_map and not bool(entity_map[rid].props.get("visible", False)):
                grouped_members.add(rid)
        for mk_key in ("mask", "matte"):
            if mk_key in e.props:
                mk_id = str(e.props[mk_key]).strip().lstrip("#")
                if mk_id and mk_id in entity_map and not bool(entity_map[mk_id].props.get("visible", False)):
                    grouped_members.add(mk_id)

    # Identify Container Clipping (`clip=true`) parents and collect their clipped descendants
    clip_parents = {
        e.id for e in entities if e.props.get("clip") in (True, "true", "True", 1)
    }
    clip_children: Dict[str, List[EvaluatedEntity]] = {cid: [] for cid in clip_parents}
    if clip_parents:
        for e in entities:
            if e.id in grouped_members:
                continue
            cur = str(e.props.get("_parent_id", e.props.get("parent", ""))).lstrip("#")
            visited = set()
            while cur and cur not in visited:
                visited.add(cur)
                if cur in clip_parents:
                    clip_children[cur].append(e)
                    grouped_members.add(e.id)
                    break
                pe = entity_map.get(cur)
                cur = str(pe.props.get("_parent_id", pe.props.get("parent", ""))).lstrip("#") if pe else ""

    # If a 3D camera is active, sort non-fixed 3D planar cards via Hybrid Painter's + Local BSP.
    # Screen-pinned `fixed=true` entities with z < 0 render behind the 3D world; z >= 0 render as HUD in front.
    bsp_order: Optional[Dict[str, int]] = None
    if cam is not None:
        V = cam.view_matrix()
        V_rot = V[:3, :3]
        sort_items: List[Card3DSortItem] = []
        for e in entities:
            if e.id in grouped_members or e.kind.startswith("fx.") or e.kind == "sim.particle":
                continue
            if e.props.get("fixed") in (True, "true", "True", 1):
                continue
            R = so3_exp((math.radians(e.rot_x), math.radians(e.rot_y), math.radians(e.rot_deg)))
            n_eye = V_rot @ (R @ np.array([0.0, 0.0, 1.0], dtype=np.float64))
            c_eye = (V @ np.array([e.pos_x, e.pos_y, e.pos_z, 1.0], dtype=np.float64))[:3]
            hw, hh = 0.5 * e.box_w * e.scale_x, 0.5 * e.box_h * e.scale_y
            corners = np.array([[-hw, -hh, 0], [hw, -hh, 0], [hw, hh, 0], [-hw, hh, 0]], dtype=np.float64)
            world_c = corners @ R.T + np.array([e.pos_x, e.pos_y, e.pos_z])
            hom_c = np.ones((4, 4), dtype=np.float64)
            hom_c[:, :3] = world_c
            eye_c = hom_c @ V.T
            depths = -eye_c[:, 2]
            sort_items.append(
                Card3DSortItem(
                    entity_id=e.id, center=c_eye, normal=n_eye,
                    z_min=float(np.min(depths)), z_max=float(np.max(depths)),
                )
            )
        ordered_ids = sort_cards_bsp(sort_items)
        bsp_order = {eid: idx for idx, eid in enumerate(ordered_ids)}

    render_list = [e for e in entities if e.id not in grouped_members]
    if bsp_order is not None:
        fixed_bg = [
            e for e in render_list
            if not e.kind.startswith("fx.") and e.kind != "sim.particle"
            and e.props.get("fixed") in (True, "true", "True", 1) and e.z < 0
        ]
        fixed_hud = [
            e for e in render_list
            if not e.kind.startswith("fx.") and e.kind != "sim.particle"
            and e.props.get("fixed") in (True, "true", "True", 1) and e.z >= 0
        ]
        world_3d = [
            e for e in render_list
            if not e.kind.startswith("fx.") and e.kind != "sim.particle"
            and e.props.get("fixed") not in (True, "true", "True", 1)
        ]
        parts = [e for e in render_list if e.kind == "sim.particle"]
        fxs = [e for e in render_list if e.kind.startswith("fx.")]
        fixed_bg.sort(key=lambda e: e.z)
        world_3d.sort(key=lambda e: bsp_order.get(e.id, 0))
        fixed_hud.sort(key=lambda e: e.z)
        render_list = fixed_bg + world_3d + fixed_hud + parts + fxs

    def _render_entity_list_onto(target_fb: np.ndarray, items: List[EvaluatedEntity]) -> None:
        tile_batch: List[KineTilePrim] = []
        for ent in items:
            if ent.opacity <= 1e-4:
                continue
            if ent.props.get("mask_only") in (True, "true", "True", 1):
                continue
            is_fixed = ent.props.get("fixed") in (True, "true", "True", 1)
            has_25d_rot = (
                not ent.kind.startswith("fx.")
                and ent.kind != "sim.particle"
                and (abs(ent.rot_x) > 1e-2 or abs(ent.rot_y) > 1e-2)
            )
            is_3d_card = has_25d_rot or (
                cam is not None
                and not is_fixed
                and not ent.kind.startswith("fx.")
                and ent.kind != "sim.particle"
            )
            blend_mode = str(ent.props.get("blend", "normal")).strip().lower()
            mask_ref = str(ent.props.get("mask", "")).strip().lstrip("#")
            matte_ref = str(ent.props.get("matte", "")).strip().lstrip("#")
            has_shadow = "shadow" in ent.props and ent.props["shadow"] is not None
            ent_blur_anc = float(ent.props.get("blur", 0.0))
            has_blur = ent_blur_anc > 0.1
            has_mask = bool(mask_ref) and mask_ref in entity_map
            has_matte = bool(matte_ref) and matte_ref in entity_map

            # Scoped Adjustment Layer (`fx.*` with opacity < 1 or mask/matte)
            if ent.kind.startswith("fx."):
                _flush_tile_prims(target_fb, tile_batch)
                if ent.opacity < 0.999 or has_mask or has_matte:
                    fx_fb = target_fb.copy()
                    fx_batch: List[KineTilePrim] = []
                    _render_single_entity(fx_fb, graph, canvas, ent, t, fx_batch, entity_map, audio_track, cam=cam)
                    _flush_tile_prims(fx_fb, fx_batch)
                    w_map = np.full((h, w, 1), float(ent.opacity), dtype=np.float32)
                    if has_mask:
                        m_fb = np.zeros_like(target_fb)
                        mb: List[KineTilePrim] = []
                        _render_single_entity(m_fb, graph, canvas, entity_map[mask_ref], t, mb, entity_map, audio_track, cam=cam)
                        _flush_tile_prims(m_fb, mb)
                        mf = float(ent.props.get("mask_feather", 0.0))
                        if mf > 0.1:
                            m_fb = _apply_entity_blur(m_fb, canvas.anc_len_to_px(mf) * 0.5)
                        ma = np.clip(m_fb[..., 3:4], 0.0, 1.0)
                        if ent.props.get("mask_invert") in (True, "true", "True", 1):
                            ma = 1.0 - ma
                        w_map *= ma
                    if has_matte:
                        mt_fb = np.zeros_like(target_fb)
                        mtb: List[KineTilePrim] = []
                        _render_single_entity(mt_fb, graph, canvas, entity_map[matte_ref], t, mtb, entity_map, audio_track, cam=cam)
                        _flush_tile_prims(mt_fb, mtb)
                        lu = np.clip(0.2126 * mt_fb[..., 0:1] + 0.7152 * mt_fb[..., 1:2] + 0.0722 * mt_fb[..., 2:3], 0.0, 1.0)
                        if ent.props.get("matte_invert") in (True, "true", "True", 1):
                            lu = 1.0 - lu
                        w_map *= lu
                    target_fb[...] = target_fb * (1.0 - w_map) + fx_fb * w_map
                else:
                    _render_single_entity(target_fb, graph, canvas, ent, t, tile_batch, entity_map, audio_track, cam=cam)
                continue

            needs_isolation = (
                (blend_mode != "normal")
                or has_mask
                or has_matte
                or has_shadow
                or has_blur
            )
            if needs_isolation:
                _flush_tile_prims(target_fb, tile_batch)
                ent_fb = np.zeros_like(target_fb)
                if is_3d_card:
                    _render_entity_3d_card(ent_fb, graph, canvas, cam if cam is not None else Camera3D(pos_z=float(ent.props.get('perspective', 1200.0))), ent, t, entity_map, audio_track)
                else:
                    iso_batch: List[KineTilePrim] = []
                    _render_single_entity(ent_fb, graph, canvas, ent, t, iso_batch, entity_map, audio_track, cam=cam)
                    _flush_tile_prims(ent_fb, iso_batch)
                if has_blur:
                    ent_fb = _apply_entity_blur(ent_fb, canvas.anc_len_to_px(ent_blur_anc) * 0.5)
                if has_mask:
                    mask_fb = np.zeros_like(target_fb)
                    m_batch: List[KineTilePrim] = []
                    _render_single_entity(mask_fb, graph, canvas, entity_map[mask_ref], t, m_batch, entity_map, audio_track, cam=cam)
                    _flush_tile_prims(mask_fb, m_batch)
                    mf = float(ent.props.get("mask_feather", 0.0))
                    if mf > 0.1:
                        mask_fb = _apply_entity_blur(mask_fb, canvas.anc_len_to_px(mf) * 0.5)
                    m_alpha = np.clip(mask_fb[..., 3:4], 0.0, 1.0)
                    if ent.props.get("mask_invert") in (True, "true", "True", 1):
                        m_alpha = 1.0 - m_alpha
                    ent_fb *= m_alpha
                if has_matte:
                    matte_fb = np.zeros_like(target_fb)
                    mt_batch: List[KineTilePrim] = []
                    _render_single_entity(matte_fb, graph, canvas, entity_map[matte_ref], t, mt_batch, entity_map, audio_track, cam=cam)
                    _flush_tile_prims(matte_fb, mt_batch)
                    luma = np.clip(
                        0.2126 * matte_fb[..., 0:1] + 0.7152 * matte_fb[..., 1:2] + 0.0722 * matte_fb[..., 2:3],
                        0.0,
                        1.0,
                    )
                    if ent.props.get("matte_invert") in (True, "true", "True", 1):
                        luma = 1.0 - luma
                    ent_fb *= luma
                if has_shadow:
                    _apply_entity_shadow(target_fb, ent_fb, canvas, ent.props["shadow"])
                _blend_rgba_mode(target_fb, ent_fb, mode=blend_mode, opacity=1.0)
            elif is_3d_card:
                _flush_tile_prims(target_fb, tile_batch)
                eff_cam = cam if cam is not None else Camera3D(pos_z=float(ent.props.get("perspective", 1200.0)))
                _render_entity_3d_card(target_fb, graph, canvas, eff_cam, ent, t, entity_map, audio_track)
            else:
                _render_single_entity(target_fb, graph, canvas, ent, t, tile_batch, entity_map, audio_track, cam=cam)

            # Container Clipping (`clip=true`): render clipped descendants inside parent's alpha mask!
            if ent.id in clip_children and clip_children[ent.id]:
                _flush_tile_prims(target_fb, tile_batch)
                mask_fb = np.zeros_like(target_fb)
                m_batch = []
                # Render parent at opacity=1.0 to get full analytical silhouette mask
                mask_ent = EvaluatedEntity(
                    id=ent.id, kind=ent.kind, z=ent.z,
                    pos_x=ent.pos_x, pos_y=ent.pos_y, pos_z=ent.pos_z,
                    vel_x=0.0, vel_y=0.0,
                    box_w=ent.box_w, box_h=ent.box_h,
                    scale_x=ent.scale_x, scale_y=ent.scale_y,
                    rot_deg=ent.rot_deg, opacity=1.0,
                    fill_lin=(1.0, 1.0, 1.0, 1.0), props=dict(ent.props),
                    rot_x=ent.rot_x, rot_y=ent.rot_y, piv_x=ent.piv_x, piv_y=ent.piv_y,
                )
                _render_single_entity(mask_fb, graph, canvas, mask_ent, t, m_batch, entity_map, audio_track, cam=cam)
                _flush_tile_prims(mask_fb, m_batch)
                child_fb = np.zeros_like(target_fb)
                _render_entity_list_onto(child_fb, clip_children[ent.id])
                child_fb *= np.clip(mask_fb[..., 3:4], 0.0, 1.0)
                _blend_rgba_linear(target_fb, child_fb, 0, 0, 1.0)

        _flush_tile_prims(target_fb, tile_batch)

    if cam2d is not None:
        zoom = max(1e-3, float(cam2d.props.get("zoom", cam2d.scale_x)))
        crot = -float(cam2d.rot_deg)
        rad = math.radians(crot)
        ca, sa = math.cos(rad), math.sin(rad)

        def _cam2d_xform_pt(wx: float, wy: float) -> Tuple[float, float]:
            dx = wx - cam2d.pos_x
            dy = wy - cam2d.pos_y
            return ((dx * ca - dy * sa) * zoom, (dx * sa + dy * ca) * zoom)

        def _cam2d_xform_entity(e: EvaluatedEntity) -> EvaluatedEntity:
            nx, ny = _cam2d_xform_pt(e.pos_x, e.pos_y)
            # Optional parallax depth factor on cam2d: parallax=0.5 moves half as fast as foreground
            pf = e.props.get("parallax")
            if pf is not None:
                try:
                    p_val = float(pf)
                    dxp = e.pos_x - cam2d.pos_x * p_val
                    dyp = e.pos_y - cam2d.pos_y * p_val
                    nx = (dxp * ca - dyp * sa) * zoom
                    ny = (dxp * sa + dyp * ca) * zoom
                except (TypeError, ValueError):
                    pass
            nvx = (e.vel_x * ca - e.vel_y * sa) * zoom
            nvy = (e.vel_x * sa + e.vel_y * ca) * zoom
            new_props = dict(e.props)
            if e.kind == "rig.ik2":
                if isinstance(new_props.get("root"), (tuple, list)) and len(new_props["root"]) >= 2:
                    new_props["root"] = _cam2d_xform_pt(float(new_props["root"][0]), float(new_props["root"][1]))
                if isinstance(new_props.get("target"), (tuple, list)) and len(new_props["target"]) >= 2:
                    new_props["target"] = _cam2d_xform_pt(float(new_props["target"][0]), float(new_props["target"][1]))
            return EvaluatedEntity(
                id=e.id, kind=e.kind, z=e.z,
                pos_x=nx, pos_y=ny, pos_z=e.pos_z,
                vel_x=nvx, vel_y=nvy,
                box_w=e.box_w, box_h=e.box_h,
                scale_x=e.scale_x * zoom, scale_y=e.scale_y * zoom,
                rot_deg=e.rot_deg + crot, opacity=e.opacity,
                fill_lin=e.fill_lin, props=new_props,
                rot_x=e.rot_x, rot_y=e.rot_y,
                piv_x=e.piv_x, piv_y=e.piv_y,
                stagger_tracks=e.stagger_tracks,
            )

        world_items = [
            _cam2d_xform_entity(e)
            for e in render_list
            if e.props.get("fixed") not in (True, "true", "True", 1)
        ]
        fixed_items = [
            e for e in render_list
            if e.props.get("fixed") in (True, "true", "True", 1)
        ]
        # Also transform any clip_children belonging to world_items so clipped containers stay exact!
        orig_clip_children = clip_children
        transformed_clips: Dict[str, List[EvaluatedEntity]] = {}
        world_ids = {e.id for e in world_items}
        for cid, kids in orig_clip_children.items():
            if cid in world_ids:
                transformed_clips[cid] = [_cam2d_xform_entity(k) for k in kids]
            else:
                transformed_clips[cid] = kids
        clip_children = transformed_clips
        # Update entity_map for transformed world_items so bool/path refs see world-camera coords
        for we in world_items:
            entity_map[we.id] = we

        world_fb = np.zeros_like(fb)
        _render_entity_list_onto(world_fb, world_items)
        # Opt-in edge tiling (`edge=mirror|repeat|clamp`, default `none`) prevents white/black whip gaps
        edge_m = str(cam2d.props.get("edge", getattr(graph.program, "edge_mode", "none"))).lower()
        if edge_m != "none":
            world_fb = _apply_edge_fill(world_fb, edge_m)
        # Velocity-driven camera motion blur scaled by opt-in `shutter=` (0..360, default 180)
        shutter_deg = float(cam2d.props.get("shutter", getattr(graph.program, "shutter_angle", 180.0)))
        shutter_scale = max(0.0, min(2.0, shutter_deg / 180.0))
        fps_c = max(1, canvas.fps)
        cvx = -canvas.anc_len_to_px(cam2d.vel_x * zoom / fps_c) * shutter_scale
        cvy = canvas.anc_len_to_px(cam2d.vel_y * zoom / fps_c) * shutter_scale
        if shutter_scale > 0.0 and math.hypot(cvx, cvy) >= 1.5 and _C_LIB is not None:
            world_fb = _apply_layer_motion_blur(world_fb, cvx, cvy)
        _blend_rgba_linear(fb, world_fb, 0, 0, 1.0)
        clip_children = orig_clip_children
        if fixed_items:
            _render_entity_list_onto(fb, fixed_items)
    else:
        _render_entity_list_onto(fb, render_list)

    return fb



def _apply_edge_fill(layer: np.ndarray, edge_mode: str) -> np.ndarray:
    """Opt-in edge tiling (`mirror`, `repeat`, `clamp`) filling transparent out-of-bounds areas."""
    if edge_mode == "none" or layer.size == 0:
        return layer
    alpha = layer[..., 3]
    valid = alpha > 0.05
    if bool(np.all(valid)) or not bool(np.any(valid)):
        return layer
    ys = np.where(np.any(valid, axis=1))[0]
    xs = np.where(np.any(valid, axis=0))[0]
    y0, y1 = int(ys[0]), int(ys[-1]) + 1
    x0, x1 = int(xs[0]), int(xs[-1]) + 1
    bh, bw = y1 - y0, x1 - x0
    if bh < 2 or bw < 2:
        return layer
    h, w = layer.shape[:2]
    crop = layer[y0:y1, x0:x1]
    gy = np.arange(h) - y0
    gx = np.arange(w) - x0
    if edge_mode == "clamp":
        sy = np.clip(gy, 0, bh - 1)
        sx = np.clip(gx, 0, bw - 1)
    elif edge_mode == "repeat":
        sy = np.mod(gy, bh)
        sx = np.mod(gx, bw)
    else:  # mirror (Alight Motion Tiles + Mirror!)
        py = np.mod(gy, 2 * bh)
        sy = np.where(py < bh, py, 2 * bh - 1 - py)
        px = np.mod(gx, 2 * bw)
        sx = np.where(px < bw, px, 2 * bw - 1 - px)
    filled = crop[np.ix_(sy, sx)]
    out = layer.copy()
    mask = (~valid)[..., None]
    out = np.where(mask, filled, out)
    return out

def render_frame_linear(
    graph: CompiledGraph,
    t: float,
    scale: float = 1.0,
    audio_track: Optional[AudioFeatureTrack] = None,
) -> np.ndarray:
    """Render global time t including active scene-to-scene transitions (whip, dissolve, hard_cut)."""
    for tr in graph.program.transitions:
        if tr.t0 <= t <= tr.t1 and tr.t1 > tr.t0:
            tau = (t - tr.t0) / (tr.t1 - tr.t0)
            fb_a = _render_scene_linear(graph, tr.from_scene, t, scale=scale, audio_track=audio_track)
            fb_b = _render_scene_linear(graph, tr.to_scene, t, scale=scale, audio_track=audio_track)
            if tr.kind == "trans.dissolve":
                w = float(eval_curve(CURVE_PRESETS["editorial"], tau).p)
                return fb_a * (1.0 - w) + fb_b * w
            if tr.kind == "trans.whip":
                direction = str(tr.props.get("dir", "L")).upper()
                sign = -1.0 if direction == "L" else 1.0
                width = fb_a.shape[1]
                span_s = max(0.05, float(tr.t1 - tr.t0))
                fps_w = max(1, graph.canvas.fps)
                if tau < 0.5:
                    j = eval_momentum_whip_half(CURVE_PRESETS["whip"], tau * 2.0, "A")
                    shift = int(round(sign * j.p * width))
                    out = np.zeros_like(fb_a)
                    if shift < 0:
                        s = min(width, -shift)
                        if s < width:
                            out[:, : width - s] = fb_a[:, s:]
                    else:
                        s = min(width, shift)
                        if s < width:
                            out[:, s:] = fb_a[:, : width - s]
                    whip_vx = sign * float(j.v) * (width / (span_s * 0.5)) / float(fps_w)
                    whip_vx = max(-width * 0.18, min(width * 0.18, whip_vx))
                    return _apply_layer_motion_blur(out, whip_vx, 0.0)
                j = eval_momentum_whip_half(CURVE_PRESETS["whip"], (tau - 0.5) * 2.0, "B")
                shift = int(round(-sign * (1.0 - j.p) * width))
                out = np.zeros_like(fb_b)
                if shift < 0:
                    s = min(width, -shift)
                    if s < width:
                        out[:, : width - s] = fb_b[:, s:]
                else:
                    s = min(width, shift)
                    if s < width:
                        out[:, s:] = fb_b[:, : width - s]
                whip_vx = sign * float(j.v) * (width / (span_s * 0.5)) / float(fps_w)
                whip_vx = max(-width * 0.18, min(width * 0.18, whip_vx))
                return _apply_layer_motion_blur(out, whip_vx, 0.0)

    scene_id, _ = graph.scene_at(t)
    sc = graph.program.scenes.get(scene_id)
    if sc is not None and "overlap" in sc.props:
        ov = max(0.0, float(sc.props["overlap"]))
        if ov > 1e-4 and sc.start_time <= t < sc.start_time + ov:
            order = graph.program.scene_order
            if scene_id in order:
                idx_s = order.index(scene_id)
                if idx_s > 0:
                    prev_sid = order[idx_s - 1]
                    fb_prev = _render_scene_linear(graph, prev_sid, t, scale=scale, audio_track=audio_track)
                    fb_cur = _render_scene_linear(graph, scene_id, t, scale=scale, audio_track=audio_track)
                    w_ov = (t - sc.start_time) / ov
                    return fb_prev * (1.0 - w_ov) + fb_cur * w_ov
    return _render_scene_linear(graph, scene_id, t, scale=scale, audio_track=audio_track)


def render_frame_linear_shutter(
    graph: CompiledGraph,
    t: float,
    scale: float = 1.0,
    audio_track: Optional[AudioFeatureTrack] = None,
    shutter_angle_deg: float = 180.0,
    samples: int = 5,
    shutter_phase: float = -0.5,
    echo_count: int = 0,
    echo_decay: float = 0.65,
    echo_dt: float = 0.033,
) -> np.ndarray:
    """Hybrid True Shutter Motion Blur & Linear-Light Sub-Frame Accumulator (KINE v9.0).

    Integrates sub-frames across `[t + phase*dt, t + (phase+1)*dt]` where
    `dt = (shutter_angle_deg / 360.0) / fps` using normalized trapezoidal weights
    directly in linear premultiplied RGBA32F space. Preserves curved trajectories,
    rotational arc smears, and deformable path/puppet motion without sRGB darkening.
    """
    fps = max(1.0, float(graph.canvas.fps))
    shutter_deg = max(0.0, min(360.0, float(shutter_angle_deg)))
    n_samp = max(1, min(32, int(samples)))

    if shutter_deg <= 1e-3 or n_samp <= 1:
        acc = render_frame_linear(graph, t, scale=scale, audio_track=audio_track)
    else:
        dt_shutter = (shutter_deg / 360.0) / fps
        t_start = t + float(shutter_phase) * dt_shutter
        # Symmetric raised-cosine (Hann-like) shutter kernel for smooth optical rolloff
        acc = None
        w_sum = 0.0
        for i in range(n_samp):
            u = (i + 0.5) / float(n_samp)
            ti = max(0.0, t_start + u * dt_shutter)
            w = 0.5 - 0.5 * math.cos(2.0 * math.pi * u)
            w = max(0.25, w)
            sub = render_frame_linear(graph, ti, scale=scale, audio_track=audio_track)
            if acc is None:
                acc = sub * np.float32(w)
            else:
                acc += sub * np.float32(w)
            w_sum += w
        if acc is not None and w_sum > 1e-9:
            acc *= np.float32(1.0 / w_sum)
        else:
            acc = render_frame_linear(graph, t, scale=scale, audio_track=audio_track)

    n_echo = max(0, min(16, int(echo_count)))
    if n_echo > 0 and echo_dt > 1e-4:
        decay = max(0.05, min(0.98, float(echo_decay)))
        out = acc.copy()
        w_tot = 1.0
        for k in range(1, n_echo + 1):
            te = max(0.0, t - k * float(echo_dt))
            wk = decay ** k
            sub_e = render_frame_linear(graph, te, scale=scale, audio_track=audio_track)
            out += sub_e * np.float32(wk)
            w_tot += wk
        acc = out * np.float32(1.0 / max(1e-9, w_tot))

    return np.nan_to_num(acc, nan=0.0, posinf=0.0, neginf=0.0).astype(np.float32, copy=False)


def render_frame_rgb8(
    graph: CompiledGraph,
    t: float,
    scale: float = 1.0,
    audio_track: Optional[AudioFeatureTrack] = None,
) -> np.ndarray:
    """Render global time t to retired sRGB uint8 (H, W, 3) with world-space IGN dithering."""
    fb = render_frame_linear(graph, t, scale=scale, audio_track=audio_track)
    if _C_LIB is not None:
        h, w, _ = fb.shape
        out = np.empty((h, w, 3), dtype=np.uint8)
        fb_c = np.ascontiguousarray(fb, dtype=np.float32)
        _C_LIB.kine_retire_srgb8_dither(fb_c.ctypes.data, out.ctypes.data, int(w), int(h), 0, 0)
        return out
    return retire_linear_rgba_to_srgb8(fb)


render_frame_srgb8 = render_frame_rgb8
