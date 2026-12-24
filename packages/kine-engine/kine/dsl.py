"""Strict 6-Sigil KINE-SSA v4.0 Lexer, Parser, SSA Validator & Surgical Patch Engine.

Canonical 6-sigil grammar (zero '%' and zero '=' line prefixes):
  !  Directive  : !canvas 1920x1080@60 dur=5.0s bg=#0F172A  |  !scene s01 dur=3.0s  |  !include src="..."  |  !patch target="..." base_sha="..."  |  !del ...
  @  Cue / Beat : @t0 0.0s  |  @hit @t0+0.6s  |  @beat2 @bgm.beat[2]  |  @w0 @vo.word("launch").start
  ~  Curve      : ~snap bezier(0.12,0.96,0.18,1.0)  |  ~bounce spring(0.85,0.15)  |  ~snappy ease(snap_out,sharp=0.85,asym=-0.2)
  #  Entity     : #title text pos=(canvas.left+160,120) piv=(0,0) box=(900,160) txt="HELLO" fill=#F8FAFC
                  #cam cam3d pos=(0,0,1200) fov_y=45.24 ortho_gamma=1.0
                  #grp group members="title,card" pos=(0,0)
                  #copy inst of=#grp pos=(300,0)
  >  Motion/FX  : > #title pos.y [@t0..@hit] -200 -> 120 ~snap role=kinetic
                  > #title glyph.y [@t0..@hit] -60 -> 0 ~snap stag=25ms
                  > #title pos.x +[@hit..@hit+0.4s] 0 -> 80 ~spring   (additive '+' track!)
                  > #s01->#s02 trans.whip [@c1..@c1+0.35s] dir=L flow=carry_vel
  ?  Witness    : ?@hit visible(#title) apca>=60 within_safe(#title)

Enforces v4 guardrails:
- Bans `sim.rigid` from core DSL (must use external pre-baker -> `traj src="..."`).
- Enforces SSA uniqueness for #id, @cue, ~curve.
- Supports content-addressed `!patch` / `!del` without fragile line numbers.
- Resolves symbolic canvas coordinates (`canvas.left`, `canvas.right`, `safe.top`, etc.) & audio cues.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .coords import CanvasSpec
from .curves import CURVE_PRESETS, CurveSpec, classify_curve_feel, synthesize_universal_curve, build_ease_curve, build_longtail_curve

ALLOWED_SIGILS = ("!", "@", "~", "#", ">", "?")
BANNED_CORE_KINDS = {"sim.rigid"}


@dataclass
class EntityDecl:
    id: str
    kind: str
    scene_id: str
    props: Dict[str, Any] = field(default_factory=dict)
    line_no: int = 0
    t_in: Optional[float] = None
    t_out: Optional[float] = None
    role: str = "content"  # bg | hud | anchor | content | fx
    persist: bool = False
    allow_overlap: bool = False


@dataclass
class TrackDecl:
    target_id: str
    prop: str
    scene_id: str
    t0_expr: str
    t1_expr: str
    t0: float = 0.0
    t1: float = 0.0
    v_from: Any = 0.0
    v_to: Any = 1.0
    curve_name: str = "snap"
    is_additive: bool = False
    op: str = ""  # '', '+', '*'
    props: Dict[str, Any] = field(default_factory=dict)
    line_no: int = 0


@dataclass
class TransitionDecl:
    from_scene: str
    to_scene: str
    kind: str  # trans.hard_cut, trans.match_cut, trans.whip, trans.dissolve
    t0_expr: str
    t1_expr: str
    t0: float = 0.0
    t1: float = 0.0
    props: Dict[str, Any] = field(default_factory=dict)
    line_no: int = 0


@dataclass
class WitnessDecl:
    time_expr: str
    time_sec: float = 0.0
    scene_id: str = "main"
    predicates: List[str] = field(default_factory=list)
    line_no: int = 0
    t_end_sec: Optional[float] = None
    contract_mode: str = "point"  # 'point' | 'during'


@dataclass
class SceneDecl:
    id: str
    duration: float = 0.0
    start_time: float = 0.0
    props: Dict[str, Any] = field(default_factory=dict)
    source_lines: List[str] = field(default_factory=list)


@dataclass
class WaiverDecl:
    t0: float
    t1: float
    code: str = "ALL"
    reason: str = ""
    line_no: int = 0
    targets: List[str] = field(default_factory=list)
    scene_id: str = ""


@dataclass
class KineProgram:
    width: int = 1920
    height: int = 1080
    fps: int = 60
    duration: float = 3.0
    bg_color: str = "#0B0F19"
    composition_profile: str = "none"
    cues: Dict[str, float] = field(default_factory=dict)
    curves: Dict[str, CurveSpec] = field(default_factory=lambda: dict(CURVE_PRESETS))
    scenes: Dict[str, SceneDecl] = field(default_factory=dict)
    comps: Dict[str, SceneDecl] = field(default_factory=dict)
    scene_order: List[str] = field(default_factory=list)
    entities: Dict[str, EntityDecl] = field(default_factory=dict)
    tracks: List[TrackDecl] = field(default_factory=list)
    transitions: List[TransitionDecl] = field(default_factory=list)
    witnesses: List[WitnessDecl] = field(default_factory=list)
    source_sha256: str = ""
    raw_source: str = ""
    alpha: bool = False
    html_css: str = ""
    html_templates: Dict[str, str] = field(default_factory=dict)
    edge_mode: str = "none"
    shutter_angle: float = 180.0
    waivers: List[WaiverDecl] = field(default_factory=list)
    acks: List[Dict[str, Any]] = field(default_factory=list)
    deactivations: List[Dict[str, Any]] = field(default_factory=list)
    deactivated_modules: List[str] = field(default_factory=list)


class KineSyntaxError(ValueError):
    """Raised when KINE-SSA grammar or v4 invariants are violated."""


def _tokenize_line(line: str) -> List[str]:
    """Tokenize a KINE-SSA line preserving quoted strings, parentheses tuples, and brackets."""
    tokens: List[str] = []
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if ch.isspace():
            i += 1
            continue
        if ch == ";":
            break
        if ch == '"':
            j = i + 1
            buf = ['"']
            while j < n:
                if line[j] == "\\" and j + 1 < n:
                    buf.append(line[j : j + 2])
                    j += 2
                    continue
                buf.append(line[j])
                if line[j] == '"':
                    j += 1
                    break
                j += 1
            tokens.append("".join(buf))
            i = j
            continue
        j = i
        depth_p = 0
        depth_b = 0
        in_q = False
        while j < n:
            c = line[j]
            if c == '"' and (j == i or line[j - 1] != "\\"):
                in_q = not in_q
            elif not in_q:
                if c == ";" and depth_p == 0 and depth_b == 0:
                    break
                if c == "(":
                    depth_p += 1
                elif c == ")":
                    depth_p = max(0, depth_p - 1)
                elif c == "[":
                    depth_b += 1
                elif c == "]":
                    depth_b = max(0, depth_b - 1)
                elif c.isspace() and depth_p == 0 and depth_b == 0:
                    break
            j += 1
        tokens.append(line[i:j])
        i = j
    return tokens


def _resolve_symbolic_number(s: str, sym: Optional[Dict[str, float]]) -> Optional[float]:
    """Resolve symbolic layout expressions like 'canvas.left+120', 'safe.top-60', 'canvas.right*0.5'."""
    if not sym:
        return None
    if not any(k in s for k in sym):
        return None
    # Split on + or - keeping sign (safe additive expression)
    parts = re.findall(r"[+-]?[^+-]+", s.strip())
    if not parts:
        return None
    total = 0.0
    for part in parts:
        p = part.strip()
        sign = 1.0
        if p.startswith("+"):
            p = p[1:].strip()
        elif p.startswith("-"):
            sign = -1.0
            p = p[1:].strip()
        if "*" in p:
            a_s, b_s = p.split("*", 1)
            va = sym.get(a_s.strip(), float(a_s.strip()) if _is_float(a_s.strip()) else None)
            vb = sym.get(b_s.strip(), float(b_s.strip()) if _is_float(b_s.strip()) else None)
            if va is None or vb is None:
                return None
            total += sign * (va * vb)
        elif p in sym:
            total += sign * sym[p]
        elif _is_float(p):
            total += sign * float(p)
        else:
            return None
    return round(total, 4)


_DSL_ESCAPE_RE = re.compile(r'\\(u[0-9a-fA-F]{4}|U[0-9a-fA-F]{8}|x[0-9a-fA-F]{2}|[nrt"\\])')


def _unescape_dsl_string(raw: str) -> str:
    """Decode explicit backslash escapes while preserving native UTF-8 characters (zero mojibake)."""
    def _rep(m: re.Match) -> str:
        tok = m.group(1)
        if tok == "n":
            return "\n"
        if tok == "r":
            return "\r"
        if tok == "t":
            return "\t"
        if tok in ('"', "\\"):
            return tok
        if tok.startswith(("u", "U", "x")):
            return chr(int(tok[1:], 16))
        return m.group(0)
    return _DSL_ESCAPE_RE.sub(_rep, raw)


def _parse_scalar(val: str, sym: Optional[Dict[str, float]] = None) -> Any:
    s = val.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        return _unescape_dsl_string(s[1:-1])
    if s.startswith("[") and s.endswith("]"):
        inner = s[1:-1].strip()
        if not inner:
            return []
        semi_parts = _split_top_level(inner, ";")
        if len(semi_parts) > 1:
            return [
                tuple(_parse_scalar(c.strip(), sym) for c in _split_top_level(p.strip().strip("()"), ","))
                for p in semi_parts
                if p.strip()
            ]
        return [_parse_scalar(p.strip(), sym) for p in _split_top_level(inner, ",") if p.strip()]
    if s.startswith("(") and s.endswith(")"):
        inner = s[1:-1].strip()
        if not inner:
            return ()
        semi_parts = _split_top_level(inner, ";")
        if len(semi_parts) > 1:
            return [
                tuple(_parse_scalar(c.strip(), sym) for c in _split_top_level(p.strip(), ","))
                for p in semi_parts
                if p.strip()
            ]
        return tuple(_parse_scalar(p.strip(), sym) for p in _split_top_level(inner, ","))
    if s.lower() == "true":
        return True
    if s.lower() == "false":
        return False
    if s.endswith("ms") and _is_float(s[:-2]):
        return float(s[:-2]) / 1000.0
    if s.endswith("s") and _is_float(s[:-1]):
        return float(s[:-1])
    if s.endswith("deg") and _is_float(s[:-3]):
        return float(s[:-3])
    if _is_int(s):
        return int(s)
    if _is_float(s):
        return float(s)
    sym_v = _resolve_symbolic_number(s, sym)
    if sym_v is not None:
        return sym_v
    return s


def _split_top_level(s: str, sep: str = ",") -> List[str]:
    parts: List[str] = []
    buf: List[str] = []
    dp = 0
    db = 0
    in_q = False
    for ch in s:
        if ch == '"':
            in_q = not in_q
            buf.append(ch)
        elif not in_q:
            if ch == "(":
                dp += 1
                buf.append(ch)
            elif ch == ")":
                dp = max(0, dp - 1)
                buf.append(ch)
            elif ch == "[":
                db += 1
                buf.append(ch)
            elif ch == "]":
                db = max(0, db - 1)
                buf.append(ch)
            elif ch == sep and dp == 0 and db == 0:
                parts.append("".join(buf))
                buf = []
            else:
                buf.append(ch)
        else:
            buf.append(ch)
    parts.append("".join(buf))
    return parts


def _is_int(s: str) -> bool:
    try:
        int(s)
        return True
    except ValueError:
        return False


def _is_float(s: str) -> bool:
    try:
        float(s)
        return True
    except ValueError:
        return False


def _parse_kwargs(tokens: List[str], sym: Optional[Dict[str, float]] = None) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for tok in tokens:
        if "=" in tok:
            k, v = tok.split("=", 1)
            out[k.strip()] = _parse_scalar(v, sym)
        else:
            out[tok] = True
    return out


_BEAT_RE = re.compile(r"^@([A-Za-z0-9_]+)\.beat\[(\d+)\]$")
_WORD_RE = re.compile(r'^@([A-Za-z0-9_]+)\.word\("([^"]+)"\)\.(start|end)$')


def resolve_time_expr(
    expr: str,
    cues: Dict[str, float],
    beat_tracks: Optional[Dict[str, List[float]]] = None,
    word_tracks: Optional[Dict[str, Dict[str, Tuple[float, float]]]] = None,
) -> float:
    """Resolve '@hit+0.4s', '@bgm.beat[2]+50ms', '@vo.word("launch").start', '1.25s', '300ms'."""
    s = expr.strip()
    if not s:
        return 0.0
    # Split on + or - outside of quotes/parens
    parts: List[str] = []
    buf: List[str] = []
    in_q = False
    dp = 0
    for i, ch in enumerate(s):
        if ch == '"':
            in_q = not in_q
            buf.append(ch)
        elif not in_q:
            if ch == "(":
                dp += 1
                buf.append(ch)
            elif ch == ")":
                dp = max(0, dp - 1)
                buf.append(ch)
            elif ch in "+-" and dp == 0 and i > 0:
                parts.append("".join(buf))
                buf = [ch]
            else:
                buf.append(ch)
        else:
            buf.append(ch)
    if buf:
        parts.append("".join(buf))

    total = 0.0
    for p in parts:
        p = p.strip()
        if not p:
            continue
        sign = 1.0
        if p.startswith("+"):
            p = p[1:].strip()
        elif p.startswith("-"):
            sign = -1.0
            p = p[1:].strip()

        bm = _BEAT_RE.match(p)
        if bm:
            src_name, b_idx_s = bm.group(1), bm.group(2)
            b_idx = int(b_idx_s)
            beats = (beat_tracks or {}).get(src_name) or (beat_tracks or {}).get("bgm")
            if beats and 0 <= b_idx < len(beats):
                total += sign * float(beats[b_idx])
            else:
                # Deterministic 120 BPM fallback (0.5s/beat) when audio track not bound yet
                total += sign * (b_idx * 0.5)
            continue

        wm = _WORD_RE.match(p)
        if wm:
            src_name, word_txt, edge = wm.group(1), wm.group(2).lower(), wm.group(3)
            wmap = (word_tracks or {}).get(src_name) or (word_tracks or {}).get("vo")
            if wmap and word_txt in wmap:
                w0, w1 = wmap[word_txt]
                total += sign * (w0 if edge == "start" else w1)
            else:
                raise KineSyntaxError(f"Undefined word cue '{p}' in time expression '{expr}'")
            continue

        if p.startswith("@"):
            cname = p[1:]
            if cname not in cues:
                raise KineSyntaxError(f"Undefined cue '@{cname}' in time expression '{expr}'")
            total += sign * cues[cname]
        elif p.endswith("ms"):
            total += sign * (float(p[:-2]) / 1000.0)
        elif p.endswith("s"):
            total += sign * float(p[:-1])
        else:
            total += sign * float(p)
    return round(total, 6)



def _measure_text_advance_px(text: str, px_size: int, font_name: str = "sans-bold") -> float:
    """Measure exact horizontal advance width in pixels via PIL ImageFont (kerning-aware)."""
    try:
        from PIL import ImageFont
        font = None
        for cand in (
            font_name,
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if "bold" in font_name.lower() else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ):
            if Path(cand).exists():
                font = ImageFont.truetype(cand, max(8, int(px_size)))
                break
        if font is None:
            font = ImageFont.load_default()
        if hasattr(font, "getlength"):
            return float(font.getlength(text))
        bbox = font.getbbox(text)
        return float(bbox[2] - bbox[0]) if bbox else float(len(text) * px_size * 0.55)
    except Exception:
        return float(len(text) * px_size * 0.55)


def _expand_split_text_entities(prog: KineProgram, ent: EntityDecl, split_mode: str) -> None:
    """Opt-in text split=glyphs|words: converts parent #id into a null group anchor and spawns
    exact kerning-positioned child entities (#id_g0..#id_gN or #id_w0..#id_wN) from frame 0.
    """
    txt = str(ent.props.get("txt", ent.props.get("text", "")))
    if not txt:
        return
    size_anc = float(ent.props.get("size", ent.props.get("font_size", 56.0)))
    font_name = str(ent.props.get("font", "sans-bold"))
    align = str(ent.props.get("align", "center")).lower()
    tracking = float(ent.props.get("tracking", 0.0))

    # Measure in anchor units (1:1 at 100px reference, scaled to size_anc)
    ref_px = 100
    scale_to_anc = size_anc / float(ref_px)
    total_w = _measure_text_advance_px(txt, ref_px, font_name) * scale_to_anc + max(0, len(txt) - 1) * tracking
    if align == "left":
        origin_x = 0.0
    elif align == "right":
        origin_x = -total_w
    else:
        origin_x = -0.5 * total_w

    # Build token list: (token_str, start_char_index, end_char_index)
    tokens: List[Tuple[str, int, int]] = []
    if split_mode == "words":
        idx = 0
        n = len(txt)
        while idx < n:
            while idx < n and txt[idx].isspace():
                idx += 1
            if idx >= n:
                break
            j = idx
            while j < n and not txt[j].isspace():
                j += 1
            tokens.append((txt[idx:j], idx, j))
            idx = j
        prefix_tag = "w"
    else:
        for i, ch in enumerate(txt):
            if not ch.isspace():
                tokens.append((ch, i, i + 1))
        prefix_tag = "g"

    if not tokens:
        return

    # Base visual props copied to children (excluding split/pos/txt)
    child_base_props = {
        k: v for k, v in ent.props.items()
        if k not in ("split", "txt", "text", "pos", "align", "parent")
    }
    child_base_props["align"] = "center"
    child_base_props["parent"] = ent.id

    # Convert parent entity into a clean null group so animating #id moves the whole phrase
    parent_pos = ent.props.get("pos", (0.0, 0.0))
    parent_props: Dict[str, Any] = {"pos": parent_pos}
    if "parent" in ent.props:
        parent_props["parent"] = ent.props["parent"]
    if "z" in ent.props:
        parent_props["z"] = ent.props["z"]
    ent.kind = "null"
    ent.props = parent_props

    for k_idx, (tok_str, c0, c1) in enumerate(tokens):
        x0 = _measure_text_advance_px(txt[:c0], ref_px, font_name) * scale_to_anc + c0 * tracking
        x1 = _measure_text_advance_px(txt[:c1], ref_px, font_name) * scale_to_anc + max(0, c1 - 1) * tracking
        cx = origin_x + 0.5 * (x0 + x1)
        cid = f"{ent.id}_{prefix_tag}{k_idx}"
        if cid in prog.entities:
            raise KineSyntaxError(f"Line {ent.line_no}: split={split_mode} generated duplicate entity '#{cid}'")
        c_props = dict(child_base_props)
        c_props["txt"] = tok_str
        c_props["pos"] = (round(cx, 3), 0.0)
        prog.entities[cid] = EntityDecl(
            id=cid,
            kind="text",
            scene_id=ent.scene_id,
            props=c_props,
            line_no=ent.line_no,
        )


def parse_kine(
    source: str,
    base_dir: Optional[Path] = None,
    beat_tracks: Optional[Dict[str, List[float]]] = None,
    word_tracks: Optional[Dict[str, Dict[str, Tuple[float, float]]]] = None,
) -> KineProgram:
    """Parse a KINE-SSA v4.0 program string into a validated KineProgram."""
    prog = KineProgram(
        raw_source=source,
        source_sha256=hashlib.sha256(source.encode("utf-8")).hexdigest()[:12],
    )
    prog.cues["t0"] = 0.0
    current_scene = "main"
    prog.scenes["main"] = SceneDecl(id="main")
    prog.scene_order.append("main")
    sym_consts = CanvasSpec(prog.width, prog.height, prog.fps).symbolic_constants()

    # Expand !include directives first (guarded against path traversal),
    # preserving raw lines inside !html ... !endhtml and !html_css ... !endhtml_css blocks.
    expanded_lines: List[Tuple[int, str]] = []
    in_raw_block = False
    for idx, raw_line in enumerate(source.splitlines(), start=1):
        stripped = raw_line.strip()
        low = stripped.lower()
        if in_raw_block:
            expanded_lines.append((idx, raw_line))
            if low in ("!endhtml", "!endhtml_css"):
                in_raw_block = False
            continue
        if low.startswith("!html ") or low == "!html_css":
            in_raw_block = True
            expanded_lines.append((idx, raw_line))
            continue
        if not stripped or stripped.startswith(";") or stripped.startswith("//"):
            continue
        if stripped.startswith("!include "):
            toks = _tokenize_line(stripped)
            kw = _parse_kwargs(toks[1:], sym_consts)
            src_rel = kw.get("src")
            if not src_rel or base_dir is None:
                raise KineSyntaxError(f"Line {idx}: !include requires src=... and a valid base_dir")
            resolved = (base_dir / str(src_rel)).resolve()
            root = base_dir.resolve()
            if root not in resolved.parents and resolved != root:
                raise KineSyntaxError(f"Line {idx}: Security violation — !include escapes project_root: {src_rel}")
            if not resolved.exists():
                raise KineSyntaxError(f"Line {idx}: Included shard not found: {src_rel}")
            for sub_i, sub_l in enumerate(resolved.read_text(encoding="utf-8").splitlines(), start=1):
                expanded_lines.append((sub_i, sub_l))
        else:
            expanded_lines.append((idx, raw_line))

    active_html_mode: Optional[str] = None  # 'css' or template_name
    active_html_buf: List[str] = []

    for line_no, raw_line in expanded_lines:
        stripped = raw_line.strip()
        low = stripped.lower()
        if active_html_mode is not None:
            if active_html_mode == "__css__" and low == "!endhtml_css":
                prog.html_css = (prog.html_css + "\n" + "\n".join(active_html_buf)).strip()
                active_html_mode = None
                active_html_buf = []
                continue
            if active_html_mode != "__css__" and low == "!endhtml":
                prog.html_templates[active_html_mode] = "\n".join(active_html_buf)
                active_html_mode = None
                active_html_buf = []
                continue
            active_html_buf.append(raw_line)
            continue

        if low == "!html_css":
            active_html_mode = "__css__"
            active_html_buf = []
            continue
        if low.startswith("!html "):
            toks_h = _tokenize_line(stripped)
            if len(toks_h) < 2:
                raise KineSyntaxError(f"Line {line_no}: !html requires a template name")
            tname = toks_h[1].lstrip("#")
            if tname in prog.html_templates:
                raise KineSyntaxError(f"Line {line_no}: SSA violation — duplicate !html template '{tname}'")
            active_html_mode = tname
            active_html_buf = []
            continue

        if not stripped or stripped.startswith(";") or stripped.startswith("//"):
            continue
        sigil = stripped[0]
        if sigil not in ALLOWED_SIGILS:
            raise KineSyntaxError(
                f"Line {line_no}: Invalid sigil '{sigil}'. KINE-SSA v4 allows only {ALLOWED_SIGILS} (zero '%' or '=' prefixes)."
            )

        toks = _tokenize_line(stripped)
        if not toks:
            continue

        if sigil == "!":
            directive = toks[0][1:].lower()
            if directive == "canvas":
                kw_start = 1
                if len(toks) >= 2 and "x" in toks[1]:
                    res_part = toks[1]
                    if "@" in res_part:
                        wh, fps_s = res_part.split("@", 1)
                        prog.fps = max(1, int(fps_s))
                        kw_start = 2
                    else:
                        wh = res_part
                        kw_start = 2
                        # v5.2 fix: support spaced `!canvas 576x576 @30` as well as `576x576@30`
                        if len(toks) >= 3 and toks[2].startswith("@") and _is_int(toks[2][1:]):
                            prog.fps = max(1, int(toks[2][1:]))
                            kw_start = 3
                    w_s, h_s = wh.split("x", 1)
                    prog.width = int(w_s)
                    prog.height = int(h_s)
                    sym_consts = CanvasSpec(prog.width, prog.height, prog.fps).symbolic_constants()
                kw = _parse_kwargs(toks[kw_start:], sym_consts)
                if "fps" in kw:
                    prog.fps = max(1, int(kw["fps"]))
                    sym_consts = CanvasSpec(prog.width, prog.height, prog.fps).symbolic_constants()
                if "dur" in kw:
                    prog.duration = float(kw["dur"])
                if "bg" in kw:
                    prog.bg_color = str(kw["bg"])
                if "profile" in kw:
                    prog.composition_profile = str(kw["profile"])
                elif "category" in kw:
                    prog.composition_profile = str(kw["category"])
                elif "verify" in kw:
                    prog.composition_profile = str(kw["verify"])
                if "alpha" in kw:
                    prog.alpha = bool(kw["alpha"])
                if "edge" in kw:
                    em = str(kw["edge"]).lower()
                    if em not in ("none", "mirror", "repeat", "clamp"):
                        raise KineSyntaxError(f"Line {line_no}: Invalid !canvas edge='{em}' (use none|mirror|repeat|clamp)")
                    prog.edge_mode = em
                if "shutter" in kw:
                    prog.shutter_angle = max(0.0, min(360.0, float(kw["shutter"])))
                prog.cues["start"] = 0.0
                prog.cues["end"] = prog.duration
                prog.cues["cut"] = prog.duration
            elif directive == "global":
                gid = "__global__"
                if gid not in prog.scenes:
                    prog.scenes[gid] = SceneDecl(id=gid, duration=prog.duration, start_time=0.0, props={"global": True})
                current_scene = gid
                prog.cues["start"] = 0.0
                prog.cues["end"] = prog.duration
                prog.cues["cut"] = prog.duration
            elif directive == "comp":
                if len(toks) < 2:
                    raise KineSyntaxError(f"Line {line_no}: !comp requires comp id")
                cid = toks[1].lstrip("#@")
                kw = _parse_kwargs(toks[2:], sym_consts)
                dur = float(kw.get("dur", prog.duration))
                sc = SceneDecl(id=cid, duration=dur, start_time=0.0, props=kw)
                prog.comps[cid] = sc
                prog.scenes[cid] = sc
                current_scene = cid
                prog.cues[f"{cid}.start"] = 0.0
                prog.cues[f"{cid}.end"] = dur
                prog.cues["start"] = 0.0
                prog.cues["end"] = dur
                prog.cues["cut"] = dur
            elif directive == "scene":
                if len(toks) < 2:
                    raise KineSyntaxError(f"Line {line_no}: !scene requires scene id")
                sid = toks[1].lstrip("#@")
                kw = _parse_kwargs(toks[2:], sym_consts)
                dur = float(kw.get("dur", prog.duration))
                if (
                    "main" in prog.scenes
                    and not prog.scenes["main"].source_lines
                    and not any(e.scene_id == "main" for e in prog.entities.values())
                ):
                    del prog.scenes["main"]
                    if "main" in prog.scene_order:
                        prog.scene_order.remove("main")
                if "at" in kw:
                    start = (
                        float(kw["at"])
                        if not isinstance(kw["at"], str)
                        else resolve_time_expr(str(kw["at"]), prog.cues, beat_tracks, word_tracks)
                    )
                else:
                    start = (
                        prog.scenes[prog.scene_order[-1]].start_time + prog.scenes[prog.scene_order[-1]].duration
                        if prog.scene_order
                        else 0.0
                    )
                sc = SceneDecl(id=sid, duration=dur, start_time=start, props=kw)
                prog.scenes[sid] = sc
                if sid not in prog.scene_order:
                    prog.scene_order.append(sid)
                current_scene = sid
                prog.cues[f"{sid}.start"] = start
                prog.cues[f"{sid}.end"] = start + dur
                prog.cues["start"] = start
                prog.cues["end"] = start + dur
                prog.cues["cut"] = start + dur
            elif directive == "allow":
                if len(toks) < 3:
                    raise KineSyntaxError(f"Line {line_no}: !allow requires <time_or_range> <CODE|ALL> [reason=...]")
                tr_tok = toks[1]
                if ".." in tr_tok:
                    s0, s1 = tr_tok.split("..", 1)
                    wt0 = resolve_time_expr(s0, prog.cues, beat_tracks, word_tracks)
                    wt1 = resolve_time_expr(s1, prog.cues, beat_tracks, word_tracks)
                else:
                    wt0 = resolve_time_expr(tr_tok, prog.cues, beat_tracks, word_tracks)
                    wt1 = wt0
                raw_code_tok = toks[2]
                w_targets: List[str] = []
                if ":" in raw_code_tok:
                    c_head, c_targs = raw_code_tok.split(":", 1)
                    w_code = c_head.strip().upper()
                    w_targets = [t.strip().lstrip("#") for t in c_targs.split(",") if t.strip()]
                else:
                    w_code = raw_code_tok.strip().upper()
                w_kw = _parse_kwargs(toks[3:], sym_consts)
                prog.waivers.append(
                    WaiverDecl(
                        t0=min(wt0, wt1),
                        t1=max(wt0, wt1),
                        code=w_code,
                        reason=str(w_kw.get("reason", "")),
                        line_no=line_no,
                        targets=w_targets,
                        scene_id=current_scene,
                    )
                )
            elif directive == "ack":
                if len(toks) < 3:
                    raise KineSyntaxError(f"Line {line_no}: !ack requires <time_or_range> <CODE> sig=<hex> reason=\"...\"")
                tr_tok = toks[1]
                if ".." in tr_tok:
                    s0, s1 = tr_tok.split("..", 1)
                    at0 = resolve_time_expr(s0, prog.cues, beat_tracks, word_tracks)
                    at1 = resolve_time_expr(s1, prog.cues, beat_tracks, word_tracks)
                else:
                    at0 = resolve_time_expr(tr_tok, prog.cues, beat_tracks, word_tracks)
                    at1 = at0
                raw_code_tok = toks[2]
                a_targets: List[str] = []
                if ":" in raw_code_tok:
                    c_head, c_targs = raw_code_tok.split(":", 1)
                    a_code = c_head.strip().upper()
                    a_targets = [t.strip().lstrip("#") for t in c_targs.split(",") if t.strip()]
                else:
                    a_code = raw_code_tok.strip().upper()
                a_kw = _parse_kwargs(toks[3:], sym_consts)
                prog.acks.append(
                    {
                        "t0": float(min(at0, at1)),
                        "t1": float(max(at0, at1)),
                        "code": a_code,
                        "sig": str(a_kw.get("sig", "")).strip().lower(),
                        "reason": str(a_kw.get("reason", "")).strip(),
                        "targets": a_targets,
                        "line_no": line_no,
                        "scene_id": current_scene,
                    }
                )
            elif directive in ("deactive", "deactivate"):
                if len(toks) < 2:
                    raise KineSyntaxError(
                        f"Line {line_no}: !deactive requires at least one target module (e.g. !deactive verify, hunter)"
                    )
                from .deactive import normalize_deactive_targets
                raw_mods: List[str] = []
                kw_toks: List[str] = []
                for tok in toks[1:]:
                    if "=" in tok and not tok.startswith("="):
                        kw_toks.append(tok)
                    else:
                        raw_mods.append(tok)
                d_kw = _parse_kwargs(kw_toks, sym_consts)
                try:
                    norm_mods = normalize_deactive_targets(raw_mods)
                except ValueError as exc:
                    raise KineSyntaxError(f"Line {line_no}: {exc}") from exc
                prog.deactivations.append(
                    {
                        "modules": norm_mods,
                        "reason": str(d_kw.get("reason", "")).strip() or "User authorized via !deactive directive",
                        "authorized_by": str(d_kw.get("authorized_by", "user")).strip() or "user",
                        "line_no": line_no,
                        "source": "script_directive",
                    }
                )
                for _m in norm_mods:
                    if _m not in prog.deactivated_modules:
                        prog.deactivated_modules.append(_m)
            elif directive in ("patch", "del"):
                continue
            else:
                raise KineSyntaxError(f"Line {line_no}: Unknown directive '!{directive}'")

        elif sigil == "@":
            if len(toks) < 2:
                raise KineSyntaxError(f"Line {line_no}: Cue '@name' requires time expression")
            cname = toks[0][1:]
            t_val = resolve_time_expr(toks[1], prog.cues, beat_tracks, word_tracks)
            prog.cues[cname] = t_val

        elif sigil == "~":
            if len(toks) < 2:
                raise KineSyntaxError(f"Line {line_no}: Curve '~name' requires curve spec")
            name = toks[0][1:]
            spec_str = toks[2] if (len(toks) >= 3 and toks[1] == "=") else toks[1]
            if spec_str.startswith("bezier(") and spec_str.endswith(")"):
                nums = tuple(float(x.strip()) for x in spec_str[7:-1].split(","))
                if len(nums) != 4:
                    raise KineSyntaxError(f"Line {line_no}: bezier() needs 4 floats")
                prog.curves[name] = CurveSpec("bezier", nums, name)
            elif spec_str.startswith("spring(") and spec_str.endswith(")"):
                nums = tuple(float(x.strip()) for x in spec_str[7:-1].split(","))
                if len(nums) != 2:
                    raise KineSyntaxError(f"Line {line_no}: spring() needs (settle, overshoot)")
                prog.curves[name] = CurveSpec("spring", nums, name)
            elif spec_str.startswith("elastic(") and spec_str.endswith(")"):
                raw_inner = spec_str[8:-1].strip()
                if not raw_inner:
                    nums = (1.0, 5.5, 2.2)
                else:
                    nums = tuple(float(x.strip()) for x in raw_inner.split(","))
                    if len(nums) == 1:
                        nums = (nums[0], 5.5, 2.2)
                    elif len(nums) == 2:
                        nums = (nums[0], nums[1], 2.2)
                    elif len(nums) != 3:
                        raise KineSyntaxError(f"Line {line_no}: elastic() takes 0 to 3 floats (amp, decay, freq)")
                prog.curves[name] = CurveSpec("elastic", nums, name)
            elif spec_str.startswith("exp_zoom(") and spec_str.endswith(")"):
                ratio = float(spec_str[9:-1].strip())
                prog.curves[name] = CurveSpec("exp_zoom", (ratio,), name)
            elif (spec_str.startswith("curve(") or spec_str.startswith("motion(")) and spec_str.endswith(")"):
                inner = spec_str[spec_str.index("(") + 1 : -1]
                c_onset = "weighted"
                c_peak = 0.25
                c_sharp = 0.65
                c_settle = "stop"
                for part in _split_top_level(inner, ","):
                    part = part.strip()
                    if not part or "=" not in part:
                        continue
                    ck, cv = part.split("=", 1)
                    ck = ck.strip().lower()
                    cv = cv.strip().strip('"').strip("'")
                    if ck == "onset":
                        c_onset = cv
                    elif ck in ("peak_at", "peak"):
                        c_peak = float(cv)
                    elif ck in ("sharpness", "sharp", "snap"):
                        c_sharp = float(cv)
                    elif ck == "settle":
                        c_settle = cv
                    elif ck == "weight":
                        c_onset = "weighted"
                        c_peak = max(0.08, min(0.65, float(cv) * 0.55))
                prog.curves[name] = synthesize_universal_curve(
                    onset=c_onset, peak_at=c_peak, sharpness=c_sharp, settle=c_settle, name=name
                )
            elif spec_str.startswith("ease(") and spec_str.endswith(")"):
                parts = [p.strip() for p in _split_top_level(spec_str[5:-1], ",") if p.strip()]
                preset = parts[0] if parts else "snap_out"
                sharp = 0.85
                asym = 0.0
                for p in parts[1:]:
                    if "=" in p:
                        k, v = p.split("=", 1)
                        if k.strip() == "sharp":
                            sharp = float(v.strip())
                        elif k.strip() == "asym":
                            asym = float(v.strip())
                prog.curves[name] = build_ease_curve(preset, sharp=sharp, asym=asym)
            elif spec_str.startswith("longtail(") and spec_str.endswith(")"):
                parts = [p.strip() for p in _split_top_level(spec_str[9:-1], ",") if p.strip()]
                punch = 0.85
                glide = 0.08
                pos_vals: List[float] = []
                for pt in parts:
                    if "=" in pt:
                        k, v = pt.split("=", 1)
                        ks = k.strip().lower()
                        if ks in ("punch", "sharp"):
                            punch = float(v.strip())
                        elif ks in ("glide", "tail", "eta"):
                            glide = float(v.strip())
                    else:
                        pos_vals.append(float(pt))
                if len(pos_vals) >= 1:
                    punch = pos_vals[0]
                if len(pos_vals) >= 2:
                    glide = pos_vals[1]
                prog.curves[name] = build_longtail_curve(punch=punch, glide=glide)
            elif spec_str.startswith("whip_in(") and spec_str.endswith(")"):
                inner = spec_str[8:-1].strip()
                sh = float(inner.split("=")[-1]) if inner else 0.88
                prog.curves[name] = build_ease_curve("whip_in", sharp=sh)
            elif spec_str.startswith("whip_out(") and spec_str.endswith(")"):
                inner = spec_str[9:-1].strip()
                sh = float(inner.split("=")[-1]) if inner else 0.88
                prog.curves[name] = build_ease_curve("snap_out", sharp=sh)
            elif spec_str in ("step", "hold"):
                prog.curves[name] = CurveSpec("step", (), name)
            elif spec_str == "step_end":
                prog.curves[name] = CurveSpec("step_end", (), name)
            elif spec_str == "linear":
                prog.curves[name] = CurveSpec("linear", (), name)
            else:
                raise KineSyntaxError(f"Line {line_no}: Unknown curve constructor '{spec_str}'")

        elif sigil == "#":
            if len(toks) < 2:
                raise KineSyntaxError(f"Line {line_no}: Entity '#id' requires a kind")
            eid = toks[0][1:]
            kind = toks[1]
            if kind in BANNED_CORE_KINDS:
                raise KineSyntaxError(
                    f"Line {line_no}: '{kind}' is BANNED from core KINE-SSA v4 (breaks O(1) seek & LLM mental simulation). "
                    f"Use `kine bake-physics` to bake into a content-addressed `traj` asset."
                )
            if eid in prog.entities:
                raise KineSyntaxError(f"Line {line_no}: SSA violation — duplicate entity '#{eid}'")
            props = _parse_kwargs(toks[2:], sym_consts)
            ent_t_in: Optional[float] = None
            ent_t_out: Optional[float] = None
            if "span" in props:
                sp_raw = str(props["span"]).strip()
                if ".." not in sp_raw:
                    raise KineSyntaxError(f"Line {line_no}: Entity '#{eid}' span= expects t0..t1, got '{sp_raw}'")
                s0_e, s1_e = sp_raw.split("..", 1)
                ent_t_in = resolve_time_expr(s0_e, prog.cues, beat_tracks, word_tracks)
                ent_t_out = resolve_time_expr(s1_e, prog.cues, beat_tracks, word_tracks)
                if ent_t_out < ent_t_in:
                    ent_t_in, ent_t_out = ent_t_out, ent_t_in
            if "in" in props:
                ent_t_in = resolve_time_expr(str(props["in"]), prog.cues, beat_tracks, word_tracks)
            if "out" in props:
                ent_t_out = resolve_time_expr(str(props["out"]), prog.cues, beat_tracks, word_tracks)
            if ent_t_in is not None and ent_t_out is not None and ent_t_out < ent_t_in:
                raise KineSyntaxError(f"Line {line_no}: Entity '#{eid}' out ({ent_t_out}s) < in ({ent_t_in}s)")
            ent_role = str(props.get("role", "hud" if (current_scene == "__global__" or bool(props.get("hud", False))) else ("fx" if kind.startswith(("fx.", "part.")) else "content"))).strip().lower()
            ent_persist = bool(props.get("persist", False)) or bool(props.get("keep", False))
            ent_allow_ov = bool(props.get("allow_overlap", False))
            prog.entities[eid] = EntityDecl(
                id=eid,
                kind=kind,
                scene_id=current_scene,
                props=props,
                line_no=line_no,
                t_in=ent_t_in,
                t_out=ent_t_out,
                role=ent_role,
                persist=ent_persist,
                allow_overlap=ent_allow_ov,
            )
            if kind == "text" and str(props.get("split", "")).lower() in ("glyphs", "words"):
                _expand_split_text_entities(prog, prog.entities[eid], str(props["split"]).lower())
            prog.scenes[current_scene].source_lines.append(stripped)

        elif sigil == ">":
            if len(toks) < 4:
                raise KineSyntaxError(f"Line {line_no}: Incomplete '>' motion/transition statement")
            target_tok = toks[1]
            if "->" in target_tok:
                left, right = target_tok.split("->", 1)
                kind = toks[2]
                interval = toks[3]
                if not (interval.startswith("[") and interval.endswith("]") and ".." in interval):
                    raise KineSyntaxError(f"Line {line_no}: Transition expects [t0..t1], got '{interval}'")
                t0_e, t1_e = interval[1:-1].split("..", 1)
                t0 = resolve_time_expr(t0_e, prog.cues, beat_tracks, word_tracks)
                t1 = resolve_time_expr(t1_e, prog.cues, beat_tracks, word_tracks)
                kw = _parse_kwargs(toks[4:], sym_consts)
                prog.transitions.append(
                    TransitionDecl(
                        from_scene=left.lstrip("#"),
                        to_scene=right.lstrip("#"),
                        kind=kind,
                        t0_expr=t0_e,
                        t1_expr=t1_e,
                        t0=t0,
                        t1=t1,
                        props=kw,
                        line_no=line_no,
                    )
                )
                continue

            eid = target_tok.lstrip("#")
            prop = toks[2]
            interval = toks[3]

            # Driver shorthand: > #b pos.x follow=#a.pos.x lag=60ms  OR  > #c scale audio=@bgm.bass gain=0.2
            if interval.startswith("follow=") or interval.startswith("audio="):
                kw = _parse_kwargs(toks[3:], sym_consts)
                sc_obj = prog.scenes.get(current_scene)
                sc_t0 = sc_obj.start_time if sc_obj else 0.0
                sc_t1 = (sc_t0 + sc_obj.duration) if (sc_obj and sc_obj.duration > 0) else prog.duration
                prog.tracks.append(
                    TrackDecl(
                        target_id=eid,
                        prop=prop,
                        scene_id=current_scene,
                        t0_expr=f"{sc_t0}s",
                        t1_expr=f"{sc_t1}s",
                        t0=sc_t0,
                        t1=sc_t1,
                        v_from=0.0,
                        v_to=0.0,
                        curve_name="lin",
                        is_additive=False,
                        op="driver",
                        props=kw,
                        line_no=line_no,
                    )
                )
                prog.scenes[current_scene].source_lines.append(stripped)
                continue

            is_add = False
            track_op = ""
            if interval.startswith("+["):
                is_add = True
                track_op = "+"
                interval = interval[1:]
            elif interval.startswith("*["):
                track_op = "*"
                interval = interval[1:]
            if not (interval.startswith("[") and interval.endswith("]")):
                raise KineSyntaxError(f"Line {line_no}: Motion track expects [t0..t1], +[t0..t1], *[t0..t1], or relational [overlap=/after=/sync=], got '{toks[3]}'")
            inner_iv = interval[1:-1].strip()
            if ".." in inner_iv:
                t0_e, t1_e = inner_iv.split("..", 1)
                t0 = resolve_time_expr(t0_e, prog.cues, beat_tracks, word_tracks)
                t1 = resolve_time_expr(t1_e, prog.cues, beat_tracks, word_tracks)
            else:
                # v5.3 Relational Phase Chaining: [overlap=0.37, dur=2.0s] / [after=0.1s, dur=0.5s] / [sync=peak, dur=0.3s]
                rel_parts = [p.strip() for p in re.split(r"[,\s]+", inner_iv) if p.strip()]
                rel_kw = _parse_kwargs(rel_parts, sym_consts)
                prev_tr = None
                for cand in reversed(prog.tracks):
                    if cand.scene_id == current_scene and cand.target_id == eid:
                        prev_tr = cand
                        break
                if prev_tr is None:
                    # Fallback to any previous track in the same scene
                    for cand in reversed(prog.tracks):
                        if cand.scene_id == current_scene:
                            prev_tr = cand
                            break
                sc_start = prog.cues.get("start", 0.0)
                sc_end = prog.cues.get("end", prog.duration)
                if prev_tr is not None:
                    p_t0, p_t1 = prev_tr.t0, prev_tr.t1
                    p_dur = max(1e-3, p_t1 - p_t0)
                else:
                    p_t0, p_t1, p_dur = sc_start, sc_end, max(1e-3, sc_end - sc_start)
                if "overlap" in rel_kw:
                    frac = max(0.0, min(1.0, float(rel_kw["overlap"])))
                    t0 = p_t0 + frac * p_dur
                elif "after" in rel_kw:
                    t0 = p_t1 + float(rel_kw["after"])
                elif "sync" in rel_kw:
                    sync_mode = str(rel_kw["sync"]).strip().lower()
                    if sync_mode == "peak" and prev_tr is not None:
                        p_spec = prog.curves.get(prev_tr.curve_name, CURVE_PRESETS["snap"])
                        feel_p = classify_curve_feel(
                            p_spec, p_dur, fps=prog.fps,
                            overhang_sec=float(prev_tr.props.get("overhang_sec", 0.0)),
                            pre_roll_sec=float(prev_tr.props.get("pre_roll_sec", 0.0)),
                        )
                        t0 = p_t0 + float(feel_p["peak_at"]) * p_dur
                    else:
                        t0 = p_t0
                else:
                    raise KineSyntaxError(f"Line {line_no}: Relational interval requires overlap=, after=, or sync=, got '{toks[3]}'")
                dur_rel = float(rel_kw["dur"]) if "dur" in rel_kw else max(0.05, sc_end - t0)
                t1 = t0 + dur_rel
                t0_e, t1_e = f"{t0:.4f}s", f"{t1:.4f}s"

            rest = toks[4:]
            v_from: Any = 0.0
            v_to: Any = 1.0
            curve_name = "snap"
            kw_toks: List[str] = []
            if "->" in rest:
                arrow_i = rest.index("->")
                v_from = _parse_scalar(rest[arrow_i - 1], sym_consts)
                v_to = _parse_scalar(rest[arrow_i + 1], sym_consts)
                after = rest[arrow_i + 2 :]
                for t in after:
                    if t.startswith("~"):
                        curve_name = t[1:]
                    elif "=" not in t and t in prog.curves:
                        curve_name = t
                    elif "=" not in t and t == "linear":
                        curve_name = "lin"
                    else:
                        kw_toks.append(t)
            else:
                for t in rest:
                    if t.startswith("~"):
                        curve_name = t[1:]
                    elif "=" not in t and ".." in t:
                        vf_s, vt_s = t.split("..", 1)
                        v_from = _parse_scalar(vf_s, sym_consts)
                        v_to = _parse_scalar(vt_s, sym_consts)
                    elif "=" not in t and t in prog.curves:
                        curve_name = t
                    elif "=" not in t and t == "linear":
                        curve_name = "lin"
                    else:
                        kw_toks.append(t)

            if curve_name not in prog.curves:
                raise KineSyntaxError(f"Line {line_no}: Undefined curve '~{curve_name}'")

            tr_props = _parse_kwargs(kw_toks, sym_consts)
            clip_dur = max(1e-3, t1 - t0)
            if "overhang" in tr_props:
                ov_raw = tr_props["overhang"]
                if isinstance(ov_raw, str) and ov_raw.strip().lower().endswith("x"):
                    mult = max(1.0, float(ov_raw.strip()[:-1]))
                    tr_props["overhang_sec"] = round(clip_dur * (mult - 1.0), 6)
                else:
                    tr_props["overhang_sec"] = max(0.0, float(ov_raw))
            if "pre_roll" in tr_props:
                tr_props["pre_roll_sec"] = max(0.0, float(tr_props["pre_roll"]))
            prog.tracks.append(
                TrackDecl(
                    target_id=eid,
                    prop=prop,
                    scene_id=current_scene,
                    t0_expr=t0_e,
                    t1_expr=t1_e,
                    t0=t0,
                    t1=t1,
                    v_from=v_from,
                    v_to=v_to,
                    curve_name=curve_name,
                    is_additive=is_add,
                    op=track_op,
                    props=tr_props,
                    line_no=line_no,
                )
            )
            prog.scenes[current_scene].source_lines.append(stripped)

        elif sigil == "?":
            head = toks[0][1:]
            if head == "at" and len(toks) >= 3:
                t_expr = toks[1]
                t_sec = resolve_time_expr(t_expr, prog.cues, beat_tracks, word_tracks)
                prog.witnesses.append(
                    WitnessDecl(
                        time_expr=t_expr,
                        time_sec=t_sec,
                        scene_id=current_scene,
                        predicates=toks[2:],
                        line_no=line_no,
                        t_end_sec=None,
                        contract_mode="point",
                    )
                )
            elif head == "during" and len(toks) >= 3:
                r_tok = toks[1]
                if ".." not in r_tok:
                    raise KineSyntaxError(f"Line {line_no}: ?during expects t0..t1, got '{r_tok}'")
                s0_e, s1_e = r_tok.split("..", 1)
                wt0 = resolve_time_expr(s0_e, prog.cues, beat_tracks, word_tracks)
                wt1 = resolve_time_expr(s1_e, prog.cues, beat_tracks, word_tracks)
                prog.witnesses.append(
                    WitnessDecl(
                        time_expr=r_tok,
                        time_sec=min(wt0, wt1),
                        t_end_sec=max(wt0, wt1),
                        scene_id=current_scene,
                        predicates=toks[2:],
                        line_no=line_no,
                        contract_mode="during",
                    )
                )
            else:
                t_expr = head
                if t_expr.startswith("@") and len(t_expr) > 1 and (t_expr[1].isdigit() or t_expr[1] == "."):
                    t_expr = t_expr[1:]
                t_sec = resolve_time_expr(t_expr, prog.cues, beat_tracks, word_tracks)
                prog.witnesses.append(
                    WitnessDecl(
                        time_expr=t_expr,
                        time_sec=t_sec,
                        scene_id=current_scene,
                        predicates=toks[1:],
                        line_no=line_no,
                        t_end_sec=None,
                        contract_mode="point",
                    )
                )

    if len(prog.scenes) == 1 and "main" in prog.scenes and prog.scenes["main"].duration <= 0.0:
        prog.scenes["main"].duration = prog.duration
    else:
        max_end = max((s.start_time + s.duration for s in prog.scenes.values()), default=prog.duration)
        if max_end > prog.duration:
            prog.duration = max_end

    return prog


def apply_surgical_patch(base_source: str, patch_source: str) -> Tuple[str, Dict[str, Any]]:
    """Apply a content-addressed KINE-SSA `!patch` / `!del` delta without line numbers."""
    base_sha = hashlib.sha256(base_source.encode("utf-8")).hexdigest()[:12]
    lines = base_source.splitlines()
    deleted = 0
    replaced = 0
    inserted = 0

    for raw in patch_source.splitlines():
        s = raw.strip()
        if not s or s.startswith(";"):
            continue
        toks = _tokenize_line(s)
        if toks[0] == "!patch":
            kw = _parse_kwargs(toks[1:])
            req_sha = kw.get("base_sha")
            if req_sha and str(req_sha) != base_sha:
                raise KineSyntaxError(
                    f"ERR_PATCH_SHA_MISMATCH: expected base_sha={req_sha}, actual={base_sha}"
                )
            continue
        if toks[0] == "!del":
            pattern = " ".join(toks[1:]).strip()
            new_lines = []
            for l in lines:
                lt = " ".join(_tokenize_line(l.strip()))
                if lt.startswith(pattern):
                    deleted += 1
                else:
                    new_lines.append(l)
            lines = new_lines
            continue
        sig = toks[0][0]
        if sig in ("#", "@", "~"):
            key_prefix = toks[0]
            found = False
            for idx, l in enumerate(lines):
                lt = _tokenize_line(l.strip())
                if lt and lt[0] == key_prefix:
                    lines[idx] = s
                    replaced += 1
                    found = True
                    break
            if not found:
                lines.append(s)
                inserted += 1
        elif sig == ">" and len(toks) >= 4:
            key_t = toks[:4]
            found = False
            for idx, l in enumerate(lines):
                lt = _tokenize_line(l.strip())
                if len(lt) >= 4 and lt[:4] == key_t:
                    lines[idx] = s
                    replaced += 1
                    found = True
                    break
            if not found:
                lines.append(s)
                inserted += 1
        else:
            lines.append(s)
            inserted += 1

    patched = "\n".join(lines) + "\n"
    new_sha = hashlib.sha256(patched.encode("utf-8")).hexdigest()[:12]
    return patched, {
        "base_sha": base_sha,
        "new_sha": new_sha,
        "deleted": deleted,
        "replaced": replaced,
        "inserted": inserted,
    }
