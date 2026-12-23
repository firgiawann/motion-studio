"""Scene-Anchored Position-Independent L3 Closed-GOP CAS, TransitionSpan Isolation,
v4 Audio DSP Master Chain, MDCT Audio Seam Bridging, Alpha-Channel Video Export,
& Contact Sheet Generator.

Implements KINE-SSA v4 I/O invariants:
- `TransitionSpan` Closed-GOP Isolation: partitions the timeline into clean `scene`
  segments and isolated `transition_span` segments whenever a `TransitionDecl`
  (`trans.whip`, `trans.dissolve`, etc.) spans across a scene boundary `[t_start, t_end]`.
- Independent Segment Content Hashing (BLAKE3 if installed, else SHA-256): each segment's
  hash depends ONLY on the scenes and transitions touching that segment, so editing Scene 1
  only invalidates Scene 1 + Transition(1->2) without touching Scene 2 or Scene 3.
- Surgical Patch Re-Export: untouched segments hit L3 CAS (0 ms raster/encode) and stitch via
  `ffmpeg -f concat -c copy` in sub-second time.
- v4 Audio Master DSP Chain (`AudioMixConfig`, `process_audio_master_chain`): WSOLA elastic
  time-stretch, ZDF-SVF EQ, and zero-latency lookahead sidechain ducking.
- 2-Frame MDCT Overlap-Add Audio Seam Bridge (`mdct_seam_bridge`) across every Closed-GOP
  segment boundary for click-free audio stitching.
- Alpha-Channel Transparent Video Export: ProRes 4444 (`yuva444p10le`, `.mov`) and VP9
  (`yuva420p`, `.webm`) alongside default H.264 (`yuv420p`, `.mp4`).
- 360p/480p Sparse Keyframe Probes & Contact Sheet generation for ultra-fast visual QA.
"""

from __future__ import annotations

import hashlib
import json
import multiprocessing
import os
import subprocess
import tempfile
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

import numpy as np
from PIL import Image, ImageDraw

from .audio import (
    SAMPLE_RATE,
    AudioFeatureTrack,
    WordCue,
    analyze_audio_48k,
    apply_sidechain_ducking,
    compute_viseme_tracks,
    generate_synthetic_beat_wav,
    load_wav_48k,
    mdct_seam_bridge,
    write_wav_48k,
    wsola_time_stretch,
    zdf_svf_filter,
)
from .color import linear_to_srgb, parse_color
from .dag import CompiledGraph
from .dsl import (
    KineProgram,
    KineSyntaxError,
    SceneDecl,
    TransitionDecl,
    _parse_kwargs,
    _tokenize_line,
    parse_kine,
)
from .rasterizer import render_frame_linear, render_frame_rgb8

try:
    import blake3 as _blake3  # type: ignore[import-not-found]
except ImportError:
    _blake3 = None


_EPS = 1e-6


def _content_digest(payload: Dict[str, Any], hex_len: int = 32) -> str:
    """Compute a deterministic BLAKE3 (preferred) or SHA-256 content hash."""
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    if _blake3 is not None:
        return _blake3.blake3(raw).hexdigest()[:hex_len]
    return hashlib.sha256(raw).hexdigest()[:hex_len]


# ---------------------------------------------------------------------------
# v4 Audio Master DSP Chain & MDCT Segment Seam Bridging
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AudioMixConfig:
    """Configuration for the v4 master audio DSP chain (WSOLA + ZDF-SVF EQ + Sidechain Ducking)."""

    eq_cutoff_hz: Optional[float] = None
    eq_q: float = 0.707
    eq_mode: str = "lowpass"
    eq_gain_db: float = 0.0
    duck_threshold_db: float = -24.0
    duck_ratio: float = 4.0
    duck_attack_ms: float = 5.0
    duck_release_ms: float = 150.0
    duck_lookahead_ms: float = 10.0
    stretch_ratio: float = 1.0
    sr: int = SAMPLE_RATE


def process_audio_master_chain(
    bgm_pcm: np.ndarray,
    vo_pcm: Optional[np.ndarray] = None,
    eq_cutoff_hz: Optional[float] = None,
    eq_q: float = 0.707,
    eq_mode: str = "lowpass",
    duck_threshold_db: float = -24.0,
    duck_ratio: float = 4.0,
    stretch_ratio: float = 1.0,
    sr: int = SAMPLE_RATE,
    config: Optional[AudioMixConfig] = None,
) -> np.ndarray:
    """Run the v4 master audio DSP chain: WSOLA stretch -> ZDF-SVF EQ -> Lookahead Sidechain Ducking.

    Parameters
    ----------
    bgm_pcm:
        Background music PCM buffer (1D mono `(N,)` or 2D planar `(C, N)` float32).
    vo_pcm:
        Optional voiceover PCM buffer used as the sidechain ducking key and mixed into the master.
    eq_cutoff_hz:
        Optional cutoff frequency (Hz) for `zdf_svf_filter`. Skipped when `None`.
    eq_q:
        Filter resonance Q for `zdf_svf_filter` (default 0.707 Butterworth).
    eq_mode:
        Filter mode: `'lowpass'`, `'highpass'`, `'bandpass'`, or `'peaking'`.
    duck_threshold_db:
        Sidechain threshold in dBFS (default -24.0 dB).
    duck_ratio:
        Sidechain compression ratio (default 4.0).
    stretch_ratio:
        WSOLA time-stretch factor (`> 1.0` slower/longer, `< 1.0` faster/shorter).
        Applied when `abs(stretch_ratio - 1.0) > 1e-3`.
    sr:
        Audio sample rate in Hz (default 48000).
    config:
        Optional `AudioMixConfig` overriding individual DSP keyword parameters.
    """
    if config is not None:
        eq_cutoff_hz = config.eq_cutoff_hz
        eq_q = config.eq_q
        eq_mode = config.eq_mode
        eq_gain_db = config.eq_gain_db
        duck_threshold_db = config.duck_threshold_db
        duck_ratio = config.duck_ratio
        duck_attack_ms = config.duck_attack_ms
        duck_release_ms = config.duck_release_ms
        duck_lookahead_ms = config.duck_lookahead_ms
        stretch_ratio = config.stretch_ratio
        sr = config.sr
    else:
        eq_gain_db = 0.0
        duck_attack_ms = 5.0
        duck_release_ms = 150.0
        duck_lookahead_ms = 10.0

    bgm = np.asarray(bgm_pcm, dtype=np.float32)
    if bgm.size == 0:
        if vo_pcm is not None:
            return np.asarray(vo_pcm, dtype=np.float32).copy()
        return bgm.copy()

    # 1. Optional WSOLA elastic time-stretch
    if abs(float(stretch_ratio) - 1.0) > 1e-3:
        bgm = wsola_time_stretch(bgm, stretch_factor=float(stretch_ratio), sr=int(sr))

    # 2. Optional ZDF-SVF EQ
    if eq_cutoff_hz is not None:
        bgm = zdf_svf_filter(
            bgm,
            mode=str(eq_mode),
            cutoff_hz=eq_cutoff_hz,
            q=float(eq_q),
            gain_db=float(eq_gain_db),
            sr=int(sr),
        )

    # 3. Optional lookahead sidechain ducking & clean non-clipping mix with VO
    if vo_pcm is not None:
        vo = np.asarray(vo_pcm, dtype=np.float32)
        if vo.size > 0:
            # Align channel dimensionality between bgm and vo
            if bgm.ndim == 1 and vo.ndim == 2:
                vo = np.mean(vo, axis=0).astype(np.float32)
            elif bgm.ndim == 2 and vo.ndim == 1:
                vo = np.broadcast_to(vo[np.newaxis, :], (bgm.shape[0], vo.shape[0])).copy()

            out_len = max(bgm.shape[-1], vo.shape[-1])
            if bgm.ndim == 1:
                bgm_pad = np.zeros(out_len, dtype=np.float32)
                bgm_pad[: bgm.shape[0]] = bgm
                vo_pad = np.zeros(out_len, dtype=np.float32)
                vo_pad[: vo.shape[0]] = vo
            else:
                bgm_pad = np.zeros((bgm.shape[0], out_len), dtype=np.float32)
                bgm_pad[:, : bgm.shape[1]] = bgm
                vo_pad = np.zeros((bgm.shape[0], out_len), dtype=np.float32)
                vo_pad[:, : vo.shape[1]] = vo

            ducked_bgm = apply_sidechain_ducking(
                bgm_pad,
                vo_pad,
                sr=int(sr),
                threshold_db=float(duck_threshold_db),
                ratio=float(duck_ratio),
                attack_ms=float(duck_attack_ms),
                release_ms=float(duck_release_ms),
                lookahead_ms=float(duck_lookahead_ms),
            )
            mixed = ducked_bgm.astype(np.float64) + vo_pad.astype(np.float64)
            peak = float(np.max(np.abs(mixed)))
            if peak > 0.98:
                mixed = mixed * (0.98 / peak)
            return np.clip(mixed, -0.99, 0.99).astype(np.float32)

    peak = float(np.max(np.abs(bgm)))
    if peak > 0.98:
        bgm = (bgm.astype(np.float64) * (0.98 / peak)).astype(np.float32)
    return np.clip(bgm, -0.99, 0.99).astype(np.float32)


def _bridge_audio_across_segments(
    audio_pcm: np.ndarray,
    segments: Sequence["SegmentPlan"],
    fps: int,
    sr: int = SAMPLE_RATE,
    frame_size: int = 2048,
) -> Tuple[np.ndarray, int]:
    """Split/align `audio_pcm` along Closed-GOP segment boundaries and bridge every seam via MDCT.

    Uses a symmetric `frame_size // 4` halo on each side of every internal boundary so
    `mdct_seam_bridge` (which overlaps `frame_size // 2` samples) preserves exact timeline
    sample alignment with zero clicks or discontinuities.
    """
    pcm = np.asarray(audio_pcm, dtype=np.float32)
    if pcm.size == 0 or len(segments) <= 1:
        return pcm, 0

    n_samples = pcm.shape[-1]
    # Compute exact sample boundaries aligned to segment integer frame edges
    boundaries: List[int] = []
    for idx, seg in enumerate(segments):
        f_start, f_end = _segment_frame_range(seg.t_start, seg.t_end, fps)
        if idx == 0:
            boundaries.append(max(0, min(n_samples, int(round((f_start / float(fps)) * sr)))))
        boundaries.append(max(0, min(n_samples, int(round((f_end / float(fps)) * sr)))))

    # Keep strictly increasing valid segment spans within [0, n_samples]
    spans: List[Tuple[int, int]] = []
    for a, b in zip(boundaries[:-1], boundaries[1:]):
        if b > a:
            spans.append((a, b))

    if len(spans) <= 1:
        return pcm, 0

    # Choose largest valid MDCT frame_size (multiple of 4, >= 8) fitting the shortest span
    min_span = min(b - a for a, b in spans)
    eff_frame_size = min(int(frame_size), (min_span // 2) * 2)
    eff_frame_size = (eff_frame_size // 4) * 4
    if eff_frame_size < 8:
        return pcm, 0
    half_ov = eff_frame_size // 4

    # Slice segment chunks with symmetric boundary halos so MDCT overlap-add preserves length
    chunks: List[np.ndarray] = []
    n_spans = len(spans)
    for i, (a, b) in enumerate(spans):
        lo = a if i == 0 else max(0, a - half_ov)
        hi = b if i == n_spans - 1 else min(n_samples, b + half_ov)
        if pcm.ndim == 1:
            chunks.append(pcm[lo:hi])
        else:
            chunks.append(pcm[:, lo:hi])

    bridged = chunks[0]
    bridge_count = 0
    for nxt in chunks[1:]:
        bridged = mdct_seam_bridge(bridged, nxt, frame_size=eff_frame_size)
        bridge_count += 1

    # Preserve any trailing audio beyond the final segment boundary (if audio_pcm > video duration)
    last_end = spans[-1][1]
    if last_end < n_samples:
        tail = pcm[last_end:] if pcm.ndim == 1 else pcm[:, last_end:]
        bridged = np.concatenate((bridged, tail), axis=-1).astype(np.float32)

    return bridged, bridge_count


def _parse_synthetic_bpm(src_spec: str, default_bpm: float = 120.0) -> float:
    """Parse BPM from a synthetic audio URI like 'synthetic:120bpm', 'synthetic:128', or 'synthetic:demo'."""
    suffix = src_spec.split(":", 1)[1].strip() if ":" in src_spec else ""
    if suffix.lower().endswith("bpm"):
        suffix = suffix[:-3].strip()
    if not suffix:
        return float(default_bpm)
    try:
        val = float(suffix)
        return val if val > 0.0 else float(default_bpm)
    except ValueError:
        return float(default_bpm)


def _normalize_beat_grid_for_cues(beats: Sequence[float]) -> List[float]:
    """Align DP-detected beat grid to 0-indexed `@bgm.beat[N]` cues.

    STFT spectral flux starts at frame 1, which can omit a beat impulse located
    at exact `t=0.0s`. When the first detected beat lands one beat period after
    `t=0.0s`, prepend `0.0` so `@bgm.beat[0]` is the downbeat and `@bgm.beat[1]`
    is the first beat period (~0.5s at 120 BPM).
    """
    out = [float(b) for b in beats]
    if len(out) >= 2:
        diffs = [b - a for a, b in zip(out, out[1:]) if b > a]
        if diffs:
            period = float(np.median(diffs))
            if out[0] > 0.25 * period and abs(out[0] - period) <= 0.25 * period:
                out = [0.0] + out
    return out


def _load_word_cues(words_spec: Any, base_dir: Optional[Path] = None) -> List[WordCue]:
    """Parse a `words` property (JSON file path or list of word dicts/WordCues) into `List[WordCue]`."""
    raw_items: Any
    if isinstance(words_spec, (str, Path)):
        wp = Path(words_spec)
        if not wp.is_absolute() and base_dir is not None:
            wp = (base_dir / wp).resolve()
        data = json.loads(wp.read_text(encoding="utf-8"))
        if isinstance(data, dict) and "words" in data:
            raw_items = data["words"]
        else:
            raw_items = data
    elif isinstance(words_spec, list):
        raw_items = words_spec
    else:
        return []

    cues: List[WordCue] = []
    if not isinstance(raw_items, list):
        return cues
    for item in raw_items:
        if isinstance(item, WordCue):
            cues.append(item)
        elif isinstance(item, dict) and "word" in item and "start" in item and "end" in item:
            phonemes_raw = item.get("phonemes")
            phonemes = tuple(str(p) for p in phonemes_raw) if phonemes_raw is not None else None
            theta_raw = item.get("theta")
            cues.append(
                WordCue(
                    word=str(item["word"]),
                    start=float(item["start"]),
                    end=float(item["end"]),
                    phonemes=phonemes,
                    alpha=float(item.get("alpha", 1.0)),
                    theta=float(theta_raw) if theta_raw is not None else None,
                )
            )
    return cues


def build_audio_from_program(
    prog: KineProgram,
    base_dir: Optional[Path] = None,
) -> Tuple[Optional[np.ndarray], Optional[AudioFeatureTrack], Dict[str, List[float]], Dict[str, List[WordCue]]]:
    """Build mastered 48kHz audio PCM, feature track, beat grids, and word cues from declarative `audio.src` / `audio.bus` entities.

    Returns `(audio_pcm, audio_track, beat_tracks, word_tracks)`. Returns `(None, None, {}, {})`
    when `prog` declares no `audio.src` entities.
    """
    src_entities = [ent for ent in prog.entities.values() if ent.kind == "audio.src"]
    bus_entities = [ent for ent in prog.entities.values() if ent.kind == "audio.bus"]

    if not src_entities:
        return (None, None, {}, {})

    src_pcms: Dict[str, np.ndarray] = {}
    src_tracks: Dict[str, AudioFeatureTrack] = {}
    beat_tracks: Dict[str, List[float]] = {}
    word_tracks: Dict[str, List[WordCue]] = {}

    for ent in src_entities:
        eid = ent.id
        src_val = ent.props.get("src")
        if not src_val:
            raise ValueError(f"audio.src entity '#{eid}' requires a 'src' property")
        src_str = str(src_val).strip()

        if src_str.lower().startswith("synthetic:"):
            default_bpm = float(ent.props.get("bpm", 120.0))
            bpm = _parse_synthetic_bpm(src_str, default_bpm=default_bpm)
            dur = max(0.1, float(ent.props.get("dur", prog.duration)))
            with tempfile.TemporaryDirectory(prefix="kine_synth_") as tmpd:
                wav_tmp = Path(tmpd) / f"{eid}.wav"
                pcm = generate_synthetic_beat_wav(wav_tmp, duration_sec=dur, bpm=bpm, sr=SAMPLE_RATE)
        else:
            wav_path = Path(src_str)
            if not wav_path.is_absolute() and base_dir is not None:
                wav_path = (base_dir / wav_path).resolve()
            pcm = load_wav_48k(wav_path)

        pcm = np.asarray(pcm, dtype=np.float32)
        track = analyze_audio_48k(pcm)
        src_pcms[eid] = pcm
        src_tracks[eid] = track
        beat_tracks[eid] = _normalize_beat_grid_for_cues(track.beats)

        if "words" in ent.props and ent.props["words"] is not None:
            word_tracks[eid] = _load_word_cues(ent.props["words"], base_dir=base_dir)

    src_ids = list(src_pcms.keys())
    if bus_entities:
        bus = bus_entities[0]
        bp = bus.props
        bgm_ref = str(bp["bgm"]).lstrip("#") if "bgm" in bp and bp["bgm"] is not None else None
        vo_ref = str(bp["vo"]).lstrip("#") if "vo" in bp and bp["vo"] is not None else None

        if bgm_ref and bgm_ref in src_pcms:
            bgm_id = bgm_ref
        elif "bgm" in src_pcms:
            bgm_id = "bgm"
        else:
            bgm_id = next((sid for sid in src_ids if sid != vo_ref), src_ids[0])

        if vo_ref and vo_ref in src_pcms and vo_ref != bgm_id:
            vo_id: Optional[str] = vo_ref
        elif "vo" in src_pcms and "vo" != bgm_id:
            vo_id = "vo"
        else:
            vo_id = None

        eq_cutoff_raw = bp.get("eq_cutoff_hz", bp.get("eq_cutoff", None))
        eq_cutoff_hz = float(eq_cutoff_raw) if eq_cutoff_raw is not None else None
        stretch_ratio = float(bp.get("stretch_ratio", 1.0))

        mix_cfg = AudioMixConfig(
            eq_cutoff_hz=eq_cutoff_hz,
            eq_q=float(bp.get("eq_q", 0.707)),
            eq_mode=str(bp.get("eq_mode", "lowpass")),
            eq_gain_db=float(bp.get("eq_gain_db", 0.0)),
            duck_threshold_db=float(bp.get("duck_threshold_db", -24.0)),
            duck_ratio=float(bp.get("duck_ratio", 4.0)),
            duck_attack_ms=float(bp.get("duck_attack_ms", 5.0)),
            duck_release_ms=float(bp.get("duck_release_ms", 150.0)),
            duck_lookahead_ms=float(bp.get("duck_lookahead_ms", 10.0)),
            stretch_ratio=stretch_ratio,
            sr=SAMPLE_RATE,
        )
        audio_pcm = process_audio_master_chain(
            src_pcms[bgm_id],
            vo_pcm=src_pcms[vo_id] if vo_id is not None else None,
            config=mix_cfg,
        )

        used_ids = {bgm_id}
        if vo_id is not None:
            used_ids.add(vo_id)
        for extra_id in src_ids:
            if extra_id in used_ids:
                continue
            extra = src_pcms[extra_id]
            out_len = max(len(audio_pcm), len(extra))
            buf = np.zeros(out_len, dtype=np.float64)
            buf[: len(audio_pcm)] += audio_pcm.astype(np.float64)
            buf[: len(extra)] += extra.astype(np.float64)
            peak = float(np.max(np.abs(buf)))
            if peak > 0.98:
                buf = buf * (0.98 / peak)
            audio_pcm = np.clip(buf, -0.99, 0.99).astype(np.float32)

        if abs(stretch_ratio - 1.0) > 1e-3:
            audio_track = analyze_audio_48k(audio_pcm)
            beat_tracks[bgm_id] = _normalize_beat_grid_for_cues(audio_track.beats)
        else:
            audio_track = src_tracks[bgm_id]
    elif len(src_ids) > 1:
        bgm_id = "bgm" if "bgm" in src_pcms else src_ids[0]
        vo_id = "vo" if ("vo" in src_pcms and "vo" != bgm_id) else next(sid for sid in src_ids if sid != bgm_id)
        audio_pcm = process_audio_master_chain(src_pcms[bgm_id], vo_pcm=src_pcms[vo_id])
        for extra_id in src_ids:
            if extra_id in (bgm_id, vo_id):
                continue
            extra = src_pcms[extra_id]
            out_len = max(len(audio_pcm), len(extra))
            buf = np.zeros(out_len, dtype=np.float64)
            buf[: len(audio_pcm)] += audio_pcm.astype(np.float64)
            buf[: len(extra)] += extra.astype(np.float64)
            peak = float(np.max(np.abs(buf)))
            if peak > 0.98:
                buf = buf * (0.98 / peak)
            audio_pcm = np.clip(buf, -0.99, 0.99).astype(np.float32)
        audio_track = src_tracks[bgm_id]
    else:
        only_id = src_ids[0]
        audio_pcm = src_pcms[only_id]
        audio_track = src_tracks[only_id]

    return (audio_pcm, audio_track, beat_tracks, word_tracks)


def _extract_pass1_audio_skeleton(source_text: str, base_dir: Optional[Path] = None) -> Tuple[str, bool]:
    """Extract `!canvas`, `!scene` (timing-safe), and `audio.src`/`audio.bus` lines for two-pass parsing."""
    expanded_lines: List[str] = []
    for idx, raw_line in enumerate(source_text.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith(";") or stripped.startswith("//"):
            continue
        if stripped.startswith("!include "):
            toks = _tokenize_line(stripped)
            kw = _parse_kwargs(toks[1:])
            src_rel = kw.get("src")
            if not src_rel or base_dir is None:
                raise KineSyntaxError(f"Line {idx}: !include requires src=... and a valid base_dir")
            resolved = (base_dir / str(src_rel)).resolve()
            root = base_dir.resolve()
            if root not in resolved.parents and resolved != root:
                raise KineSyntaxError(f"Line {idx}: Security violation — !include escapes project_root: {src_rel}")
            if not resolved.exists():
                raise KineSyntaxError(f"Line {idx}: Included shard not found: {src_rel}")
            expanded_lines.extend(resolved.read_text(encoding="utf-8").splitlines())
        else:
            expanded_lines.append(raw_line)

    pass1_lines: List[str] = []
    has_audio_src = False
    for raw_line in expanded_lines:
        stripped = raw_line.strip()
        if not stripped or stripped.startswith(";") or stripped.startswith("//"):
            continue
        toks = _tokenize_line(stripped)
        if not toks:
            continue
        head = toks[0]
        if head.lower() == "!canvas":
            pass1_lines.append(stripped)
        elif head.lower() == "!scene":
            # Drop cue-dependent `at=@...` on pass 1 so unresolved beat/word cues never block audio loading
            safe_toks = [
                t for t in toks
                if not (t.startswith("at=") and "@" in t)
            ]
            pass1_lines.append(" ".join(safe_toks))
        elif head.startswith("#") and len(toks) >= 2 and toks[1] in ("audio.src", "audio.bus"):
            if toks[1] == "audio.src":
                has_audio_src = True
            pass1_lines.append(stripped)

    return ("\n".join(pass1_lines), has_audio_src)


def parse_kine_with_audio(
    source_text: str,
    base_dir: Optional[Path] = None,
) -> Tuple[KineProgram, Optional[np.ndarray], Optional[AudioFeatureTrack]]:
    """Two-pass KINE-SSA parser that resolves declarative `audio.src`/`audio.bus` and binds `@bgm.beat[N]` / `@vo.word(...)` cues."""
    pass1_src, has_audio_src = _extract_pass1_audio_skeleton(source_text, base_dir=base_dir)
    if not has_audio_src:
        prog = parse_kine(source_text, base_dir=base_dir)
        return (prog, None, None)

    pass1_prog = parse_kine(pass1_src, base_dir=base_dir)
    audio_pcm, audio_track, beat_tracks, word_cues_map = build_audio_from_program(pass1_prog, base_dir=base_dir)

    dsl_word_tracks: Dict[str, Dict[str, Tuple[float, float]]] = {}
    for eid, cues in word_cues_map.items():
        wmap: Dict[str, Tuple[float, float]] = {}
        for cue in cues:
            key = cue.word.lower()
            if key not in wmap:
                wmap[key] = (float(cue.start), float(cue.end))
        dsl_word_tracks[eid] = wmap

    prog = parse_kine(
        source_text,
        base_dir=base_dir,
        beat_tracks=beat_tracks or None,
        word_tracks=dsl_word_tracks or None,
    )
    return (prog, audio_pcm, audio_track)


# ---------------------------------------------------------------------------
# Segment Planning & Position-Independent L3 Closed-GOP CAS
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SegmentPlan:
    """An isolated Closed-GOP timeline segment (either a clean scene or a transition span)."""

    kind: str  # "scene" or "transition_span"
    segment_id: str
    t_start: float
    t_end: float
    scene_ids: Tuple[str, ...]
    transition_indices: Tuple[int, ...] = ()
    content_hash: str = ""

    @property
    def duration(self) -> float:
        return max(0.0, self.t_end - self.t_start)


def _compute_scene_schedule(prog: KineProgram) -> List[Tuple[str, float, float]]:
    """Compute canonical (scene_id, start_time, end_time) schedule from a KineProgram."""
    schedule: List[Tuple[str, float, float]] = []
    cursor = 0.0
    for idx, sid in enumerate(prog.scene_order):
        sc: SceneDecl = prog.scenes[sid]
        start_t = sc.start_time if (sc.start_time > 0.0 or idx == 0) else cursor
        dur = sc.duration if sc.duration > 0.0 else prog.duration
        schedule.append((sid, round(start_t, 6), round(start_t + dur, 6)))
        cursor = start_t + dur
    return schedule


def _scene_starts_map(prog: KineProgram, schedule: Sequence[Tuple[str, float, float]]) -> Dict[str, float]:
    return {sid: s0 for sid, s0, _ in schedule}


def scene_content_hash(
    prog: Union[KineProgram, CompiledGraph],
    scene_id: str,
    data_tables: Optional[Dict[str, Any]] = None,
) -> str:
    """Compute a position-independent BLAKE3/SHA-256 content hash for a single scene.

    Depends ONLY on canvas spec, scene duration, entities in `scene_id`, tracks in `scene_id`
    (with scene-local timestamps and resolved curve specs), and data tables referenced by `scene_id`.
    """
    if isinstance(prog, CompiledGraph):
        if data_tables is None:
            data_tables = prog.data_tables
        schedule = prog.schedule
        program = prog.program
    else:
        program = prog
        schedule = _compute_scene_schedule(program)

    starts = _scene_starts_map(program, schedule)
    start_t = starts.get(scene_id, 0.0)
    sc = program.scenes.get(scene_id)
    dur = sc.duration if (sc is not None and sc.duration > 0.0) else program.duration

    eids = [eid for eid, e in program.entities.items() if e.scene_id == scene_id]
    t_idxs = [i for i, tr in enumerate(program.tracks) if tr.scene_id == scene_id]

    referenced_tables: Dict[str, str] = {}
    if data_tables:
        for eid in eids:
            if eid in data_tables and hasattr(data_tables[eid], "table_hash"):
                referenced_tables[eid] = str(data_tables[eid].table_hash)
            data_ref = str(program.entities[eid].props.get("data", "")).lstrip("#")
            if data_ref and data_ref in data_tables and hasattr(data_tables[data_ref], "table_hash"):
                referenced_tables[data_ref] = str(data_tables[data_ref].table_hash)

    tracks_payload = []
    for i in t_idxs:
        tr = program.tracks[i]
        cspec = program.curves.get(tr.curve_name)
        curve_repr = (cspec.kind, cspec.params) if cspec is not None else (tr.curve_name, ())
        tracks_payload.append(
            (
                tr.target_id,
                tr.prop,
                round(tr.t0 - start_t, 6),
                round(tr.t1 - start_t, 6),
                tr.v_from,
                tr.v_to,
                tr.curve_name,
                curve_repr,
                tr.is_additive,
                tr.props,
            )
        )

    payload = {
        "schema": "kine-scene-v4",
        "canvas": (program.width, program.height, program.fps, program.bg_color),
        "scene_id": scene_id,
        "dur": round(dur, 6),
        "entities": [(eid, program.entities[eid].kind, program.entities[eid].props) for eid in eids],
        "tracks": tracks_payload,
        "tables": referenced_tables,
    }
    return _content_digest(payload)


def segment_content_hash(
    prog: Union[KineProgram, CompiledGraph],
    segment: SegmentPlan,
    scale: float = 1.0,
    data_tables: Optional[Dict[str, Any]] = None,
) -> str:
    """Compute an independent BLAKE3/SHA-256 hash for a `SegmentPlan`.

    Depends ONLY on the scenes and transitions touching `segment`, using scene-local
    offsets so unrelated scenes or ripple shifts do not cause false cache invalidation.
    """
    if isinstance(prog, CompiledGraph):
        if data_tables is None:
            data_tables = prog.data_tables
        schedule = prog.schedule
        program = prog.program
    else:
        program = prog
        schedule = _compute_scene_schedule(program)

    starts = _scene_starts_map(program, schedule)
    scene_deps = []
    for sid in segment.scene_ids:
        s_start = starts.get(sid, 0.0)
        scene_deps.append(
            {
                "scene_id": sid,
                "scene_hash": scene_content_hash(program, sid, data_tables=data_tables),
                "local_start": round(segment.t_start - s_start, 6),
                "local_end": round(segment.t_end - s_start, 6),
            }
        )

    trans_deps = []
    for ti in segment.transition_indices:
        if 0 <= ti < len(program.transitions):
            tr: TransitionDecl = program.transitions[ti]
            trans_deps.append(
                {
                    "from_scene": tr.from_scene,
                    "to_scene": tr.to_scene,
                    "kind": tr.kind,
                    "rel_t0": round(tr.t0 - segment.t_start, 6),
                    "rel_t1": round(tr.t1 - segment.t_start, 6),
                    "props": tr.props,
                }
            )

    payload = {
        "schema": "kine-seg-v4",
        "kind": segment.kind,
        "dur": round(segment.t_end - segment.t_start, 6),
        "fps": program.fps,
        "scale": round(scale, 4),
        "scenes": scene_deps,
        "transitions": trans_deps,
    }
    return _content_digest(payload)


def plan_gop_segments(
    prog: Union[KineProgram, CompiledGraph],
    scale: float = 1.0,
) -> List[SegmentPlan]:
    """Partition the timeline into clean `scene` segments and isolated `transition_span` segments.

    Whenever a `TransitionDecl` (`trans.whip`, `trans.dissolve`, etc.) has positive duration
    `[t0, t1]` spanning a scene boundary (or active within the timeline), it is carved out
    into its own `transition_span` Closed-GOP segment. Untouched portions of each scene
    become clean `scene` segments whose `content_hash` depends ONLY on that single scene.
    """
    if isinstance(prog, CompiledGraph):
        data_tables = prog.data_tables
        schedule = list(prog.schedule)
        program = prog.program
    else:
        data_tables = None
        program = prog
        schedule = _compute_scene_schedule(program)

    if not schedule:
        return []

    tl_start = min(s0 for _, s0, _ in schedule)
    tl_end = max(s1 for _, _, s1 in schedule)

    # 1. Collect and clamp positive-duration transitions
    raw_spans: List[Tuple[float, float, List[str], List[int]]] = []
    for idx, tr in enumerate(program.transitions):
        t0 = max(tl_start, min(tl_end, float(tr.t0)))
        t1 = max(tl_start, min(tl_end, float(tr.t1)))
        if t1 - t0 <= _EPS:
            continue
        sids: List[str] = []
        for s in (tr.from_scene, tr.to_scene):
            if s and s not in sids:
                sids.append(s)
        raw_spans.append((round(t0, 6), round(t1, 6), sids, [idx]))

    raw_spans.sort(key=lambda item: (item[0], item[1]))

    # 2. Merge any overlapping transition spans deterministically
    merged_spans: List[Tuple[float, float, Tuple[str, ...], Tuple[int, ...]]] = []
    for t0, t1, sids, tidxs in raw_spans:
        if merged_spans and t0 < merged_spans[-1][1] - _EPS:
            prev_t0, prev_t1, prev_sids, prev_tidxs = merged_spans[-1]
            comb_sids = list(prev_sids)
            for s in sids:
                if s not in comb_sids:
                    comb_sids.append(s)
            comb_tidxs = tuple(sorted(set(prev_tidxs).union(tidxs)))
            merged_spans[-1] = (prev_t0, max(prev_t1, t1), tuple(comb_sids), comb_tidxs)
        else:
            merged_spans.append((t0, t1, tuple(sids), tuple(tidxs)))

    # 3. Subtract transition spans from each scene interval to produce clean scene segments
    unhashed: List[SegmentPlan] = []
    for sid, s0, s1 in schedule:
        pieces: List[Tuple[float, float]] = [(s0, s1)]
        for ta, tb, _, _ in merged_spans:
            next_pieces: List[Tuple[float, float]] = []
            for pa, pb in pieces:
                if tb <= pa + _EPS or ta >= pb - _EPS:
                    next_pieces.append((pa, pb))
                else:
                    if ta > pa + _EPS:
                        next_pieces.append((pa, ta))
                    if tb < pb - _EPS:
                        next_pieces.append((tb, pb))
            pieces = next_pieces

        for p_idx, (pa, pb) in enumerate(pieces):
            if pb - pa <= _EPS:
                continue
            seg_id = f"scene:{sid}" if len(pieces) == 1 else f"scene:{sid}#{p_idx}"
            unhashed.append(
                SegmentPlan(
                    kind="scene",
                    segment_id=seg_id,
                    t_start=round(pa, 6),
                    t_end=round(pb, 6),
                    scene_ids=(sid,),
                    transition_indices=(),
                )
            )

    # 4. Add transition_span segments
    for ta, tb, sids, tidxs in merged_spans:
        if len(sids) == 2:
            seg_id = f"transition:{sids[0]}->{sids[1]}"
        else:
            seg_id = f"transition:{'+'.join(sids)}"
        unhashed.append(
            SegmentPlan(
                kind="transition_span",
                segment_id=seg_id,
                t_start=round(ta, 6),
                t_end=round(tb, 6),
                scene_ids=sids,
                transition_indices=tidxs,
            )
        )

    # 5. Sort chronologically and attach independent content hashes
    unhashed.sort(key=lambda seg: (seg.t_start, seg.t_end, seg.segment_id))
    planned: List[SegmentPlan] = []
    for seg in unhashed:
        ch = segment_content_hash(prog, seg, scale=scale, data_tables=data_tables)
        planned.append(
            SegmentPlan(
                kind=seg.kind,
                segment_id=seg.segment_id,
                t_start=seg.t_start,
                t_end=seg.t_end,
                scene_ids=seg.scene_ids,
                transition_indices=seg.transition_indices,
                content_hash=ch,
            )
        )
    return planned


def _segment_frame_range(t_start: float, t_end: float, fps: int) -> Tuple[int, int]:
    """Map [t_start, t_end] to exact integer frame range [f_start, f_end) with zero boundary drift."""
    f_start = int(round(t_start * fps))
    f_end = int(round(t_end * fps))
    if f_end <= f_start:
        f_end = f_start + 1
    return (f_start, f_end)


# ---------------------------------------------------------------------------
# Alpha-Channel Frame Rendering & Codec Resolution
# ---------------------------------------------------------------------------


@lru_cache(maxsize=16)
def _ffmpeg_has_encoder(encoder_name: str) -> bool:
    """Check whether the local FFmpeg binary advertises `encoder_name`."""
    try:
        res = subprocess.run(
            ["ffmpeg", "-hide_banner", "-encoders"],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode != 0:
            return False
        for line in res.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[1] == encoder_name:
                return True
        return False
    except OSError:
        return False


def _render_frame_rgba8(
    graph: CompiledGraph,
    t: float,
    scale: float = 1.0,
    audio_track: Optional[AudioFeatureTrack] = None,
) -> np.ndarray:
    """Render global time `t` to straight sRGB RGBA8 (`uint8`, HxWx4) preserving alpha cleanly.

    Calls `render_frame_linear` (linear premultiplied RGBA32F), handles transparent canvas
    backgrounds cleanly (skipping opaque background alpha when `bg_color` has alpha < 1.0),
    unpremultiplies RGB safely, and converts linear RGB -> sRGB8 with exact alpha channel.
    """
    fb = render_frame_linear(graph, t, scale=scale, audio_track=audio_track)
    alpha_f = np.clip(fb[..., 3], 0.0, 1.0).astype(np.float32, copy=True)

    bg_lin = parse_color(graph.program.bg_color)
    if bg_lin[3] < 1.0 - 1e-4:
        bg_rgb = np.array(bg_lin[:3], dtype=np.float32)
        is_bg = np.all(np.abs(fb[..., :3] - bg_rgb) < 1e-5, axis=-1)
        alpha_f = np.where(is_bg, np.float32(bg_lin[3]), alpha_f)

    # Unpremultiply linear RGB -> straight linear RGB -> sRGB8
    safe_a = np.maximum(alpha_f[..., None], np.float32(1e-6))
    rgb_straight = np.where(alpha_f[..., None] > 1e-6, fb[..., :3] / safe_a, np.float32(0.0))
    rgb_straight = np.clip(rgb_straight, 0.0, 1.0)
    srgb8 = np.clip(np.rint(linear_to_srgb(rgb_straight) * 255.0), 0, 255).astype(np.uint8)
    a8 = np.clip(np.rint(alpha_f * 255.0), 0, 255).astype(np.uint8)

    out = np.empty((fb.shape[0], fb.shape[1], 4), dtype=np.uint8)
    out[..., :3] = srgb8
    out[..., 3] = a8
    return out


def _resolve_export_codec(
    out_path: Path,
    alpha: bool,
    codec: str,
) -> Tuple[bool, str, str, Path]:
    """Resolve `(use_alpha, resolved_codec, seg_ext, effective_out_path)` for `render_video_cas`."""
    suffix = out_path.suffix.lower()
    req = (codec or "auto").strip().lower()

    use_alpha = bool(
        alpha
        or (suffix == ".mov" and req == "prores")
        or (suffix == ".webm" and req == "vp9")
    )

    if not use_alpha:
        return (False, "h264", ".mp4", out_path)

    wants_vp9 = req == "vp9" or (req == "auto" and suffix == ".webm")
    if wants_vp9:
        if _ffmpeg_has_encoder("libvpx-vp9"):
            return (True, "vp9", ".webm", out_path)
        # Clean fallback to ProRes 4444 .mov if libvpx-vp9 is unavailable
        fallback_out = out_path.with_suffix(".mov") if suffix == ".webm" else out_path
        return (True, "prores", ".mov", fallback_out)

    # ProRes 4444 (.mov) default for alpha export
    return (True, "prores", ".mov", out_path)



# ---------------------------------------------------------------------------
# KINE v5.4: Fork-Safe Spawn Multi-Process GOP Frame Worker Pool
# ---------------------------------------------------------------------------
_GOP_WORKER_CTX: Dict[str, Any] = {}


def _init_gop_frame_worker(
    graph: CompiledGraph,
    eff_scale: float,
    w: int,
    h: int,
    fps: int,
    is_alpha_codec: bool,
    audio_track: Optional[AudioFeatureTrack],
    omp_threads: int,
) -> None:
    os.environ["OMP_NUM_THREADS"] = str(max(1, int(omp_threads)))
    _GOP_WORKER_CTX["graph"] = graph
    _GOP_WORKER_CTX["eff_scale"] = eff_scale
    _GOP_WORKER_CTX["w"] = w
    _GOP_WORKER_CTX["h"] = h
    _GOP_WORKER_CTX["fps"] = fps
    _GOP_WORKER_CTX["is_alpha_codec"] = is_alpha_codec
    _GOP_WORKER_CTX["audio_track"] = audio_track


def _render_gop_frame_chunk_worker(frame_indices: List[int]) -> bytes:
    graph = _GOP_WORKER_CTX["graph"]
    eff_scale = _GOP_WORKER_CTX["eff_scale"]
    w = _GOP_WORKER_CTX["w"]
    h = _GOP_WORKER_CTX["h"]
    fps = _GOP_WORKER_CTX["fps"]
    is_alpha_codec = _GOP_WORKER_CTX["is_alpha_codec"]
    audio_track = _GOP_WORKER_CTX["audio_track"]
    chunks: List[bytes] = []
    for f in frame_indices:
        t = f / float(fps)
        if is_alpha_codec:
            frame = _render_frame_rgba8(graph, t, scale=eff_scale, audio_track=audio_track)
            if frame.shape[1] != w or frame.shape[0] != h:
                frame = np.asarray(
                    Image.fromarray(frame, mode="RGBA").resize((w, h), Image.Resampling.BILINEAR),
                    dtype=np.uint8,
                )
        else:
            frame = render_frame_rgb8(graph, t, scale=eff_scale, audio_track=audio_track)
            if frame.shape[1] != w or frame.shape[0] != h:
                frame = np.asarray(
                    Image.fromarray(frame).resize((w, h), Image.Resampling.BILINEAR),
                    dtype=np.uint8,
                )
        chunks.append(frame.tobytes())
    return b"".join(chunks)


def _resolve_worker_count(workers: int, n_frames: int) -> int:
    if workers == 1 or n_frames < 8:
        return 1
    cpus = os.cpu_count() or 1
    if workers > 1:
        return min(int(workers), n_frames)
    # Auto-tune (workers == 0): enable multiprocessing when frame count justifies spawn cost
    if cpus >= 4 and n_frames >= 24:
        return min(4, max(2, cpus // 2), n_frames)
    if cpus >= 2 and n_frames >= 48:
        return 2
    return 1


def _encode_scene_gop_segment(
    graph: CompiledGraph,
    scene_id: str,
    s0: float,
    s1: float,
    out_seg: Path,
    scale: float = 1.0,
    audio_track: Optional[AudioFeatureTrack] = None,
    codec: str = "h264",
    workers: int = 0,
) -> int:
    """Render a single segment's frames directly into an in-process FFmpeg pipe (H.264, ProRes 4444, or VP9)."""
    fps = graph.canvas.fps
    w = max(16, int(round(graph.canvas.width * scale))) & ~1
    h = max(16, int(round(graph.canvas.height * scale))) & ~1
    eff_scale = w / float(graph.canvas.width)
    f_start, f_end = _segment_frame_range(s0, s1, fps)
    n_frames = f_end - f_start
    out_seg.parent.mkdir(parents=True, exist_ok=True)

    is_alpha_codec = codec in ("prores", "vp9")
    in_pix_fmt = "rgba" if is_alpha_codec else "rgb24"

    cmd = [
        "ffmpeg",
        "-y",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-vcodec",
        "rawvideo",
        "-pix_fmt",
        in_pix_fmt,
        "-s",
        f"{w}x{h}",
        "-r",
        str(fps),
        "-i",
        "-",
    ]

    if codec == "vp9":
        cmd.extend(
            [
                "-c:v",
                "libvpx-vp9",
                "-pix_fmt",
                "yuva420p",
                "-auto-alt-ref",
                "0",
                "-b:v",
                "0",
                "-crf",
                "24",
                "-deadline",
                "realtime",
                "-cpu-used",
                "8",
                str(out_seg),
            ]
        )
    elif codec == "prores":
        cmd.extend(
            [
                "-c:v",
                "prores_ks",
                "-profile:v",
                "4",
                "-pix_fmt",
                "yuva444p10le",
                str(out_seg),
            ]
        )
    else:
        cmd.extend(
            [
                "-c:v",
                "libx264",
                "-preset",
                "fast",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                "-g",
                str(fps),
                "-keyint_min",
                str(fps),
                "-sc_threshold",
                "0",
                "-flags",
                "+cgop",
                str(out_seg),
            ]
        )

    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        assert proc.stdin is not None
        assert proc.stderr is not None
        num_workers = _resolve_worker_count(workers, n_frames)
        try:
            used_mp = False
            if num_workers > 1:
                try:
                    cpus = os.cpu_count() or 2
                    omp_threads = max(1, cpus // num_workers)
                    chunk_sz = max(2, min(8, n_frames // (num_workers * 2)))
                    frame_chunks = [
                        list(range(i, min(f_end, i + chunk_sz)))
                        for i in range(f_start, f_end, chunk_sz)
                    ]
                    ctx = multiprocessing.get_context("spawn")
                    with ctx.Pool(
                        processes=num_workers,
                        initializer=_init_gop_frame_worker,
                        initargs=(graph, eff_scale, w, h, fps, is_alpha_codec, audio_track, omp_threads),
                    ) as pool:
                        for raw_bytes in pool.imap(_render_gop_frame_chunk_worker, frame_chunks):
                            proc.stdin.write(raw_bytes)
                    used_mp = True
                except Exception:
                    used_mp = False
            if not used_mp:
                for f in range(f_start, f_end):
                    t = f / float(fps)
                    if is_alpha_codec:
                        frame = _render_frame_rgba8(graph, t, scale=eff_scale, audio_track=audio_track)
                        if frame.shape[1] != w or frame.shape[0] != h:
                            frame = np.asarray(
                                Image.fromarray(frame, mode="RGBA").resize((w, h), Image.Resampling.BILINEAR),
                                dtype=np.uint8,
                            )
                    else:
                        frame = render_frame_rgb8(graph, t, scale=eff_scale, audio_track=audio_track)
                        if frame.shape[1] != w or frame.shape[0] != h:
                            frame = np.asarray(
                                Image.fromarray(frame).resize((w, h), Image.Resampling.BILINEAR),
                                dtype=np.uint8,
                            )
                    proc.stdin.write(frame.tobytes())
        finally:
            proc.stdin.close()
        stderr = proc.stderr.read().decode("utf-8", errors="replace")
        proc.stderr.close()
        ret = proc.wait()
    if ret != 0:
        raise RuntimeError(f"FFmpeg segment encode failed for '{scene_id}' ({ret}): {stderr}")
    return n_frames


def _encode_scene_gop_mp4(
    graph: CompiledGraph,
    scene_id: str,
    s0: float,
    s1: float,
    out_mp4: Path,
    scale: float = 1.0,
    audio_track: Optional[AudioFeatureTrack] = None,
) -> int:
    """Render a single segment/scene's frames directly into an in-process FFmpeg H.264 Closed-GOP pipe."""
    return _encode_scene_gop_segment(
        graph,
        scene_id,
        s0,
        s1,
        out_mp4,
        scale=scale,
        audio_track=audio_track,
        codec="h264",
    )


def render_video_cas(
    graph: CompiledGraph,
    out_mp4: Path,
    cache_dir: Optional[Path] = None,
    scale: float = 1.0,
    audio_pcm: Optional[np.ndarray] = None,
    audio_track: Optional[AudioFeatureTrack] = None,
    alpha: bool = False,
    codec: str = "auto",
    workers: int = 0,
) -> Dict[str, object]:
    """Render full video using SegmentPlan Closed-GOP L3 CAS + zero-copy FFmpeg concat.

    Supports:
    - Default H.264 `yuv420p` `.mp4` (`alpha=False`, `codec="auto"`).
    - Transparent Alpha Export (`alpha=True`, or `.mov` + `codec="prores"`, or `.webm` + `codec="vp9"`):
      * ProRes 4444 (`prores_ks`, `yuva444p10le`) for `.mov` / `codec="prores"`.
      * VP9 (`libvpx-vp9`, `yuva420p`, `-auto-alt-ref 0`) for `.webm` / `codec="vp9"` with
        automatic fallback to ProRes 4444 `.mov` if `libvpx-vp9` is unavailable.
    - Automatic 2-frame MDCT overlap-add audio seam bridging (`mdct_seam_bridge`) across
      multi-segment Closed-GOP boundaries whenever `audio_pcm` is provided.
    """
    t0 = time.perf_counter()
    out_path = Path(out_mp4)
    use_alpha, resolved_codec, seg_ext, out_path = _resolve_export_codec(out_path, alpha=alpha, codec=codec)

    if cache_dir is None:
        cache_dir = Path(tempfile.gettempdir()) / "kine_l3_cas"
    cache_dir.mkdir(parents=True, exist_ok=True)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    segments = plan_gop_segments(graph, scale=scale)
    segment_files: List[Path] = []
    segment_stats: List[Dict[str, Any]] = []
    cache_hits = 0
    cache_misses = 0
    total_frames = 0

    for seg in segments:
        if resolved_codec == "h264":
            gop_path = cache_dir / f"gop_{seg.content_hash}.mp4"
        else:
            gop_path = cache_dir / f"gop_{seg.content_hash}_{resolved_codec}_alpha{seg_ext}"

        f_start, f_end = _segment_frame_range(seg.t_start, seg.t_end, graph.canvas.fps)
        expected_frames = f_end - f_start
        if gop_path.exists() and gop_path.stat().st_size > 256:
            cache_hits += 1
            seg_frames = expected_frames
            cache_status = "hit"
        else:
            cache_misses += 1
            seg_frames = _encode_scene_gop_segment(
                graph,
                seg.segment_id,
                seg.t_start,
                seg.t_end,
                gop_path,
                scale=scale,
                audio_track=audio_track,
                codec=resolved_codec,
                workers=workers,
            )
            cache_status = "miss"

        total_frames += seg_frames
        segment_files.append(gop_path)
        segment_stats.append(
            {
                "segment_id": seg.segment_id,
                "kind": seg.kind,
                "t_start": seg.t_start,
                "t_end": seg.t_end,
                "scene_ids": list(seg.scene_ids),
                "content_hash": seg.content_hash,
                "cache": cache_status,
                "frames": seg_frames,
            }
        )

    audio_seam_bridges = 0
    mux_audio_pcm: Optional[np.ndarray] = None
    if audio_pcm is not None and np.asarray(audio_pcm).size > 0:
        mux_audio_pcm, audio_seam_bridges = _bridge_audio_across_segments(
            np.asarray(audio_pcm, dtype=np.float32),
            segments,
            fps=graph.canvas.fps,
            sr=SAMPLE_RATE,
        )
        if mux_audio_pcm.ndim > 1:
            mux_audio_pcm = np.mean(mux_audio_pcm, axis=0).astype(np.float32)

    with tempfile.TemporaryDirectory(prefix="kine_mux_") as tmpd:
        concat_txt = Path(tmpd) / "concat.txt"
        concat_txt.write_text(
            "\n".join(f"file '{p.resolve().as_posix()}'" for p in segment_files) + "\n",
            encoding="utf-8",
        )
        cmd = [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_txt),
        ]
        if mux_audio_pcm is not None and len(mux_audio_pcm) > 0:
            wav_p = Path(tmpd) / "audio.wav"
            write_wav_48k(wav_p, mux_audio_pcm)
            if resolved_codec == "vp9":
                a_codec = "libopus" if _ffmpeg_has_encoder("libopus") else "libvorbis"
                cmd.extend(["-i", str(wav_p), "-c:v", "copy", "-c:a", a_codec, "-b:a", "192k", "-shortest"])
            else:
                cmd.extend(["-i", str(wav_p), "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest"])
        else:
            cmd.extend(["-c", "copy"])

        if resolved_codec != "vp9":
            cmd.extend(["-movflags", "+faststart"])
        cmd.append(str(out_path))

        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            raise RuntimeError(f"FFmpeg concat/mux failed: {res.stderr}")

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "output": str(out_path),
        "total_frames": total_frames,
        "scenes": len(graph.schedule),
        "segment_count": len(segments),
        "segments": segment_stats,
        "l3_cas_hits": cache_hits,
        "l3_cas_misses": cache_misses,
        "audio_seam_bridges": audio_seam_bridges,
        "alpha": use_alpha,
        "codec": resolved_codec,
        "elapsed_ms": elapsed_ms,
    }


def render_contact_sheet(
    graph: CompiledGraph,
    out_png: Path,
    n_frames: int = 8,
    cols: int = 4,
    thumb_w: int = 480,
    audio_track: Optional[AudioFeatureTrack] = None,
) -> Path:
    """Render a labeled 360p/480p sparse keyframe contact sheet for instant visual audit."""
    scale = thumb_w / float(graph.canvas.width)
    th = max(16, int(round(graph.canvas.height * scale)))
    rows = max(1, (n_frames + cols - 1) // cols)
    pad = 8
    sheet = Image.new("RGB", (cols * thumb_w + (cols + 1) * pad, rows * th + (rows + 1) * pad), (12, 16, 24))
    draw = ImageDraw.Draw(sheet)

    dur = max(0.05, graph.program.duration)
    for i in range(n_frames):
        t = (i / float(max(1, n_frames - 1))) * max(0.0, dur - 1.0 / max(1, graph.canvas.fps))
        rgb = render_frame_rgb8(graph, t, scale=scale, audio_track=audio_track)
        im = Image.fromarray(rgb).resize((thumb_w, th), Image.Resampling.BILINEAR)
        r = i // cols
        c = i % cols
        ox = pad + c * (thumb_w + pad)
        oy = pad + r * (th + pad)
        sheet.paste(im, (ox, oy))
        draw.rectangle((ox + 6, oy + 6, ox + 115, oy + 24), fill=(0, 0, 0))
        draw.text((ox + 12, oy + 9), f"t={t:.2f}s (f{int(round(t * graph.canvas.fps))})", fill=(248, 250, 252))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_png)
    return out_png


# Public alias preserved for callers referencing `build_contact_sheet`
build_contact_sheet = render_contact_sheet
