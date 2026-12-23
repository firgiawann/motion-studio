"""KINE v5 HTML/CSS Static Element Engine (Element-Only Design Rasterizer).

Renders static HTML/CSS visual elements (UI cards, phone mockups, styled typography,
widgets, badges, inline SVGs) into transparent, linear-light premultiplied RGBA32F
sprites for KINE's native motion, easing, parenting, clipping, camera, and FX pipeline.

Strict Separation of Concerns:
- HTML/CSS is ONLY used to author and rasterize static visual elements.
- All animation, curves (longtail/bezier/spring), additive/multiplicative tracks,
  parenting, clipping, motion blur, camera, FX, and audio remain 100% KINE.
"""

from __future__ import annotations

import hashlib
import html as html_lib
import os
import re
from pathlib import Path
from collections import OrderedDict
from typing import Any, Dict, Optional, Tuple

import numpy as np

from .color import srgb_to_linear

# In-memory sprite cache: sha256_key -> premultiplied linear RGBA32F ndarray (H, W, 4)
_MAX_SPRITE_MEM_CACHE = 64
_SPRITE_MEM_CACHE: "OrderedDict[str, np.ndarray]" = OrderedDict()


def _lru_put(key: str, arr: np.ndarray) -> None:
    _SPRITE_MEM_CACHE[key] = arr
    _SPRITE_MEM_CACHE.move_to_end(key)
    while len(_SPRITE_MEM_CACHE) > _MAX_SPRITE_MEM_CACHE:
        _SPRITE_MEM_CACHE.popitem(last=False)

_VAR_RE = re.compile(r"\{\{\s*([A-Za-z0-9_]+)\s*\}\}")

_BASE_RESET_CSS = """
@page {
  size: __PAGE_W__px __PAGE_H__px;
  margin: 0;
}
*, *::before, *::after {
  box-sizing: border-box;
}
html, body {
  width: __PAGE_W__px;
  height: __PAGE_H__px;
  margin: 0;
  padding: 0;
  background: transparent !important;
  overflow: hidden;
  -webkit-font-smoothing: antialiased;
}
.kine-html-stage {
  position: relative;
  width: __PAGE_W__px;
  height: __PAGE_H__px;
  padding: __PAD__px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
}
.kine-html-box {
  position: relative;
  width: __BOX_W__px;
  height: __BOX_H__px;
  display: flex;
  align-items: center;
  justify-content: center;
}
"""


def substitute_html_vars(
    markup: str,
    props: Dict[str, Any],
    raw_txt: bool = False,
) -> str:
    """Substitute {{txt}}, {{fill}}, and {{key}} (from v_key=... entity props) in HTML/CSS."""
    if "{{" not in markup:
        return markup

    values: Dict[str, str] = {}
    if "txt" in props and props["txt"] is not None:
        raw_val = str(props["txt"])
        values["txt"] = raw_val if raw_txt else html_lib.escape(raw_val)
    if "fill" in props and props["fill"] is not None:
        values["fill"] = str(props["fill"])
    if "stroke" in props and props["stroke"] is not None:
        values["stroke"] = str(props["stroke"])
    _RESERVED_HTML_KEYS = frozenset({
        "template", "tpl", "src", "html", "css", "pad", "oversample", "raw_txt",
        "pos", "box", "scale", "rot", "piv", "z", "opacity", "visible", "fixed",
        "parent", "clip", "pin", "pin_u", "pin_orient", "pin_offset",
        "waypoints", "waypoints_t", "waypoints_orient", "parallax", "reveal",
        "shadow", "blend", "matte", "matte_mode", "wiggle", "follow_through",
        "squash_stretch", "exp_scale", "inherit_opacity",
    })
    for k, v in props.items():
        if v is None or k.startswith("_") or k in _RESERVED_HTML_KEYS or k.startswith("v_"):
            continue
        if isinstance(v, (str, int, float, bool)):
            sval = str(v)
            values.setdefault(k, sval if raw_txt else html_lib.escape(sval))
    for k, v in props.items():
        if k.startswith("v_") and v is not None:
            vname = k[2:]
            sval = str(v)
            values[vname] = sval if raw_txt else html_lib.escape(sval)

    def _repl(m: re.Match[str]) -> str:
        key = m.group(1)
        return values.get(key, m.group(0))

    return _VAR_RE.sub(_repl, markup)


def build_html_document(
    body_html: str,
    global_css: str,
    local_css: str,
    box_w_css: float,
    box_h_css: float,
    pad_css: float = 0.0,
) -> str:
    """Wrap an HTML fragment and CSS into a deterministic fixed-size transparent document."""
    bw = max(1.0, float(box_w_css))
    bh = max(1.0, float(box_h_css))
    pad = max(0.0, float(pad_css))
    pw = bw + 2.0 * pad
    ph = bh + 2.0 * pad

    reset = (
        _BASE_RESET_CSS.replace("__PAGE_W__", f"{pw:.3f}")
        .replace("__PAGE_H__", f"{ph:.3f}")
        .replace("__BOX_W__", f"{bw:.3f}")
        .replace("__BOX_H__", f"{bh:.3f}")
        .replace("__PAD__", f"{pad:.3f}")
    )

    # If user passed a full <html> document, inject @page transparency rule into <head>
    lower = body_html.lstrip().lower()
    if lower.startswith("<!doctype") or lower.startswith("<html"):
        inject = f"<style>{reset}\n{global_css}\n{local_css}</style>"
        if "</head>" in body_html:
            return body_html.replace("</head>", f"{inject}</head>", 1)
        return f"{inject}\n{body_html}"

    return (
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        f"<style>{reset}\n{global_css}\n{local_css}</style>"
        "</head><body>"
        f"<div class='kine-html-stage'><div class='kine-html-box'>{body_html}</div></div>"
        "</body></html>"
    )


def _rasterize_weasyprint_rgba8(doc_html: str, target_w_px: int, target_h_px: int, page_w_css: float) -> np.ndarray:
    """Rasterize HTML/CSS document to sRGB RGBA8 uint8 ndarray using WeasyPrint + pypdfium2."""
    import pypdfium2 as pdfium
    import weasyprint

    pdf_bytes = weasyprint.HTML(string=doc_html).write_pdf()
    pdf = pdfium.PdfDocument(pdf_bytes)
    try:
        page = pdf[0]
        # PDF points are 72 dpi; CSS px are 96 dpi -> 1 CSS px = 0.75 pt
        pt_w = float(page.get_width())
        scale = float(target_w_px) / max(1e-3, pt_w)
        bmp = page.render(scale=scale, fill_color=(0, 0, 0, 0))
        pil_img = bmp.to_pil().convert("RGBA")
        if pil_img.size != (target_w_px, target_h_px):
            from PIL import Image

            pil_img = pil_img.resize((target_w_px, target_h_px), Image.Resampling.LANCZOS)
        return np.asarray(pil_img, dtype=np.uint8)
    finally:
        pdf.close()


def _rasterize_fallback_rgba8(body_html: str, target_w_px: int, target_h_px: int) -> np.ndarray:
    """Graceful pure-Pillow fallback when WeasyPrint is unavailable in a minimal environment."""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (target_w_px, target_h_px), (28, 32, 42, 220))
    draw = ImageDraw.Draw(img)
    draw.rectangle([1, 1, max(1, target_w_px - 2), max(1, target_h_px - 2)], outline=(148, 163, 184, 255), width=2)
    plain = re.sub(r"<[^>]+>", " ", body_html).strip()
    if plain:
        draw.text((12, 12), plain[:80], fill=(241, 245, 249, 255))
    return np.asarray(img, dtype=np.uint8)


def render_html_sprite_linear(
    body_html: str,
    box_w_anc: float,
    box_h_anc: float,
    px_per_anc: float,
    global_css: str = "",
    local_css: str = "",
    pad_anc: float = 0.0,
    oversample: float = 1.5,
    cache_dir: Optional[Path] = None,
    effective_scale: float = 1.0,
    max_px: int = 2560,
) -> np.ndarray:
    """Render static HTML/CSS element into premultiplied linear-light RGBA32F sprite.

    1 CSS px maps 1:1 to 1 KINE ANC-1000 unit, rasterized at
    `px_per_anc * oversample * quantized_effective_scale` and clamped to `max_px`
    to preserve sharpness on zoom-in while preventing OOM on wide bleed layers.
    """
    bw = max(1.0, float(box_w_anc))
    bh = max(1.0, float(box_h_anc))
    pad = max(0.0, float(pad_anc))
    osamp = max(1.0, min(3.0, float(oversample)))
    # Quantize scale to 0.5x buckets >= 1.0 so smooth zooms reuse cached sprites without re-rasterizing every frame
    eff_s = max(1.0, min(4.0, float(effective_scale)))
    q_scale = max(1.0, round(eff_s * 2.0) / 2.0)

    total_w_anc = bw + 2.0 * pad
    total_h_anc = bh + 2.0 * pad
    raw_w = total_w_anc * px_per_anc * osamp * q_scale
    raw_h = total_h_anc * px_per_anc * osamp * q_scale
    cap = max(64, int(max_px))
    max_dim = max(raw_w, raw_h, 1.0)
    if max_dim > cap:
        shrink = cap / max_dim
        raw_w *= shrink
        raw_h *= shrink
    target_w_px = max(2, int(round(raw_w)))
    target_h_px = max(2, int(round(raw_h)))

    doc_html = build_html_document(
        body_html=body_html,
        global_css=global_css,
        local_css=local_css,
        box_w_css=bw,
        box_h_css=bh,
        pad_css=pad,
    )

    key_src = f"v2|{target_w_px}x{target_h_px}|{doc_html}".encode("utf-8")
    cache_key = hashlib.sha256(key_src).hexdigest()[:24]

    cached = _SPRITE_MEM_CACHE.get(cache_key)
    if cached is not None:
        _SPRITE_MEM_CACHE.move_to_end(cache_key)
        return cached

    disk_path: Optional[Path] = None
    if cache_dir is not None:
        try:
            cache_dir.mkdir(parents=True, exist_ok=True)
            disk_path = cache_dir / f"html_{cache_key}.npy"
            if disk_path.exists():
                arr = np.load(str(disk_path))
                if arr.dtype == np.float32 and arr.ndim == 3 and arr.shape[2] == 4:
                    _lru_put(cache_key, arr)
                    return arr
        except OSError:
            disk_path = None

    try:
        rgba8 = _rasterize_weasyprint_rgba8(doc_html, target_w_px, target_h_px, total_w_anc)
    except ImportError:
        rgba8 = _rasterize_fallback_rgba8(body_html, target_w_px, target_h_px)

    rgba_f = rgba8.astype(np.float32) * (1.0 / 255.0)
    rgb_lin = srgb_to_linear(rgba_f[..., :3])
    alpha = rgba_f[..., 3:4]
    premul = np.empty_like(rgba_f, dtype=np.float32)
    premul[..., :3] = rgb_lin * alpha
    premul[..., 3:4] = alpha

    _lru_put(cache_key, premul)
    if disk_path is not None:
        try:
            tmp_path = disk_path.with_suffix(".tmp.npy")
            np.save(str(tmp_path), premul)
            os.replace(str(tmp_path), str(disk_path))
        except OSError:
            pass

    return premul


def get_html_sprite_stats(sprite: np.ndarray) -> Dict[str, Any]:
    """Compute alpha coverage, opaque normalized bounding box, and mean linear luminance for QA."""
    if sprite.ndim != 3 or sprite.shape[2] != 4 or sprite.size == 0:
        return {"alpha_coverage": 0.0, "opaque_bbox_norm": (0.0, 0.0, 0.0, 0.0), "mean_luma": 0.0}
    alpha = sprite[..., 3]
    mask = alpha > 0.25
    cov = float(np.mean(mask))
    if not np.any(mask):
        return {"alpha_coverage": 0.0, "opaque_bbox_norm": (0.0, 0.0, 0.0, 0.0), "mean_luma": 0.0}
    ys, xs = np.nonzero(mask)
    h, w = alpha.shape
    bbox = (
        float(xs.min()) / max(1, w),
        float(ys.min()) / max(1, h),
        float(xs.max() + 1) / max(1, w),
        float(ys.max() + 1) / max(1, h),
    )
    a_safe = np.maximum(alpha[mask], 1e-4)
    rgb = sprite[mask, :3] / a_safe[:, None]
    luma = float(np.mean(0.2126 * rgb[:, 0] + 0.7152 * rgb[:, 1] + 0.0722 * rgb[:, 2]))
    return {"alpha_coverage": round(cov, 4), "opaque_bbox_norm": bbox, "mean_luma": round(luma, 4)}


def clear_html_sprite_cache() -> None:
    """Clear in-memory HTML sprite cache (primarily for tests)."""
    _SPRITE_MEM_CACHE.clear()
    _MIP_CACHE.clear()

_MIP_CACHE: "OrderedDict[int, Tuple[np.ndarray, np.ndarray]]" = OrderedDict()
_MAX_MIP_CACHE = 64


def select_sprite_mip(sprite: np.ndarray, dst_w_px: float, dst_h_px: float) -> np.ndarray:
    """Return a pre-filtered 1/2x or 1/4x linear-light mip level when downscaling large bleed sprites.

    Prevents L3 cache thrashing and thin-stroke shimmer when blitting 2000px+ HTML/SVG layers onto 576p/720p frames.
    """
    sh, sw, _ = sprite.shape
    ratio = max(sh / max(1.0, dst_h_px), sw / max(1.0, dst_w_px))
    if ratio < 1.95 or sh < 128 or sw < 128:
        return sprite
    sid = id(sprite)
    mips = _MIP_CACHE.get(sid)
    if mips is None:
        # 2x2 box filter in premultiplied linear-light (exact energy conservation)
        h2, w2 = (sh // 2) * 2, (sw // 2) * 2
        m1 = 0.25 * (
            sprite[0:h2:2, 0:w2:2]
            + sprite[0:h2:2, 1:w2:2]
            + sprite[1:h2:2, 0:w2:2]
            + sprite[1:h2:2, 1:w2:2]
        )
        m1 = np.ascontiguousarray(m1, dtype=np.float32)
        if m1.shape[0] >= 64 and m1.shape[1] >= 64:
            h4, w4 = (m1.shape[0] // 2) * 2, (m1.shape[1] // 2) * 2
            m2 = 0.25 * (
                m1[0:h4:2, 0:w4:2]
                + m1[0:h4:2, 1:w4:2]
                + m1[1:h4:2, 0:w4:2]
                + m1[1:h4:2, 1:w4:2]
            )
            m2 = np.ascontiguousarray(m2, dtype=np.float32)
        else:
            m2 = m1
        mips = (m1, m2)
        _MIP_CACHE[sid] = mips
        _MIP_CACHE.move_to_end(sid)
        while len(_MIP_CACHE) > _MAX_MIP_CACHE:
            _MIP_CACHE.popitem(last=False)
    else:
        _MIP_CACHE.move_to_end(sid)
    return mips[1] if ratio >= 3.85 else mips[0]
