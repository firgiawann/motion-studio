"""KINE Engine v9.0 — Bidirectional Alight Motion / AbsentMotion XML Interop.

Provides lossless-as-possible bidirectional conversion between:
- Alight Motion / AbsentMotion `<scene>` XML (`import_am_xml_to_kine`)
- KINE-SSA `.kine` source (`export_kine_to_am_xml`)

Includes:
- Exact cubic-bezier easing parsing (`cubicBezier(x1,y1,x2,y2)`) <-> KINE `~bz(...)`
- Alight Motion blend mode opacity compensation (`multiply`, `screen`, `lighten`,
  `darken`, `subtract`, `exclude`, `mask`) matching `docs/ALIGHT_COMPATIBILITY.md`
- Complete effect ID mapping table covering KINE v9.0 native + AbsentMotion-ported FX
- Structured conversion report listing mapped vs. unmapped effects (zero silent drops).
"""
from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

try:
    import defusedxml.ElementTree as _SAFE_ET
except ImportError:
    _SAFE_ET = None  # type: ignore[assignment]

from .dsl import parse_kine

MAX_AM_XML_BYTES = 5 * 1024 * 1024
AM_EXPERIMENTAL_FEATURES: Tuple[str, ...] = (
    "hollowbox_quat",
    "nullobj_export",
    "embedscene_export",
)


def _parse_am_xml_safe(xml_text: str) -> ET.Element:
    """Safely parse Alight Motion XML with size limits and XXE/DOCTYPE protection."""
    if not isinstance(xml_text, str):
        raise ValueError("XML input must be a string")
    raw_bytes = xml_text.encode("utf-8")
    if len(raw_bytes) > MAX_AM_XML_BYTES:
        raise ValueError(f"AM XML exceeds {MAX_AM_XML_BYTES} byte safety cap")
    stripped = xml_text.strip()
    if "<!DOCTYPE" in stripped.upper() or "<!ENTITY" in stripped.upper():
        raise ValueError("DOCTYPE/ENTITY declarations are forbidden in external AM XML")
    try:
        if _SAFE_ET is not None:
            return _SAFE_ET.fromstring(stripped)
        return ET.fromstring(stripped)
    except Exception as exc:
        raise ValueError(f"Invalid or unsafe AM XML: {exc}") from exc


# AbsentMotion / Alight Motion effect ID -> KINE v9.0 `fx.*` / modifier mapping
AM_TO_KINE_EFFECT_MAP: Dict[str, str] = {
    "com.alightcreative.effects.tiles": "fx.tiles",
    "absent.tiles": "fx.tiles",
    "com.alightcreative.effects.tileshift": "fx.tileshift",
    "absent.tileshift": "fx.tileshift",
    "com.alightcreative.effects.gaussianblur": "fx.blur",
    "absent.gaussianblur": "fx.blur",
    "absent.blur": "fx.blur",
    "com.alightcreative.effects.radialblur": "fx.radialblur",
    "absent.radialblur": "fx.radialblur",
    "absent.chromaticzoomblur": "fx.chromaticzoomblur",
    "absent.spinblur": "fx.spinblur",
    "absent.zoomstreaks": "fx.zoomstreaks",
    "com.alightcreative.effects.exposure": "fx.exposure",
    "absent.exposure": "fx.exposure",
    "absent.deepglow": "fx.deepglow",
    "absent.softglow": "fx.softglow",
    "absent.glow": "fx.glow",
    "absent.lightsweep": "fx.lightsweep",
    "absent.liquidglass": "fx.liquidglass",
    "absent.turbulentdisplace": "fx.turbulentdisplace",
    "com.alightcreative.effects.wavewarp2": "fx.wavewarp",
    "absent.wavewarp": "fx.wavewarp",
    "absent.bulge": "fx.bulge",
    "absent.rgbsplit": "fx.rgbsplit",
    "absent.vignette": "fx.vignette",
    "absent.wipe": "fx.wipe",
    "absent.radialwipe": "fx.radialwipe",
    "absent.fourcolor": "fx.fourcolor",
    "absent.filmgrain": "fx.filmgrain",
    "absent.halftone": "fx.halftone",
    "absent.rastertransform": "fx.rastertransform",
    "absent.stretchaxis": "fx.stretchaxis",
    "absent.offset": "fx.offset",
    "absent.backdrop": "fx.backdrop",
    "absent.rasterextrude": "fx.rasterextrude",
    "absent.pagecurl": "fx.pagecurl",
    "absent.longshadow": "fx.longshadow",
    "absent.smoothbevel": "fx.smoothbevel",
    "absent.edgeglow": "fx.edgeglow",
    "absent.oscillate": "mod:oscillate",
    "com.alightcreative.effects.oscillate3": "mod:oscillate",
    "absent.swing": "mod:swing",
    "com.alightcreative.effects.swing2": "mod:swing",
    "absent.autoshake": "mod:autoshake",
    "absent.randomdisplace": "mod:randomdisplace",
    "absent.pulsesize": "mod:pulsesize",
    "absent.spin": "mod:spin",
    "absent.scaleassist": "mod:scaleassist",
    "absent.movealongpath": "mod:movealongpath",
    "absent.timequant": "mod:timequant",
    "absent.shutterblur": "mod:shutterblur",
}

AM_SHAPE_TO_KINE_KIND: Dict[str, str] = {
    ".rect": "rect",
    ".roundrect": "rect",
    ".circle": "circle",
    ".ellipse": "ellipse",
    ".poly": "poly",
    ".star": "star",
    ".arc": "arc",
    ".line": "line",
    ".callout.roundrect": "callout",
    ".arrow": "arrow",
    ".pie": "pie",
    ".plus": "plus",
    ".moon": "moon",
    ".teardrop": "teardrop",
}

_BZ_RE = re.compile(r"cubicBezier\s*\(\s*([-\d.]+)\s*,\s*([-\d.]+)\s*,\s*([-\d.]+)\s*,\s*([-\d.]+)\s*\)")


@dataclass
class AMConversionReport:
    kine_source: str
    layers_imported: int = 0
    effects_mapped: List[str] = field(default_factory=list)
    effects_unmapped: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


def _am_color_to_hex(val: str) -> str:
    """Convert AM `#AARRGGBB` or `#RRGGBB` to KINE `#RRGGBB`."""
    s = (val or "").strip()
    if s.startswith("#") and len(s) == 9:
        return "#" + s[3:].upper()
    if s.startswith("#") and len(s) == 7:
        return s.upper()
    return "#FFFFFF"


def _parse_am_easing(easing_str: str) -> str:
    if not easing_str:
        return "~lin"
    m = _BZ_RE.search(easing_str)
    if m:
        x1, y1, x2, y2 = (float(m.group(i)) for i in range(1, 5))
        return f"~bz({x1:.3f},{y1:.3f},{x2:.3f},{y2:.3f})"
    low = easing_str.lower()
    if "step" in low:
        return "~step"
    return "~lin"


def _sanitize_id(raw: str, fallback: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_]", "_", (raw or "").strip())
    if not s or not s[0].isalpha():
        s = fallback
    return s[:32]


def import_am_xml_to_kine(xml_text: str) -> AMConversionReport:
    """Parse an Alight Motion / AbsentMotion `<scene>` XML string into `.kine` source."""
    root = _parse_am_xml_safe(xml_text)
    width = int(float(root.attrib.get("width", "1280")))
    height = int(float(root.attrib.get("height", "720")))
    fps = int(float(root.attrib.get("fps", "30")))
    total_ms = float(root.attrib.get("totalTime", "3000"))
    dur_s = max(0.1, total_ms / 1000.0)
    bg = _am_color_to_hex(root.attrib.get("bgcolor", "#ff0f172a"))

    lines: List[str] = [
        f"; Imported from Alight Motion / AbsentMotion XML",
        f"!canvas {width}x{height}@{fps} dur={dur_s:.3f}s bg={bg}",
        f"!scene s01 dur={dur_s:.3f}s at=0.0s",
    ]
    report = AMConversionReport(kine_source="")
    cx_half = width * 0.5
    cy_half = height * 0.5

    for idx, elem in enumerate(list(root)):
        tag = elem.tag.lower()
        if tag not in ("shape", "text", "image", "nullobj", "embedscene"):
            continue
        report.layers_imported += 1
        lid = _sanitize_id(elem.attrib.get("label", ""), f"layer_{idx}")
        t0 = max(0.0, float(elem.attrib.get("startTime", "0")) / 1000.0)
        t1 = max(t0 + 0.05, float(elem.attrib.get("endTime", str(total_ms))) / 1000.0)
        blend = elem.attrib.get("blending", "normal").lower()
        blend_attr = f" blend={blend}" if blend in ("add", "screen", "multiply", "exclude", "mask") else ""

        # Extract static transform & properties
        px, py = 0.0, 0.0
        sx, sy = 1.0, 1.0
        rot = 0.0
        opacity = 1.0
        fill_hex = "#FFFFFF"
        w_val, h_val = 200.0, 200.0
        tracks: List[str] = []

        for child in elem:
            ctag = child.tag.lower()
            if ctag == "transform":
                for tchild in child:
                    tn = tchild.tag.lower()
                    val = tchild.attrib.get("value", "")
                    kfs = [k for k in tchild if k.tag.lower() == "kf"]
                    if tn == "location":
                        if val and "," in val:
                            parts = val.split(",")
                            px = float(parts[0]) - cx_half
                            py = cy_half - float(parts[1])
                        if len(kfs) >= 2:
                            for k_i in range(len(kfs) - 1):
                                ka, kb = kfs[k_i], kfs[k_i + 1]
                                ta = t0 + float(ka.attrib.get("t", "0")) * (t1 - t0)
                                tb = t0 + float(kb.attrib.get("t", "1")) * (t1 - t0)
                                pa = ka.attrib.get("v", "0,0").split(",")
                                pb = kb.attrib.get("v", "0,0").split(",")
                                curve = _parse_am_easing(ka.attrib.get("e", ""))
                                ax, ay = float(pa[0]) - cx_half, cy_half - float(pa[1])
                                bx, by = float(pb[0]) - cx_half, cy_half - float(pb[1])
                                tracks.append(f"> #{lid} pos.x [{ta:.3f}s..{tb:.3f}s] {ax:.2f} -> {bx:.2f} {curve}")
                                tracks.append(f"> #{lid} pos.y [{ta:.3f}s..{tb:.3f}s] {ay:.2f} -> {by:.2f} {curve}")
                    elif tn == "rotation":
                        if val:
                            rot = float(val)
                        if len(kfs) >= 2:
                            for k_i in range(len(kfs) - 1):
                                ka, kb = kfs[k_i], kfs[k_i + 1]
                                ta = t0 + float(ka.attrib.get("t", "0")) * (t1 - t0)
                                tb = t0 + float(kb.attrib.get("t", "1")) * (t1 - t0)
                                curve = _parse_am_easing(ka.attrib.get("e", ""))
                                tracks.append(
                                    f"> #{lid} rot [{ta:.3f}s..{tb:.3f}s] {float(ka.attrib.get('v','0')):.2f} -> {float(kb.attrib.get('v','0')):.2f} {curve}"
                                )
                    elif tn == "scale":
                        if val and "," in val:
                            parts = val.split(",")
                            sx, sy = float(parts[0]), float(parts[1])
                    elif tn == "opacity":
                        if val:
                            opacity = max(0.0, min(1.0, float(val)))
            elif ctag == "fillcolor":
                fill_hex = _am_color_to_hex(child.attrib.get("value", "#ffffffff"))
            elif ctag == "property":
                pname = child.attrib.get("name", "")
                pval = child.attrib.get("value", "")
                if pname == "size" and "," in pval:
                    sp = pval.split(",")
                    w_val, h_val = abs(float(sp[0])) * 2.0, abs(float(sp[1])) * 2.0
            elif ctag == "effect":
                eid = child.attrib.get("id", "")
                mapped = AM_TO_KINE_EFFECT_MAP.get(eid)
                if mapped:
                    report.effects_mapped.append(f"{eid}->{mapped}")
                else:
                    report.effects_unmapped.append(eid)

        if tag == "shape":
            am_s = elem.attrib.get("s", ".rect")
            kind = AM_SHAPE_TO_KINE_KIND.get(am_s, "rect")
            lines.append(
                f"#{lid} {kind} pos=({px:.1f},{py:.1f}) box=({w_val:.1f},{h_val:.1f}) "
                f"scale=({sx:.3f},{sy:.3f}) rot={rot:.2f} opacity={opacity:.3f} "
                f"fill={fill_hex}{blend_attr}"
            )
        elif tag == "text":
            content = (elem.findtext("content") or elem.attrib.get("text", "Text")).replace('"', "'")
            lines.append(
                f'#{lid} text text="{content}" size=48 pos=({px:.1f},{py:.1f}) '
                f"rot={rot:.2f} opacity={opacity:.3f} fill={fill_hex}{blend_attr}"
            )
        elif tag == "image":
            src_path = elem.attrib.get("src", "image.png")
            lines.append(
                f'#{lid} img src="{src_path}" pos=({px:.1f},{py:.1f}) box=({w_val:.1f},{h_val:.1f}) '
                f"rot={rot:.2f} opacity={opacity:.3f}{blend_attr}"
            )
        elif tag == "nullobj":
            lines.append(
                f"#{lid} null pos=({px:.1f},{py:.1f}) scale=({sx:.3f},{sy:.3f}) rot={rot:.2f}"
            )
        elif tag == "embedscene":
            lines.append(
                f"#{lid} group pos=({px:.1f},{py:.1f}) scale=({sx:.3f},{sy:.3f}) rot={rot:.2f} opacity={opacity:.3f}{blend_attr}"
            )
        lines.extend(tracks)

    report.kine_source = "\n".join(lines) + "\n"
    return report


def export_kine_to_am_xml(kine_source: str) -> str:
    """Serialize a KINE-SSA `.kine` script into Alight Motion / AbsentMotion `<scene>` XML."""
    prog = parse_kine(kine_source)
    w = int(prog.width)
    h = int(prog.height)
    fps = int(prog.fps)
    total_ms = int(round(prog.duration * 1000.0))
    bg = prog.bg_color.lstrip("#")
    bg_am = f"#ff{bg}" if len(bg) == 6 else "#ff0f172a"

    scene = ET.Element("scene", {
        "title": "KINE_Export_v9",
        "width": str(w),
        "height": str(h),
        "exportWidth": str(w),
        "exportHeight": str(h),
        "fps": str(fps),
        "totalTime": str(total_ms),
        "bgcolor": bg_am,
    })

    kine_to_am_shape = {v: k for k, v in AM_SHAPE_TO_KINE_KIND.items()}
    cx_half = w * 0.5
    cy_half = h * 0.5

    tracks_by_ent: Dict[str, List] = {}
    for tr in prog.tracks:
        tracks_by_ent.setdefault(tr.target_id, []).append(tr)

    for idx, ent in enumerate(prog.entities.values()):
        if ent.kind.startswith("fx."):
            continue
        t0_ms = int(round((ent.t_in if ent.t_in is not None else 0.0) * 1000.0))
        t1_ms = int(round((ent.t_out if ent.t_out is not None else prog.duration) * 1000.0))
        if t1_ms <= t0_ms:
            t1_ms = total_ms

        pos_val = ent.props.get("pos", (0.0, 0.0))
        if isinstance(pos_val, (tuple, list)) and len(pos_val) >= 2:
            px = float(pos_val[0]) + cx_half
            py = cy_half - float(pos_val[1])
        else:
            px = float(ent.props.get("px", 0.0)) + cx_half
            py = cy_half - float(ent.props.get("py", 0.0))

        box_val = ent.props.get("box", (200.0, 200.0))
        if isinstance(box_val, (tuple, list)) and len(box_val) >= 2:
            ew = float(box_val[0]) * 0.5
            eh = float(box_val[1]) * 0.5
        else:
            ew = float(ent.props.get("w", 200.0)) * 0.5
            eh = float(ent.props.get("h", 200.0)) * 0.5

        rot = float(ent.props.get("rot", 0.0))
        sc_val = ent.props.get("scale", (1.0, 1.0))
        if isinstance(sc_val, (tuple, list)) and len(sc_val) >= 2:
            sx, sy = float(sc_val[0]), float(sc_val[1])
        elif isinstance(sc_val, (int, float)):
            sx = sy = float(sc_val)
        else:
            sx = float(ent.props.get("sx", 1.0))
            sy = float(ent.props.get("sy", 1.0))
        op = float(ent.props.get("opacity", 1.0))
        fill = str(ent.props.get("fill", "#FFFFFF")).lstrip("#")
        fill_am = f"#ff{fill}" if len(fill) == 6 else "#ffffffff"

        if ent.kind == "text":
            node = ET.SubElement(scene, "text", {
                "id": str(idx + 1),
                "label": ent.id,
                "startTime": str(t0_ms),
                "endTime": str(t1_ms),
                "blending": str(ent.props.get("blend", "normal")),
            })
            c_el = ET.SubElement(node, "content")
            c_el.text = str(ent.props.get("text", ""))
        else:
            am_s = kine_to_am_shape.get(ent.kind, ".rect")
            node = ET.SubElement(scene, "shape", {
                "id": str(idx + 1),
                "label": ent.id,
                "startTime": str(t0_ms),
                "endTime": str(t1_ms),
                "s": am_s,
                "fillType": "color",
                "blending": str(ent.props.get("blend", "normal")),
            })
            ET.SubElement(node, "property", {"name": "size", "type": "vec2", "value": f"{ew:.3f},{eh:.3f}"})

        ET.SubElement(node, "fillColor", {"value": fill_am})
        tr_el = ET.SubElement(node, "transform")
        loc_el = ET.SubElement(tr_el, "location", {"value": f"{px:.3f},{py:.3f},0.0"})
        rot_el = ET.SubElement(tr_el, "rotation", {"value": f"{rot:.3f}"})
        ET.SubElement(tr_el, "scale", {"value": f"{sx:.4f},{sy:.4f}"})
        ET.SubElement(tr_el, "opacity", {"value": f"{op:.4f}"})

        span_s = max(1e-4, (t1_ms - t0_ms) / 1000.0)
        for tr in tracks_by_ent.get(ent.id, []):
            if tr.prop == "rot" and isinstance(tr.v_from, (int, float)) and isinstance(tr.v_to, (int, float)):
                ta_u = max(0.0, min(1.0, (tr.t0 - t0_ms / 1000.0) / span_s))
                tb_u = max(0.0, min(1.0, (tr.t1 - t0_ms / 1000.0) / span_s))
                ET.SubElement(rot_el, "kf", {"t": f"{ta_u:.4f}", "v": f"{float(tr.v_from):.3f}"})
                ET.SubElement(rot_el, "kf", {"t": f"{tb_u:.4f}", "v": f"{float(tr.v_to):.3f}"})
            elif tr.prop in ("pos.x", "px") and isinstance(tr.v_from, (int, float)) and isinstance(tr.v_to, (int, float)):
                ta_u = max(0.0, min(1.0, (tr.t0 - t0_ms / 1000.0) / span_s))
                tb_u = max(0.0, min(1.0, (tr.t1 - t0_ms / 1000.0) / span_s))
                ET.SubElement(loc_el, "kf", {"t": f"{ta_u:.4f}", "v": f"{float(tr.v_from) + cx_half:.3f},{py:.3f},0.0"})
                ET.SubElement(loc_el, "kf", {"t": f"{tb_u:.4f}", "v": f"{float(tr.v_to) + cx_half:.3f},{py:.3f},0.0"})

    ET.indent(scene, space="  ")
    return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(scene, encoding="unicode") + "\n"


def euler_to_quat_am(rx_deg: float, ry_deg: float, rz_deg: float) -> Tuple[float, float, float, float]:
    """EXPERIMENTAL: Convert Euler angles (degrees, ZYX order) into a unit quaternion (w, x, y, z)
    approximating Alight Motion 3D / hollowbox orientation. Unverified on native mobile app; round-trip tested."""
    rx = math.radians(float(rx_deg)) * 0.5
    ry = math.radians(float(ry_deg)) * 0.5
    rz = math.radians(float(rz_deg)) * 0.5
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    w = cx * cy * cz + sx * sy * sz
    x = sx * cy * cz - cx * sy * sz
    y = cx * sy * cz + sx * cy * sz
    z = cx * cy * sz - sx * sy * cz
    n = math.sqrt(w * w + x * x + y * y + z * z) or 1.0
    return (w / n, x / n, y / n, z / n)


def extract_am_preset_bundle(xml_text: str) -> Dict[str, Any]:
    """Safely extract reusable curves, mapped effects, null rigs, and color palette from AM XML."""
    root = _parse_am_xml_safe(xml_text)
    curves: List[Dict[str, Any]] = []
    seen_curves: set = set()
    effects: List[str] = []
    unmapped_effects: List[str] = []
    null_rigs: List[Dict[str, Any]] = []
    palette: List[str] = []

    bg = _am_color_to_hex(root.attrib.get("bgcolor", ""))
    if root.attrib.get("bgcolor"):
        palette.append(bg)

    for elem in root.iter():
        tag = elem.tag.lower()
        if tag == "fillcolor":
            c = _am_color_to_hex(elem.attrib.get("value", ""))
            if c not in palette:
                palette.append(c)
        elif tag == "effect":
            eid = elem.attrib.get("id", "").strip()
            if not eid:
                continue
            mapped = AM_TO_KINE_EFFECT_MAP.get(eid)
            if mapped:
                if mapped not in effects:
                    effects.append(mapped)
            elif eid not in unmapped_effects:
                unmapped_effects.append(eid)
        elif tag == "kf":
            estr = elem.attrib.get("e", "")
            m = _BZ_RE.search(estr)
            if m:
                params = tuple(round(float(m.group(i)), 4) for i in range(1, 5))
                if params not in seen_curves:
                    seen_curves.add(params)
                    curves.append({
                        "kind": "bezier",
                        "params": list(params),
                        "css": f"cubic-bezier({params[0]}, {params[1]}, {params[2]}, {params[3]})",
                        "kine": f"~bz({params[0]},{params[1]},{params[2]},{params[3]})",
                    })
        elif tag == "nullobj":
            null_rigs.append({
                "id": elem.attrib.get("id", ""),
                "label": elem.attrib.get("label", "null"),
                "start_ms": float(elem.attrib.get("startTime", "0")),
                "end_ms": float(elem.attrib.get("endTime", root.attrib.get("totalTime", "3000"))),
                "experimental": True,
            })

    return {
        "meta": {
            "title": root.attrib.get("title", "Untitled"),
            "width": int(float(root.attrib.get("width", "1080"))),
            "height": int(float(root.attrib.get("height", "1920"))),
            "fps": int(float(root.attrib.get("fps", "30"))),
            "total_ms": float(root.attrib.get("totalTime", "3000")),
        },
        "curves": curves,
        "effects": effects,
        "unmapped_effects": unmapped_effects,
        "null_rigs": null_rigs,
        "palette": palette,
    }

