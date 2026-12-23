"""KINE-TP v1.0 — AI-First Temporal-Perceptual DSL Lexer, Parser, Canonicalizer & Surgical Patcher.

Implements the unanimous 6-agent consensus architecture for KINE Engine v5.4:
- Timebase `!tb 10k`: integer deci-milliseconds (1u = 0.1ms = 1e-4 s) lowered via round(n*1e-4, 6).
- Asymmetric 2-Layer Separation:
    * Left of ';'  (Canonical Core): Authoritative, hashed for `base_sha`, 1:1 bijective to KineProgram.
    * Right of ';' / `;@` (Ephemeral Sidecar): Engine-computed perceptual hints (`[F:idx@t]`, `act:`,
      `CARRY(p,v)`, `v_profile`, `gamma`, sparse `@opt`) — auto-stripped on write/hash.
- Strict Guardrails:
    * Frame-index references `[F:idx]` are FORBIDDEN in tracks/transitions (FPS-invariance).
    * Heaviside `~step` / `~step_end` is FORBIDDEN on `+`, `*`, and SO(3) 3D rotation (`rx,ry,r`).
    * Relational phase chaining `[|o...]`, `[|a...]`, `[|p ...]` is strictly acyclic.
    * Full `loop_mode` (`%c`, `%p`, `%o`, `%k`) coverage for `eval_looped_curve`.
    * Canonical surgical patch keys `#e.p:op@t0` disambiguate simultaneous `=`/`+`/`*` tracks.
    * Single-space normalization for deterministic BPE leading-space merges.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from ..curves import (
    CURVE_PRESETS,
    CurveSpec,
    build_longtail_curve,
    classify_curve_feel,
    synthesize_universal_curve,
)
from ..dsl import KineSyntaxError, _parse_scalar, _split_top_level, _tokenize_line, resolve_time_expr

# 1-token BPE channel map <-> KINE-SSA v5.4 property paths
TP_TO_KINE_CHAN: Dict[str, str] = {
    "px": "pos.x",
    "py": "pos.y",
    "pz": "pos.z",
    "sx": "scale.x",
    "sy": "scale.y",
    "s": "scale",
    "r": "rot",
    "rx": "rot.x",
    "ry": "rot.y",
    "o": "opacity",
    "zm": "zoom",
    "pu": "pin_u",
    "wt": "waypoints_t",
    "tr": "time_remap",
    "t": "t",
    "rev": "reveal",
    "te": "trim.end",
    "ts": "trim.start",
    "bw": "box.w",
    "bh": "box.h",
    "bl": "blur",
    "rad": "radius",
    "sw": "stroke_w",
    "mf": "mask_feather",
    "me": "mask_expand",
    "val": "value",
    "tx": "target.x",
    "ty": "target.y",
    "fov": "fov_y",
    "fill": "fill",
    "stroke": "stroke",
}

KINE_TO_TP_CHAN: Dict[str, str] = {v: k for k, v in TP_TO_KINE_CHAN.items()}
KINE_TO_TP_CHAN.update({"rot.z": "r", "rot_z": "r", "rot_x": "rx", "rot_y": "ry", "color": "fill"})

TP_LOOP_FLAGS: Dict[str, str] = {
    "%c": "cycle",
    "%p": "pingpong",
    "%o": "offset",
    "%k": "continue",
}
KINE_TO_TP_LOOP: Dict[str, str] = {v: k for k, v in TP_LOOP_FLAGS.items()}

ONSET_CODE_MAP: Dict[str, str] = {
    "w": "weighted",
    "i": "impulse",
    "a": "anticipation",
    "s": "steady",
}
ONSET_TO_CODE: Dict[str, str] = {v: k for k, v in ONSET_CODE_MAP.items()}

SO3_ROT_CHANS = frozenset({"r", "rx", "ry", "rot", "rot.x", "rot.y", "rot.z"})

# Short property aliases in entity declarations
TP_ENTITY_PROP_MAP: Dict[str, str] = {
    "zm": "zoom",
    "par": "parallax",
    "fix": "fixed",
    "sz": "size",
    "o": "opacity",
    "r": "radius",
    "sw": "stroke_w",
}


class KineTPSyntaxError(KineSyntaxError):
    """Raised when KINE-TP v1.0 grammar or temporal invariants are violated."""


def dms_to_sec(dms: int) -> float:
    """Convert 10kHz integer deci-milliseconds to exact 6-decimal seconds."""
    return round(int(dms) * 1e-4, 6)


def sec_to_dms(sec: float) -> int:
    """Convert seconds to 10kHz integer deci-milliseconds."""
    return int(round(float(sec) * 10000.0))


@dataclass
class TPOpticalEvent:
    kind: str  # 'M', 'P', 'O', 'T', 'MORPH', 'WIPE', 'FLASH', 'V'
    value: float = 0.0
    other_id: str = ""
    t_dms: Optional[int] = None
    extra: str = ""

    def format_compact(self) -> str:
        if self.kind == "M":
            return f"M{int(round(self.value))}"
        if self.kind == "P":
            return f"P{int(round(self.value))}#{self.other_id}"
        if self.kind == "O":
            return f"O#{self.other_id}"
        if self.kind == "T":
            if self.t_dms is not None:
                return f"T#{self.other_id}@{self.t_dms}"
            return f"T#{self.other_id}"
        if self.kind == "MORPH":
            return f"MORPH({self.extra})" if self.extra else "MORPH"
        if self.kind == "WIPE":
            return f"WIPE({self.extra})" if self.extra else "WIPE"
        if self.kind == "FLASH":
            return f"FLASH({int(round(self.value))})" if self.value > 0 else "FLASH"
        return "V"


@dataclass
class TPSidecar:
    v_profile: str = ""  # 10-digit string '0'..'9'
    gamma_x10: int = 0
    morph_suffix: str = ""  # '', '-', '+18'
    optical: List[TPOpticalEvent] = field(default_factory=list)
    raw: str = ""

    def format_compact(self) -> str:
        parts: List[str] = []
        if self.v_profile:
            parts.append(f"v:{self.v_profile} g{self.gamma_x10}{self.morph_suffix}")
        if self.optical:
            tags = ",".join(ev.format_compact() for ev in self.optical)
            parts.append(f"o:{tags}")
        return " ".join(parts)


@dataclass
class TPCheckpoint:
    frame_idx: int
    t_dms: int
    active: List[Tuple[str, float]] = field(default_factory=list)  # [(eid, z), ...]
    carries: Dict[str, Tuple[float, float, float, float]] = field(default_factory=dict)  # eid -> (x, y, vx, vy)
    line_no: int = 0

    def format_compact(self) -> str:
        act_str = ",".join(f"#{eid}(z{int(z) if float(z).is_integer() else round(z, 1)})" for eid, z in self.active)
        segs = [f"F:{self.frame_idx}@{self.t_dms}", f"act:{act_str}"]
        for eid, (x, y, vx, vy) in self.carries.items():
            segs.append(f"#{eid}:{int(round(x))},{int(round(y))},{int(round(vx))},{int(round(vy))}")
        return ";@ [" + "|".join(segs) + "]"


@dataclass
class TPEntity:
    id: str
    kind: str
    scene_id: str
    props: Dict[str, Any] = field(default_factory=dict)
    parent: str = ""
    pin: str = ""
    line_no: int = 0


@dataclass
class TPTrack:
    target_id: str
    chan: str  # 1-token TP channel code (e.g. 'px')
    kine_prop: str  # KINE property path (e.g. 'pos.x')
    scene_id: str
    op: str  # '=', '+', '*', '~'
    t0_expr: str
    t1_expr: str
    t0_dms: int = 0
    t1_dms: int = 0
    v_from: Any = 0.0
    v_to: Any = 1.0
    curve_raw: str = "~u(w,250,550,s)"
    curve_spec: CurveSpec = field(default_factory=lambda: CURVE_PRESETS["snap"])
    pre_roll_dms: int = 0
    overhang_dms: int = 0
    loop_mode: str = ""  # '', 'cycle', 'pingpong', 'offset', 'continue'
    is_relational: bool = False
    rel_kind: str = ""  # '', 'overlap', 'after', 'sync_peak'
    rel_val: float = 0.0
    rel_dur_dms: int = 0
    driver_props: Dict[str, Any] = field(default_factory=dict)
    extra_props: Dict[str, Any] = field(default_factory=dict)
    sidecar: Optional[TPSidecar] = None
    line_no: int = 0

    @property
    def patch_key(self) -> str:
        """Canonical surgical patch address key: #e.p:op@t0."""
        anchor = f"[|{self.rel_kind}]" if self.is_relational and not self.t0_expr else self.t0_expr
        return f"#{self.target_id}.{self.chan}:{self.op}@{anchor}"


@dataclass
class TPTransition:
    from_scene: str
    to_scene: str
    kind: str
    t0_expr: str
    t1_expr: str
    t0_dms: int = 0
    t1_dms: int = 0
    props: Dict[str, Any] = field(default_factory=dict)
    sidecar: Optional[TPSidecar] = None
    line_no: int = 0


@dataclass
class TPScene:
    id: str
    dur_dms: int = 0
    start_dms: int = 0
    props: Dict[str, Any] = field(default_factory=dict)


@dataclass
class TPWitness:
    t_expr: str
    t_dms: int
    scene_id: str
    predicates: List[str] = field(default_factory=list)
    line_no: int = 0


@dataclass
class KineTPProgram:
    timebase_hz: int = 10000
    width: int = 1920
    height: int = 1080
    fps: int = 60
    dur_dms: int = 30000
    bg_color: str = "#0B1020"
    profile: str = "none"
    cues_dms: Dict[str, int] = field(default_factory=dict)
    cues_raw: Dict[str, str] = field(default_factory=dict)
    curve_aliases: Dict[str, Tuple[str, CurveSpec]] = field(default_factory=dict)
    scenes: Dict[str, TPScene] = field(default_factory=dict)
    comps: Dict[str, TPScene] = field(default_factory=dict)
    scene_order: List[str] = field(default_factory=list)
    audio_decls: List[str] = field(default_factory=list)
    entities: Dict[str, TPEntity] = field(default_factory=dict)
    tracks: List[TPTrack] = field(default_factory=list)
    transitions: List[TPTransition] = field(default_factory=list)
    witnesses: List[TPWitness] = field(default_factory=list)
    checkpoints: List[TPCheckpoint] = field(default_factory=list)
    canonical_sha256: str = ""
    raw_source: str = ""


def _split_core_and_sidecar(line: str) -> Tuple[str, str]:
    """Split a KINE-TP line into (canonical_core, ephemeral_sidecar) respecting quotes."""
    in_q = False
    for i, ch in enumerate(line):
        if ch == '"' and (i == 0 or line[i - 1] != "\\"):
            in_q = not in_q
        elif not in_q and ch == ";":
            return line[:i].strip(), line[i + 1 :].strip()
    return line.strip(), ""


def normalize_canonical_line(core: str) -> str:
    """Enforce strict single-space normalization for deterministic BPE leading-space merges."""
    if not core:
        return ""
    toks = _tokenize_line(core)
    return " ".join(toks)


def strip_ephemeral_sidecars(source: str) -> str:
    """Strip all Zone 3 ephemeral sidecars (`;...`, `;@...`) and normalize Canonical Core spacing."""
    out_lines: List[str] = []
    for raw in source.splitlines():
        s = raw.strip()
        if not s or s.startswith(";") or s.startswith("//"):
            continue
        core, _ = _split_core_and_sidecar(s)
        if core:
            out_lines.append(normalize_canonical_line(core))
    return "\n".join(out_lines)


def canonical_sha256(source: str) -> str:
    """Compute sidecar-invariant canonical SHA-256 (12-hex prefix matching KINE v5.4)."""
    clean = strip_ephemeral_sidecars(source)
    return hashlib.sha256(clean.encode("utf-8")).hexdigest()[:12]


def parse_tp_curve(raw_spec: str, aliases: Optional[Dict[str, Tuple[str, CurveSpec]]] = None) -> CurveSpec:
    """Parse KINE-TP v1.0 fixed-point per-mille curve constructor into exact KINE v5.4 CurveSpec."""
    s = raw_spec.strip()
    if s.startswith("~"):
        s = s[1:]
    if aliases and s in aliases:
        return aliases[s][1]
    if s in ("step", "hold"):
        return CurveSpec("step", (), "step")
    if s == "step_end":
        return CurveSpec("step_end", (), "step_end")
    if s in ("lin", "linear"):
        return CurveSpec("linear", (), "lin")
    if s in CURVE_PRESETS:
        return CURVE_PRESETS[s]

    if s.startswith("u(") and s.endswith(")"):
        parts = [p.strip() for p in _split_top_level(s[2:-1], ",") if p.strip()]
        if len(parts) != 4:
            raise KineTPSyntaxError(f"~u() requires 4 args (onset,peak_mille,sharp_mille,settle), got '{raw_spec}'")
        onset = ONSET_CODE_MAP.get(parts[0].lower(), parts[0].lower())
        peak_at = int(parts[1]) / 1000.0
        sharp = int(parts[2]) / 1000.0
        st_raw = parts[3].lower()
        if st_raw == "s":
            settle = "stop"
        elif st_raw == "g":
            settle = "glide"
        elif st_raw == "o":
            settle = "overshoot"
        elif st_raw.startswith("o(") and st_raw.endswith(")"):
            amp = int(st_raw[2:-1]) / 1000.0
            settle = f"overshoot({amp:.3f})"
        elif st_raw.startswith("k(") and st_raw.endswith(")"):
            steps = int(st_raw[2:-1])
            settle = f"step({steps})"
        else:
            settle = st_raw
        return synthesize_universal_curve(onset=onset, peak_at=peak_at, sharpness=sharp, settle=settle, name=s)

    if s.startswith("bz(") and s.endswith(")"):
        nums = [int(x.strip()) for x in s[3:-1].split(",")]
        if len(nums) != 4:
            raise KineTPSyntaxError(f"~bz() requires 4 signed per-mille ints, got '{raw_spec}'")
        x1, y1, x2, y2 = nums
        if not (0 <= x1 <= 1000 and 0 <= x2 <= 1000):
            raise KineTPSyntaxError(f"~bz() x1,x2 must be in [0,1000], got ({x1},{x2})")
        if not (-500 <= y1 <= 1650 and -500 <= y2 <= 1650):
            raise KineTPSyntaxError(f"~bz() y1,y2 must be in [-500,1650], got ({y1},{y2})")
        return CurveSpec("bezier", (x1 / 1000.0, y1 / 1000.0, x2 / 1000.0, y2 / 1000.0), s)

    if s.startswith("bz4(") and s.endswith(")"):
        nums = [int(x.strip()) for x in s[4:-1].split(",")]
        if len(nums) != 4:
            raise KineTPSyntaxError(f"~bz4() requires 4 per-10k ints, got '{raw_spec}'")
        x1, y1, x2, y2 = nums
        if not (0 <= x1 <= 10000 and 0 <= x2 <= 10000):
            raise KineTPSyntaxError(f"~bz4() x1,x2 must be in [0,10000], got ({x1},{x2})")
        return CurveSpec("bezier", (x1 / 10000.0, y1 / 10000.0, x2 / 10000.0, y2 / 10000.0), s)

    if s.startswith("gb(") and s.endswith(")"):
        nums = [int(x.strip()) for x in s[3:-1].split(",")]
        if len(nums) != 5:
            raise KineTPSyntaxError(f"~gb() requires 5 per-mille ints (x1,y1,x2,y2,eta), got '{raw_spec}'")
        return CurveSpec("glide_bezier", tuple(n / 1000.0 for n in nums), s)

    if s.startswith("lt(") and s.endswith(")"):
        nums = [int(x.strip()) for x in s[3:-1].split(",")]
        if len(nums) != 2:
            raise KineTPSyntaxError(f"~lt() requires 2 per-mille ints (punch,glide), got '{raw_spec}'")
        return build_longtail_curve(punch=nums[0] / 1000.0, glide=nums[1] / 1000.0)

    if s.startswith("sp(") and s.endswith(")"):
        nums = [int(x.strip()) for x in s[3:-1].split(",")]
        if len(nums) != 2:
            raise KineTPSyntaxError(f"~sp() requires 2 per-mille ints (settle,overshoot), got '{raw_spec}'")
        return CurveSpec("spring", (nums[0] / 1000.0, nums[1] / 1000.0), s)

    if s.startswith("ez(") and s.endswith(")"):
        ratio_mille = int(s[3:-1].strip())
        if not (100 <= ratio_mille <= 10000):
            raise KineTPSyntaxError(f"~ez() ratio must be in [100,10000] per-mille, got {ratio_mille}")
        return CurveSpec("exp_zoom", (ratio_mille / 1000.0,), s)

    raise KineTPSyntaxError(f"Unknown KINE-TP curve constructor '{raw_spec}'")


def _parse_sidecar(side_str: str) -> Optional[TPSidecar]:
    if not side_str:
        return None
    sc = TPSidecar(raw=side_str)
    for tok in side_str.split():
        if tok.startswith("v:") and len(tok) == 12 and tok[2:].isdigit():
            sc.v_profile = tok[2:]
        elif tok.startswith("g") and len(tok) >= 2 and tok[1].isdigit():
            m = re.match(r"^g(\d+)(-|\+\d+)?$", tok)
            if m:
                sc.gamma_x10 = int(m.group(1))
                sc.morph_suffix = m.group(2) or ""
        elif tok.startswith("o:"):
            for item in tok[2:].split(","):
                item = item.strip()
                if not item:
                    continue
                if item == "V":
                    sc.optical.append(TPOpticalEvent("V"))
                elif item.startswith("M") and item[1:].isdigit():
                    sc.optical.append(TPOpticalEvent("M", value=float(item[1:])))
                elif item.startswith("P") and "#" in item:
                    pct_s, oid = item[1:].split("#", 1)
                    sc.optical.append(TPOpticalEvent("P", value=float(pct_s), other_id=oid))
                elif item.startswith("O#"):
                    sc.optical.append(TPOpticalEvent("O", value=100.0, other_id=item[2:]))
                elif item.startswith("T#"):
                    rest = item[2:]
                    if "@" in rest:
                        oid, td = rest.split("@", 1)
                        sc.optical.append(TPOpticalEvent("T", other_id=oid, t_dms=int(td)))
                    else:
                        sc.optical.append(TPOpticalEvent("T", other_id=rest))
                elif item.startswith("MORPH"):
                    ex = item[6:-1] if "(" in item and item.endswith(")") else ""
                    sc.optical.append(TPOpticalEvent("MORPH", extra=ex))
                elif item.startswith("WIPE"):
                    ex = item[5:-1] if "(" in item and item.endswith(")") else ""
                    sc.optical.append(TPOpticalEvent("WIPE", extra=ex))
                elif item.startswith("FLASH"):
                    val = float(item[6:-1]) if "(" in item and item.endswith(")") else 1.0
                    sc.optical.append(TPOpticalEvent("FLASH", value=val))
    return sc


def _parse_checkpoint(raw_line: str, line_no: int) -> Optional[TPCheckpoint]:
    m = re.match(r"^;@\s*\[(.*)\]\s*$", raw_line.strip())
    if not m:
        return None
    segs = m.group(1).split("|")
    if len(segs) < 2:
        return None
    fm = re.match(r"^F:(\d+)@(-?\d+)$", segs[0].strip())
    if not fm:
        return None
    cp = TPCheckpoint(frame_idx=int(fm.group(1)), t_dms=int(fm.group(2)), line_no=line_no)
    for seg in segs[1:]:
        seg = seg.strip()
        if seg.startswith("act:"):
            for item in seg[4:].split(","):
                im = re.match(r"^#([A-Za-z0-9_.-]+)\(z(-?\d+(?:\.\d+)?)\)$", item.strip())
                if im:
                    cp.active.append((im.group(1), float(im.group(2))))
        elif seg.startswith("#") and ":" in seg:
            eid, vals_s = seg[1:].split(":", 1)
            nums = [float(x) for x in vals_s.split(",")]
            if len(nums) >= 4:
                cp.carries[eid] = (nums[0], nums[1], nums[2], nums[3])
    return cp


_FRAME_REF_RE = re.compile(r"(?:^|[\s\[.,])F:\d+|\[F\d+")


def _resolve_tp_time_dms(
    expr: str,
    cues_dms: Dict[str, int],
    beat_tracks: Optional[Dict[str, List[float]]] = None,
    word_tracks: Optional[Dict[str, Dict[str, Tuple[float, float]]]] = None,
    line_no: int = 0,
) -> int:
    """Resolve KINE-TP 10kHz time expression to integer dms, rejecting frame-index references."""
    s = expr.strip()
    if not s:
        return 0
    if _FRAME_REF_RE.search(s):
        raise KineTPSyntaxError(
            f"Line {line_no}: Frame-index reference '{expr}' is FORBIDDEN in KINE-TP tracks "
            f"(violates FPS-invariance; use 10kHz integer dms or @cue)."
        )
    # Fast path: plain integer dms
    if re.fullmatch(r"[+-]?\d+", s):
        return int(s)

    # Split additive terms preserving quotes/parens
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

    total_dms = 0
    cues_sec = {k: dms_to_sec(v) for k, v in cues_dms.items()}
    for p in parts:
        p = p.strip()
        if not p:
            continue
        sign = 1
        if p.startswith("+"):
            p = p[1:].strip()
        elif p.startswith("-"):
            sign = -1
            p = p[1:].strip()

        if re.fullmatch(r"\d+", p):
            total_dms += sign * int(p)
        elif p.startswith("@") and "." not in p and "[" not in p:
            cname = p[1:]
            if cname not in cues_dms:
                raise KineTPSyntaxError(f"Line {line_no}: Undefined cue '@{cname}' in '{expr}'")
            total_dms += sign * cues_dms[cname]
        elif p.startswith("@"):
            # Delegate @bgm.beat[i] / @vo.word(...).start to KINE v5.4 exact resolver (48kHz/240Hz)
            sec_val = resolve_time_expr(p, cues_sec, beat_tracks=beat_tracks, word_tracks=word_tracks)
            total_dms += sign * sec_to_dms(sec_val)
        elif p.endswith("ms"):
            total_dms += sign * int(round(float(p[:-2]) * 10.0))
        elif p.endswith("s"):
            total_dms += sign * sec_to_dms(float(p[:-1]))
        else:
            raise KineTPSyntaxError(f"Line {line_no}: Invalid 10kHz time token '{p}' in '{expr}'")
    return total_dms


def parse_kine_tp(
    source: str,
    beat_tracks: Optional[Dict[str, List[float]]] = None,
    word_tracks: Optional[Dict[str, Dict[str, Tuple[float, float]]]] = None,
) -> KineTPProgram:
    """Parse a KINE-TP v1.0 document into a validated KineTPProgram AST."""
    prog = KineTPProgram(
        raw_source=source,
        canonical_sha256=canonical_sha256(source),
    )
    prog.cues_dms["t0"] = 0
    current_scene = "main"
    prog.scenes["main"] = TPScene(id="main")
    prog.scene_order.append("main")
    in_global = False
    in_comp = False
    has_tb = False

    for line_no, raw_line in enumerate(source.splitlines(), start=1):
        s = raw_line.strip()
        if not s or s.startswith("//"):
            continue
        if s.startswith(";@"):
            cp = _parse_checkpoint(s, line_no)
            if cp is not None:
                prog.checkpoints.append(cp)
            continue
        if s.startswith(";"):
            continue

        core, side_str = _split_core_and_sidecar(s)
        if not core:
            continue
        sidecar = _parse_sidecar(side_str)
        toks = _tokenize_line(core)
        if not toks:
            continue
        head = toks[0]

        if head == "!tb":
            if len(toks) < 2 or toks[1].lower() != "10k":
                raise KineTPSyntaxError(f"Line {line_no}: KINE-TP v1.0 requires '!tb 10k'")
            prog.timebase_hz = 10000
            has_tb = True
            continue

        if head == "!c":
            if len(toks) < 3:
                raise KineTPSyntaxError(f"Line {line_no}: '!c' requires WxH@fps and duration (dms)")
            m_wh = re.match(r"^(\d+)x(\d+)@(\d+)$", toks[1])
            if not m_wh:
                raise KineTPSyntaxError(f"Line {line_no}: Invalid canvas spec '{toks[1]}', expected WxH@fps")
            prog.width = int(m_wh.group(1))
            prog.height = int(m_wh.group(2))
            prog.fps = int(m_wh.group(3))
            prog.dur_dms = _resolve_tp_time_dms(toks[2], prog.cues_dms, beat_tracks, word_tracks, line_no)
            for t in toks[3:]:
                if t.startswith("#") and len(t) in (7, 9):
                    prog.bg_color = t
                elif t.startswith("profile="):
                    prog.profile = t.split("=", 1)[1]
                elif t.startswith("bg="):
                    prog.bg_color = t.split("=", 1)[1]
            continue

        if head == "!s":
            if len(toks) < 3:
                raise KineTPSyntaxError(f"Line {line_no}: '!s' requires scene_id and dur_dms")
            sid = toks[1]
            dur_d = _resolve_tp_time_dms(toks[2], prog.cues_dms, beat_tracks, word_tracks, line_no)
            props: Dict[str, Any] = {}
            at_dms: Optional[int] = None
            for t in toks[3:]:
                if "=" in t:
                    k, v = t.split("=", 1)
                    if k == "at":
                        at_dms = _resolve_tp_time_dms(v, prog.cues_dms, beat_tracks, word_tracks, line_no)
                    else:
                        props[k] = _parse_scalar(v)
            if "main" in prog.scenes and len(prog.scenes) == 1 and prog.scenes["main"].dur_dms == 0:
                del prog.scenes["main"]
                prog.scene_order.remove("main")
            if at_dms is None:
                at_dms = sum(prog.scenes[x].dur_dms for x in prog.scene_order)
            prog.scenes[sid] = TPScene(id=sid, dur_dms=dur_d, start_dms=at_dms, props=props)
            if sid not in prog.scene_order:
                prog.scene_order.append(sid)
            current_scene = sid
            in_global = False
            in_comp = False
            prog.cues_dms[f"{sid}.start"] = at_dms
            prog.cues_dms[f"{sid}.end"] = at_dms + dur_d
            prog.cues_dms["start"] = at_dms
            prog.cues_dms["end"] = at_dms + dur_d
            prog.cues_dms["cut"] = at_dms + dur_d
            continue

        if head == "!comp":
            if len(toks) < 3:
                raise KineTPSyntaxError(f"Line {line_no}: '!comp' requires comp_id and dur_dms")
            cid = toks[1]
            dur_d = _resolve_tp_time_dms(toks[2], prog.cues_dms, beat_tracks, word_tracks, line_no)
            prog.comps[cid] = TPScene(id=cid, dur_dms=dur_d, start_dms=0)
            current_scene = f"__comp__{cid}"
            in_comp = True
            in_global = False
            continue

        if head == "!global":
            current_scene = "__global__"
            in_global = True
            in_comp = False
            continue

        if head == "!audio":
            prog.audio_decls.append(core)
            continue

        if head in ("!patch", "!del"):
            continue

        if head.startswith("@"):
            if len(toks) < 2:
                raise KineTPSyntaxError(f"Line {line_no}: Cue '{head}' requires time expression")
            cname = head[1:]
            t_dms = _resolve_tp_time_dms(toks[1], prog.cues_dms, beat_tracks, word_tracks, line_no)
            prog.cues_dms[cname] = t_dms
            prog.cues_raw[cname] = toks[1]
            continue

        if head.startswith("~"):
            if len(toks) < 2:
                raise KineTPSyntaxError(f"Line {line_no}: Curve alias '{head}' requires spec")
            aname = head[1:]
            raw_c = toks[2] if (len(toks) >= 3 and toks[1] == "=") else toks[1]
            cspec = parse_tp_curve(raw_c, prog.curve_aliases)
            prog.curve_aliases[aname] = (raw_c, cspec)
            continue

        if head.startswith("#"):
            if len(toks) < 2:
                raise KineTPSyntaxError(f"Line {line_no}: Entity '{head}' requires kind")
            eid = head[1:]
            kind = toks[1]
            if kind == "sim.rigid":
                raise KineTPSyntaxError(f"Line {line_no}: 'sim.rigid' is BANNED (violates O(1) seek)")
            if eid in prog.entities:
                raise KineTPSyntaxError(f"Line {line_no}: SSA violation — duplicate entity '#{eid}'")
            props: Dict[str, Any] = {}
            parent_id = ""
            pin_ref = ""
            for tok in toks[2:]:
                if tok.startswith("^#"):
                    parent_id = tok[2:]
                    props["parent"] = f"#{parent_id}"
                elif tok.startswith("&#"):
                    pin_ref = tok[1:]
                    props["pin"] = pin_ref
                elif tok.startswith("(") and tok.endswith(")") and "pos" not in props:
                    props["pos"] = _parse_scalar(tok)
                elif tok.startswith('"') and tok.endswith('"') and "txt" not in props:
                    props["txt"] = _parse_scalar(tok)
                elif "=" in tok:
                    k, v = tok.split("=", 1)
                    k_norm = TP_ENTITY_PROP_MAP.get(k, k)
                    val = _parse_scalar(v)
                    if k == "par" and isinstance(val, (int, float)) and val > 1.0:
                        val = round(val / 1000.0, 4)
                    elif k == "fix" and isinstance(val, int):
                        val = bool(val)
                    props[k_norm] = val
            prog.entities[eid] = TPEntity(
                id=eid,
                kind=kind,
                scene_id=current_scene,
                props=props,
                parent=parent_id,
                pin=pin_ref,
                line_no=line_no,
            )
            continue

        if head.startswith(">#") and "->#" in head:
            # Chronological TransitionDecl: >#s1->#s2 trans.whip 6500..8000 dir=L flow=carry_vel
            if len(toks) < 3:
                raise KineTPSyntaxError(f"Line {line_no}: Incomplete transition statement '{core}'")
            left, right = head[2:].split("->#", 1)
            tkind = toks[1]
            span = toks[2]
            if ".." not in span:
                raise KineTPSyntaxError(f"Line {line_no}: Transition requires t0..t1 span, got '{span}'")
            t0_e, t1_e = span.split("..", 1)
            t0_d = _resolve_tp_time_dms(t0_e, prog.cues_dms, beat_tracks, word_tracks, line_no)
            if t1_e.startswith("+"):
                t1_d = t0_d + _resolve_tp_time_dms(t1_e[1:], prog.cues_dms, beat_tracks, word_tracks, line_no)
            else:
                t1_d = _resolve_tp_time_dms(t1_e, prog.cues_dms, beat_tracks, word_tracks, line_no)
            kw: Dict[str, Any] = {}
            for tok in toks[3:]:
                if "=" in tok:
                    k, v = tok.split("=", 1)
                    kw[k] = _parse_scalar(v)
            prog.transitions.append(
                TPTransition(
                    from_scene=left,
                    to_scene=right,
                    kind=tkind,
                    t0_expr=t0_e,
                    t1_expr=t1_e,
                    t0_dms=t0_d,
                    t1_dms=t1_d,
                    props=kw,
                    sidecar=sidecar,
                    line_no=line_no,
                )
            )
            continue

        if head.startswith(">"):
            # TrackDecl: >t0..t1 #e.p op v0>v1 ~curve [<pre >ovh] [%c|%p|%o|%k]
            span_tok = head[1:]
            if not span_tok:
                raise KineTPSyntaxError(f"Line {line_no}: Missing time span after '>'")
            if len(toks) < 4:
                raise KineTPSyntaxError(f"Line {line_no}: Incomplete track '{core}'")
            ent_chan = toks[1]
            if not ent_chan.startswith("#") or "." not in ent_chan:
                raise KineTPSyntaxError(f"Line {line_no}: Expected '#entity.chan', got '{ent_chan}'")
            eid, chan = ent_chan[1:].split(".", 1)
            kine_prop = TP_TO_KINE_CHAN.get(chan, chan)
            op_tok = toks[2]

            # Resolve time span (absolute/relative or relational [|o...|a...|p ...])
            is_rel = False
            rel_kind = ""
            rel_val = 0.0
            rel_dur_dms = 0
            t0_e = ""
            t1_e = ""
            if span_tok.startswith("[") and span_tok.endswith("]"):
                is_rel = True
                inner = span_tok[1:-1].strip()
                if _FRAME_REF_RE.search(inner):
                    raise KineTPSyntaxError(f"Line {line_no}: Frame-index reference forbidden in '{span_tok}'")
                rparts = inner.split()
                if len(rparts) < 2 or not rparts[1].startswith("+"):
                    raise KineTPSyntaxError(f"Line {line_no}: Relational span requires '[|oN/|aN/|p +dur]', got '{span_tok}'")
                anchor_tok = rparts[0]
                rel_dur_dms = int(rparts[1][1:])
                # Strictly acyclic: only look at previously parsed tracks in same scene
                prev_tr = None
                for cand in reversed(prog.tracks):
                    if cand.scene_id == current_scene and cand.target_id == eid:
                        prev_tr = cand
                        break
                if prev_tr is None:
                    for cand in reversed(prog.tracks):
                        if cand.scene_id == current_scene:
                            prev_tr = cand
                            break
                if prev_tr is None:
                    raise KineTPSyntaxError(
                        f"Line {line_no}: Acyclic violation — relational '{span_tok}' has no preceding track in scene '{current_scene}'"
                    )
                p_t0 = prev_tr.t0_dms
                p_t1 = prev_tr.t1_dms
                p_dur = max(1, p_t1 - p_t0)
                if anchor_tok.startswith("|o"):
                    rel_kind = "overlap"
                    rel_val = max(0.0, min(1.0, int(anchor_tok[2:]) / 1000.0))
                    t0_dms = p_t0 + int(round(rel_val * p_dur))
                elif anchor_tok.startswith("|a"):
                    rel_kind = "after"
                    rel_val = int(anchor_tok[2:])
                    t0_dms = p_t1 + int(rel_val)
                elif anchor_tok == "|p":
                    rel_kind = "sync_peak"
                    feel = classify_curve_feel(
                        prev_tr.curve_spec,
                        max(1e-4, dms_to_sec(p_dur)),
                        fps=prog.fps,
                        overhang_sec=dms_to_sec(prev_tr.overhang_dms),
                        pre_roll_sec=dms_to_sec(prev_tr.pre_roll_dms),
                    )
                    rel_val = float(feel["peak_at"])
                    t0_dms = p_t0 + int(round(rel_val * p_dur))
                else:
                    raise KineTPSyntaxError(f"Line {line_no}: Unknown relational anchor '{anchor_tok}'")
                t1_dms = t0_dms + rel_dur_dms
                t0_e = f"{t0_dms}"
                t1_e = f"+{rel_dur_dms}"
            else:
                if ".." not in span_tok:
                    raise KineTPSyntaxError(f"Line {line_no}: Track span requires 't0..t1', got '{span_tok}'")
                t0_e, t1_e = span_tok.split("..", 1)
                t0_dms = _resolve_tp_time_dms(t0_e, prog.cues_dms, beat_tracks, word_tracks, line_no)
                if t1_e.startswith("+"):
                    t1_dms = t0_dms + _resolve_tp_time_dms(t1_e[1:], prog.cues_dms, beat_tracks, word_tracks, line_no)
                else:
                    t1_dms = _resolve_tp_time_dms(t1_e, prog.cues_dms, beat_tracks, word_tracks, line_no)

            # Driver track: ~follow=#a.pos.x lag=60ms or ~audio=@bgm.bass gain=0.2
            if op_tok.startswith("~follow=") or op_tok.startswith("~audio="):
                drv_props: Dict[str, Any] = {}
                for dt in [op_tok[1:]] + toks[3:]:
                    if "=" in dt:
                        k, v = dt.split("=", 1)
                        drv_props[k] = _parse_scalar(v)
                prog.tracks.append(
                    TPTrack(
                        target_id=eid,
                        chan=chan,
                        kine_prop=kine_prop,
                        scene_id=current_scene,
                        op="~",
                        t0_expr=t0_e,
                        t1_expr=t1_e,
                        t0_dms=t0_dms,
                        t1_dms=t1_dms,
                        curve_raw="~lin",
                        curve_spec=CURVE_PRESETS["lin"],
                        driver_props=drv_props,
                        sidecar=sidecar,
                        line_no=line_no,
                    )
                )
                continue

            if op_tok not in ("=", "+", "*"):
                raise KineTPSyntaxError(f"Line {line_no}: Track operator must be '=', '+', '*', or '~driver', got '{op_tok}'")
            if len(toks) < 5:
                raise KineTPSyntaxError(f"Line {line_no}: Track requires 'v0>v1 ~curve', got '{core}'")

            val_range = toks[3]
            if ">" not in val_range:
                raise KineTPSyntaxError(f"Line {line_no}: Expected 'v0>v1', got '{val_range}'")
            vf_s, vt_s = val_range.split(">", 1)
            v_from = _parse_scalar(vf_s)
            v_to = _parse_scalar(vt_s)

            curve_tok = toks[4]
            curve_spec = parse_tp_curve(curve_tok, prog.curve_aliases)

            # Guardrail: Heaviside ~step/~step_end FORBIDDEN on '+', '*', and SO(3) rotation
            if curve_spec.kind in ("step", "step_end"):
                if op_tok in ("+", "*"):
                    raise KineTPSyntaxError(
                        f"Line {line_no}: C1/C2 violation — '{curve_tok}' is FORBIDDEN on '{op_tok}' tracks; use '=' base track."
                    )
                if chan in SO3_ROT_CHANS:
                    raise KineTPSyntaxError(
                        f"Line {line_no}: SO(3) continuity violation — '{curve_tok}' is FORBIDDEN on rotation channel '{chan}'."
                    )

            pre_dms = 0
            ovh_dms = 0
            loop_mode = ""
            extra_props: Dict[str, Any] = {}
            for mod in toks[5:]:
                if mod.startswith("<") and mod[1:].isdigit():
                    pre_dms = int(mod[1:])
                elif mod.startswith(">") and mod[1:].isdigit():
                    ovh_dms = int(mod[1:])
                elif mod in TP_LOOP_FLAGS:
                    loop_mode = TP_LOOP_FLAGS[mod]
                elif "=" in mod:
                    k, v = mod.split("=", 1)
                    extra_props[k] = _parse_scalar(v)
                else:
                    raise KineTPSyntaxError(f"Line {line_no}: Unknown track modifier '{mod}'")

            prog.tracks.append(
                TPTrack(
                    target_id=eid,
                    chan=chan,
                    kine_prop=kine_prop,
                    scene_id=current_scene,
                    op=op_tok,
                    t0_expr=t0_e,
                    t1_expr=t1_e,
                    t0_dms=t0_dms,
                    t1_dms=t1_dms,
                    v_from=v_from,
                    v_to=v_to,
                    curve_raw=curve_tok if curve_tok.startswith("~") else f"~{curve_tok}",
                    curve_spec=curve_spec,
                    pre_roll_dms=pre_dms,
                    overhang_dms=ovh_dms,
                    loop_mode=loop_mode,
                    is_relational=is_rel,
                    rel_kind=rel_kind,
                    rel_val=rel_val,
                    rel_dur_dms=rel_dur_dms,
                    extra_props=extra_props,
                    sidecar=sidecar,
                    line_no=line_no,
                )
            )
            continue

        if head.startswith("?"):
            t_expr = head[1:]
            t_dms = _resolve_tp_time_dms(t_expr, prog.cues_dms, beat_tracks, word_tracks, line_no)
            prog.witnesses.append(
                TPWitness(
                    t_expr=t_expr,
                    t_dms=t_dms,
                    scene_id=current_scene,
                    predicates=toks[1:],
                    line_no=line_no,
                )
            )
            continue

        raise KineTPSyntaxError(f"Line {line_no}: Unrecognized KINE-TP statement '{core}'")

    if len(prog.scenes) == 1 and "main" in prog.scenes and prog.scenes["main"].dur_dms == 0:
        prog.scenes["main"].dur_dms = prog.dur_dms
    else:
        max_end = max((sc.start_dms + sc.dur_dms for sc in prog.scenes.values()), default=prog.dur_dms)
        if max_end > prog.dur_dms:
            prog.dur_dms = max_end

    return prog


def _fmt_num(v: Any) -> str:
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, float):
        if v.is_integer():
            return str(int(v))
        return f"{v:.4f}".rstrip("0").rstrip(".")
    if isinstance(v, tuple):
        return "(" + ",".join(_fmt_num(x) for x in v) + ")"
    return str(v)


def format_tp_track(tr: TPTrack, include_sidecar: bool = True) -> str:
    """Serialize a single TPTrack with strict single-space BPE normalization."""
    if tr.is_relational:
        if tr.rel_kind == "overlap":
            span = f"[|o{int(round(tr.rel_val * 1000))} +{tr.rel_dur_dms}]"
        elif tr.rel_kind == "after":
            span = f"[|a{int(round(tr.rel_val))} +{tr.rel_dur_dms}]"
        else:
            span = f"[|p +{tr.rel_dur_dms}]"
    else:
        span = f"{tr.t0_expr}..{tr.t1_expr}"

    if tr.op == "~":
        drv_parts = [f"{k}={_fmt_num(v)}" for k, v in tr.driver_props.items()]
        core = f">{span} #{tr.target_id}.{tr.chan} ~{' '.join(drv_parts)}"
    else:
        parts = [
            f">{span}",
            f"#{tr.target_id}.{tr.chan}",
            tr.op,
            f"{_fmt_num(tr.v_from)}>{_fmt_num(tr.v_to)}",
            tr.curve_raw,
        ]
        if tr.pre_roll_dms > 0:
            parts.append(f"<{tr.pre_roll_dms}")
        if tr.overhang_dms > 0:
            parts.append(f">{tr.overhang_dms}")
        if tr.loop_mode and tr.loop_mode in KINE_TO_TP_LOOP:
            parts.append(KINE_TO_TP_LOOP[tr.loop_mode])
        for k, v in tr.extra_props.items():
            parts.append(f"{k}={_fmt_num(v)}")
        core = " ".join(parts)

    if include_sidecar and tr.sidecar:
        sc_txt = tr.sidecar.format_compact()
        if sc_txt:
            return f"{core} ;{sc_txt}"
    return core


def canonicalize_tp(prog: KineTPProgram, include_sidecars: bool = False) -> str:
    """Serialize KineTPProgram into canonical 3-Zone form with strict (t0, t1, #id, prop, op) ordering."""
    lines: List[str] = [
        "!tb 10k",
        f"!c {prog.width}x{prog.height}@{prog.fps} {prog.dur_dms} {prog.bg_color}"
        + (f" profile={prog.profile}" if prog.profile and prog.profile != "none" else ""),
    ]
    for ad in prog.audio_decls:
        lines.append(normalize_canonical_line(ad))
    for aname, (raw_c, _) in sorted(prog.curve_aliases.items()):
        lines.append(f"~{aname} {raw_c}")
    for cname, raw_expr in prog.cues_raw.items():
        lines.append(f"@{cname} {raw_expr}")

    # Emit global entities if any
    global_ents = [e for e in prog.entities.values() if e.scene_id == "__global__"]
    if global_ents:
        lines.append("!global")
        for ent in global_ents:
            lines.append(_format_tp_entity(ent))

    # Emit scenes with chronologically sorted Zone 2 stream
    for sid in prog.scene_order:
        sc = prog.scenes[sid]
        lines.append(f"!s {sc.id} {sc.dur_dms}")
        for ent in prog.entities.values():
            if ent.scene_id == sid:
                lines.append(_format_tp_entity(ent))

        sc_tracks = [tr for tr in prog.tracks if tr.scene_id == sid]
        sc_tracks.sort(key=lambda tr: (tr.t0_dms, tr.t1_dms, tr.target_id, tr.chan, tr.op))
        sc_trans = [tx for tx in prog.transitions if tx.from_scene == sid]
        sc_trans.sort(key=lambda tx: (tx.t0_dms, tx.t1_dms))

        # Interleave tracks and transitions chronologically
        merged: List[Tuple[int, int, str]] = []
        for tr in sc_tracks:
            merged.append((tr.t0_dms, 0, format_tp_track(tr, include_sidecar=include_sidecars)))
        for tx in sc_trans:
            kw = " ".join(f"{k}={_fmt_num(v)}" for k, v in tx.props.items())
            tx_core = f">#{tx.from_scene}->#{tx.to_scene} {tx.kind} {tx.t0_expr}..{tx.t1_expr}" + (f" {kw}" if kw else "")
            if include_sidecars and tx.sidecar and tx.sidecar.format_compact():
                tx_core = f"{tx_core} ;{tx.sidecar.format_compact()}"
            merged.append((tx.t0_dms, 1, tx_core))
        merged.sort(key=lambda item: (item[0], item[1]))
        for _, _, text_line in merged:
            lines.append(text_line)

        for wit in prog.witnesses:
            if wit.scene_id == sid:
                lines.append(f"?{wit.t_expr} {' '.join(wit.predicates)}")

    return "\n".join(lines) + "\n"


def _format_tp_entity(ent: TPEntity) -> str:
    parts = [f"#{ent.id}", ent.kind]
    if "pos" in ent.props:
        parts.append(_fmt_num(ent.props["pos"]))
    if "txt" in ent.props:
        txt_esc = str(ent.props["txt"]).replace('"', '\\"')
        parts.append(f'"{txt_esc}"')
    if ent.parent:
        parts.append(f"^#{ent.parent}")
    if ent.pin:
        parts.append(f"&{ent.pin}")
    rev_map = {v: k for k, v in TP_ENTITY_PROP_MAP.items()}
    for k, v in ent.props.items():
        if k in ("pos", "txt", "parent", "pin"):
            continue
        short_k = rev_map.get(k, k)
        if short_k == "par" and isinstance(v, float) and v <= 1.0:
            parts.append(f"par={int(round(v * 1000))}")
        elif short_k == "fix" and isinstance(v, bool):
            parts.append(f"fix={1 if v else 0}")
        elif isinstance(v, str) and (v == "" or any(c.isspace() for c in v) or ";" in v):
            esc = v.replace('"', '\\"')
            parts.append(f'{short_k}="{esc}"')
        else:
            parts.append(f"{short_k}={_fmt_num(v)}")
    return " ".join(parts)


def _extract_track_patch_key(core_line: str) -> Optional[str]:
    """Extract canonical address key `#e.p:op@t0` from a KINE-TP track line."""
    toks = _tokenize_line(core_line)
    if len(toks) < 3 or not toks[0].startswith(">") or toks[0].startswith(">#"):
        return None
    span = toks[0][1:]
    ent_chan = toks[1]
    op = toks[2]
    if not ent_chan.startswith("#") or "." not in ent_chan:
        return None
    if span.startswith("[") and span.endswith("]"):
        anchor = "[" + span[1:-1].strip().split()[0] + "]"
    elif ".." in span:
        anchor = span.split("..", 1)[0]
    else:
        return None
    op_norm = "~" if op.startswith("~") else op
    return f"{ent_chan}:{op_norm}@{anchor}"


def apply_tp_surgical_patch(base_source: str, patch_source: str) -> Tuple[str, Dict[str, Any]]:
    """Apply content-addressed KINE-TP `!patch` / `!del` delta using `#e.p:op@t0` keys.

    Sidecars (`;...`) are stripped before verifying `base_sha`, guaranteeing zero false hash mismatches.
    """
    base_sha = canonical_sha256(base_source)
    lines = base_source.splitlines()
    deleted = 0
    replaced = 0
    inserted = 0

    for raw in patch_source.splitlines():
        s = raw.strip()
        if not s or s.startswith(";") or s.startswith("//"):
            continue
        core, _ = _split_core_and_sidecar(s)
        toks = _tokenize_line(core)
        if not toks:
            continue
        if toks[0] == "!patch":
            for t in toks[1:]:
                if t.startswith("base_sha="):
                    req = t.split("=", 1)[1].strip('"')
                    if req and req != base_sha:
                        raise KineTPSyntaxError(
                            f"Patch base_sha mismatch: expected '{req}', actual canonical '{base_sha}'"
                        )
            continue
        if toks[0] == "!del":
            if len(toks) < 2:
                raise KineTPSyntaxError("!del requires canonical key (#e.p:op@t0, #id, @cue, or ~alias)")
            key = toks[1]
            new_lines: List[str] = []
            for ln in lines:
                c_ln, _ = _split_core_and_sidecar(ln.strip())
                t_key = _extract_track_patch_key(c_ln)
                if t_key == key or (":" not in key and t_key and t_key.replace(":=", "@").startswith(key)):
                    deleted += 1
                    continue
                c_toks = _tokenize_line(c_ln) if c_ln else []
                if c_toks and c_toks[0] == key:
                    deleted += 1
                    continue
                new_lines.append(ln)
            lines = new_lines
            continue

        # Replacement or insertion by canonical key
        norm_core = normalize_canonical_line(core)
        new_key = _extract_track_patch_key(norm_core)
        matched_idx = -1
        for i, ln in enumerate(lines):
            c_ln, _ = _split_core_and_sidecar(ln.strip())
            if new_key and _extract_track_patch_key(c_ln) == new_key:
                matched_idx = i
                break
            if not new_key and c_ln:
                c_toks = _tokenize_line(c_ln)
                if c_toks and c_toks[0] == toks[0] and toks[0][0] in ("#", "@", "~"):
                    matched_idx = i
                    break
        if matched_idx >= 0:
            lines[matched_idx] = norm_core
            replaced += 1
        else:
            lines.append(norm_core)
            inserted += 1

    patched = "\n".join(lines) + "\n"
    return patched, {
        "base_sha": base_sha,
        "new_sha": canonical_sha256(patched),
        "replaced": replaced,
        "inserted": inserted,
        "deleted": deleted,
    }
