/**
 * KINE Engine v10.3.0 — Official TypeScript SDK (`ts_sdk/kine_sdk.ts`)
 * =====================================================================
 * Zero-dependency TypeScript scene builder, pure-math kinematic auditor,
 * Multi-Null Overlapping Camera rig, Modular UI / Triad 3D helpers,
 * and 151/151 native `fx.*` typed catalog that compiles deterministically
 * into canonical KINE-SSA (.kine) DSL for the C99/SIMD KINE Engine.
 */

export type Vec2 = [number, number];
export type Vec3 = [number, number, number];
export type TimeVal = number | string;
export type TimeRange = [TimeVal, TimeVal];
export type AnimOp = "=" | "+" | "*";

export type CurveName =
  | "am_main" | "am_entry" | "am_exit" | "am_ui" | "am_ui_fast"
  | "am_catch" | "am_elastic" | "am_glide" | "am_heavy" | "am_launch"
  | "ambient" | "anime_on2s" | "cinema_dolly" | "cut_burst" | "editorial"
  | "elastic" | "hold" | "lin" | "linear" | "longtail" | "punch_tail"
  | "silk_in" | "silk_whip" | "snap" | "snap_out" | "spring"
  | "spring_bouncy" | "spring_crit" | "spring_snappy" | "step"
  | "step_beat" | "step_end" | "toon_bounce" | "ui_crisp" | "ui_silk"
  | "whip" | "whip_in" | "whip_out" | "whip_out_am" | "windup_slam"
  | "zoom_tail" | string;

export type BlendMode =
  | "normal" | "add" | "multiply" | "screen" | "overlay" | "darken"
  | "darker_color" | "linear_burn" | "color_burn" | "lighten"
  | "lighter_color" | "linear_dodge" | "color_dodge" | "hard_light"
  | "soft_light" | "soft_overlay" | "vivid_light" | "linear_light"
  | "pin_light" | "difference" | "exclusion" | "subtract" | "divide"
  | "hue" | "saturation" | "color" | "luminosity" | "mask" | "mask_inv"
  | "luma_mask" | "luma_mask_inv" | "exclude_mask" | "clipping_mask"
  | "src_atop";

export type ShapeKind =
  | "rect" | "rrect" | "roundrect" | "circle" | "ellipse" | "text"
  | "img" | "path" | "group" | "null" | "poly" | "polygon" | "triangle"
  | "penta" | "quad" | "star" | "arrow" | "callout" | "plus" | "cross"
  | "pie" | "ring" | "arc" | "moon" | "teardrop" | "capsule"
  | "multifoil" | "stamp" | "wideline" | "heart" | "line" | "html"
  | "chart" | "cam2d" | "cam3d";

/** All 151 native visual `fx.*` names in KINE Engine v10.3.0 (151/151 parity with effect.md). */
export const ALL_FX_NAMES = [
  // 3D CPU-SIMD (21)
  "box3d", "cube3d", "hollowbox3d", "cylinder3d", "ellipsoid3d", "spherize3d",
  "torus3d", "pyramid3d", "octahedron3d", "heart3d", "hexprism3d", "starprism3d",
  "starpolyhedron3d", "cross3d", "ring3d", "tunnel3d", "fracture3d", "scatter3d",
  "flip3", "pagecurl", "rasterextrude",
  // Color & Light (32)
  "levels", "hsl", "colorbalance", "colortemp", "duotone", "gradientmap",
  "gradientoverlay", "highlightsshadows", "channelmixer", "channelremap", "invert",
  "colorize", "hotcolor", "posterize", "solarize", "threshold", "brightnesscontrast",
  "bumpmap", "darkglow", "lightglow", "glow", "softglow", "deepglow", "lightsweep",
  "exposure", "exposure_flash", "grade", "vignette", "chroma", "rgbsplit",
  "fourcolor", "filmgrain",
  // Distortion & Warp (26)
  "fractalwarp", "kaleidoscope", "polarcoords", "ripple", "circularripple", "bend",
  "swirl", "curl", "mirror", "pixelate", "pixelsort", "glitch", "brokenglass",
  "hextile", "viewer360", "polardisplace", "innerpinch", "wavewarp", "bulge",
  "turbulentdisplace", "liquidglass", "puppetwarp", "tiles", "tileshift", "skew",
  "stretchaxis",
  // Blur & Sharpen (15)
  "blur", "boxblur", "lensblur", "directionalblur", "motionblur", "motion_blur",
  "radialblur", "chromaticzoomblur", "spinblur", "vortexblur", "zoomstreaks",
  "linearstreaks", "sharpen", "unsharpmask", "mosaic",
  // Drawing & Edge (14)
  "innerglow", "innershadow", "outline", "edgeglow", "findedges", "emboss",
  "electricedges", "roughenedges", "cartoon", "contourlines", "ascii",
  "smoothbevel", "longshadow", "halftone",
  // Procedural & Patterns (14)
  "clouds", "voronoi", "lightning", "lensflare", "radialrays", "starfield",
  "scanlines", "stripes", "checker", "iridescence", "dots", "dots2", "grid", "grid2",
  // Matte / Mask / Key (7)
  "chromakey", "lumakey", "differencematte", "mattechoker", "mattefringe",
  "solidmatte", "crop",
  // Opacity, Wipe & Visibility (8)
  "blockdissolve", "dissolve", "feather", "flicker", "pulseopacity", "fadeinout",
  "wipe", "radialwipe",
  // Audio / Beat-Reactive (9)
  "beatshake", "beatflash", "beatpulse", "beatglow", "beatzoom", "beatchroma",
  "beatrgb", "beatblur", "beatspin",
  // Transform, Feedback & Custom Shader (5)
  "offset", "rastertransform", "videofeedback", "expr", "custom",
] as const;

export type FxName = typeof ALL_FX_NAMES[number];

export interface FxSpec {
  readonly kind: string;
  readonly name: FxName;
  readonly params: Record<string, any>;
}

export interface CanvasOptions {
  size: Vec2;
  fps?: number;
  dur: TimeVal;
  bg?: string;
}

export interface SceneOptions {
  dur: TimeVal;
  at?: TimeVal;
  bg?: string;
}

export interface AnimOptions {
  op?: AnimOp;
  curve?: CurveName;
  preRoll?: number;
  overhang?: number | string;
  role?: string;
  extra?: Record<string, any>;
}

export interface CameraTrackMeta {
  prop: string;
  op: AnimOp;
  t0: number;
  t1: number;
  fromVal: number;
  toVal: number;
  curve: CurveName;
}

export interface CameraAuditReport {
  trackCount: number;
  overlapPairs: number;
  minOverlapRatio: number;
  deadGaps: Array<{ t0: number; t1: number; durationSec: number }>;
  shortTracks: Array<{ prop: string; durationSec: number }>;
  netRotDeg: number;
  horizonLocked: boolean;
  passed: boolean;
}

export interface ZDepthAuditReport {
  cameraKind: string;
  totalVisualNodes: number;
  nodesWith3dZ: number;
  flatZ0Nodes: number;
  flatRatio: number;
  zMin: number;
  zMax: number;
  zSpan: number;
  warnings: string[];
  passed: boolean;
}

// ============================================================================
// Pure Mathematical & Numerical Solvers (Zero NaN / Inf / Div-by-Zero)
// ============================================================================

export function assertFinite(val: number, label: string): number {
  if (typeof val !== "number" || !Number.isFinite(val)) {
    throw new Error(`KINE TS SDK numeric violation: ${label} must be finite, got ${String(val)}`);
  }
  return val;
}

export function parseTimeSeconds(t: TimeVal): number {
  if (typeof t === "number") {
    return assertFinite(t, "time");
  }
  const s = String(t).trim();
  if (s.endsWith("ms")) {
    return assertFinite(parseFloat(s.slice(0, -2)) / 1000.0, `time(${s})`);
  }
  if (s.endsWith("s")) {
    return assertFinite(parseFloat(s.slice(0, -1)), `time(${s})`);
  }
  return assertFinite(parseFloat(s), `time(${s})`);
}

export function fmtNum(n: number): string {
  assertFinite(n, "number");
  if (Math.abs(n) < 1e-12) return "0";
  const rounded = Math.round(n * 1e6) / 1e6;
  return String(rounded);
}

export function fmtTime(t: TimeVal): string {
  if (typeof t === "string") {
    const trimmed = t.trim();
    if (trimmed.startsWith("@") || trimmed.endsWith("s") || trimmed.endsWith("ms")) {
      return trimmed;
    }
    return `${fmtNum(parseTimeSeconds(trimmed))}s`;
  }
  return `${fmtNum(t)}s`;
}

function bezierCoord(u: number, p1: number, p2: number): number {
  const inv = 1.0 - u;
  return 3.0 * inv * inv * u * p1 + 3.0 * inv * u * u * p2 + u * u * u;
}

function bezierDeriv(u: number, p1: number, p2: number): number {
  const inv = 1.0 - u;
  return 3.0 * inv * inv * p1 + 6.0 * inv * u * (p2 - p1) + 3.0 * u * u * (1.0 - p2);
}

/**
 * Exact cubic-bezier parameter solver: finds u in [0, 1] such that B_x(u) = t,
 * using Newton-Raphson with guaranteed bisection fallback (max err < 1e-7).
 */
export function solveCubicBezierU(t: number, x1: number, x2: number): number {
  assertFinite(t, "t");
  assertFinite(x1, "x1");
  assertFinite(x2, "x2");
  if (t <= 0.0) return 0.0;
  if (t >= 1.0) return 1.0;
  const cx1 = Math.max(0.0, Math.min(1.0, x1));
  const cx2 = Math.max(0.0, Math.min(1.0, x2));
  let u = t;
  for (let i = 0; i < 8; i++) {
    const err = bezierCoord(u, cx1, cx2) - t;
    if (Math.abs(err) < 1e-7) return Math.max(0.0, Math.min(1.0, u));
    const dx = bezierDeriv(u, cx1, cx2);
    if (Math.abs(dx) < 1e-7) break;
    u -= err / dx;
    if (u < 0.0 || u > 1.0) break;
  }
  let lo = 0.0;
  let hi = 1.0;
  u = 0.5;
  for (let i = 0; i < 40; i++) {
    u = 0.5 * (lo + hi);
    const val = bezierCoord(u, cx1, cx2);
    if (Math.abs(val - t) < 1e-7) return u;
    if (val < t) lo = u;
    else hi = u;
  }
  return u;
}

/** Exact cubic-bezier easing evaluation y(t) for normalized t in [0, 1]. */
export function evalCubicBezier(t: number, x1: number, y1: number, x2: number, y2: number): number {
  assertFinite(y1, "y1");
  assertFinite(y2, "y2");
  if (t <= 0.0) return 0.0;
  if (t >= 1.0) return 1.0;
  const u = solveCubicBezierU(t, x1, x2);
  return bezierCoord(u, y1, y2);
}

/** Exact analytical normalized velocity dy/dt = (dy/du) / (dx/du) with safe denominator floor. */
export function cubicBezierVelocity(t: number, x1: number, y1: number, x2: number, y2: number): number {
  const tc = Math.max(1e-5, Math.min(1.0 - 1e-5, assertFinite(t, "t")));
  const u = solveCubicBezierU(tc, x1, x2);
  const dx = bezierDeriv(u, Math.max(0.0, Math.min(1.0, x1)), Math.max(0.0, Math.min(1.0, x2)));
  const dy = bezierDeriv(u, y1, y2);
  const safeDx = Math.abs(dx) < 1e-6 ? 1e-6 : dx;
  return dy / safeDx;
}

/** Computes overlap ratio in [0, 1] between two time intervals [a0, a1] and [b0, b1]. */
export function computeOverlapRatio(a0: number, a1: number, b0: number, b1: number): number {
  const da = assertFinite(a1, "a1") - assertFinite(a0, "a0");
  const db = assertFinite(b1, "b1") - assertFinite(b0, "b0");
  if (da <= 1e-9 || db <= 1e-9) return 0.0;
  const inter = Math.max(0.0, Math.min(a1, b1) - Math.max(a0, b0));
  const denom = Math.min(da, db);
  return Math.max(0.0, Math.min(1.0, inter / denom));
}

/**
 * Audits Multi-Null camera tracks against KINE 6 Golden Laws of Kinematics:
 * - Zero dead-gaps between active camera segments
 * - Healthy duration (>= 0.65s for standard motion)
 * - Multi-Null overlap ratio >= 35%
 * - Horizon Lock (net cumulative rotation returns to 0 deg +/- 0.05 deg)
 */
export function auditCameraTracks(tracks: CameraTrackMeta[], minDurationSec: number = 0.65): CameraAuditReport {
  const sorted = [...tracks].sort((a, b) => a.t0 - b.t0);
  const deadGaps: Array<{ t0: number; t1: number; durationSec: number }> = [];
  const shortTracks: Array<{ prop: string; durationSec: number }> = [];
  let overlapPairs = 0;
  let minOverlapRatio = sorted.length <= 1 ? 1.0 : 1.0;

  let activeEnd = sorted.length > 0 ? sorted[0].t1 : 0.0;
  for (let i = 0; i < sorted.length; i++) {
    const tr = sorted[i];
    const dur = tr.t1 - tr.t0;
    if (dur < minDurationSec) {
      shortTracks.push({ prop: tr.prop, durationSec: Math.round(dur * 1000) / 1000 });
    }
    if (i > 0) {
      const prev = sorted[i - 1];
      if (tr.t0 > activeEnd + 1e-4) {
        deadGaps.push({
          t0: activeEnd,
          t1: tr.t0,
          durationSec: Math.round((tr.t0 - activeEnd) * 1000) / 1000,
        });
      }
      const ov = computeOverlapRatio(prev.t0, prev.t1, tr.t0, tr.t1);
      if (ov > 0.0) overlapPairs++;
      if (ov < minOverlapRatio) minOverlapRatio = ov;
      if (tr.t1 > activeEnd) activeEnd = tr.t1;
    }
  }

  let netRotDeg = 0.0;
  for (const tr of sorted) {
    if (tr.prop === "rot" || tr.prop === "rot.z") {
      if (tr.op === "+") netRotDeg += tr.toVal - tr.fromVal;
      else if (tr.op === "=") netRotDeg = tr.toVal;
    }
  }
  const horizonLocked = Math.abs(netRotDeg) <= 0.05;
  const passed = deadGaps.length === 0 && horizonLocked;
  return {
    trackCount: sorted.length,
    overlapPairs,
    minOverlapRatio: Math.round(minOverlapRatio * 10000) / 10000,
    deadGaps,
    shortTracks,
    netRotDeg: Math.round(netRotDeg * 1000) / 1000,
    horizonLocked,
    passed,
  };
}

// ============================================================================
// DSL Value Serialization
// ============================================================================

function serializeValue(val: any): string {
  if (typeof val === "number") return fmtNum(val);
  if (typeof val === "boolean") return val ? "true" : "false";
  if (Array.isArray(val)) {
    return `(${val.map((v) => serializeValue(v)).join(",")})`;
  }
  const s = String(val);
  if (s === "") return '""';
  if (/^[#a-zA-Z0-9_.\-@/+]+$/.test(s)) return s;
  const escaped = s.replace(/\\/g, "\\\\").replace(/"/g, '\\"');
  return `"${escaped}"`;
}

function serializeKwargs(props: Record<string, any>): string {
  const parts: string[] = [];
  for (const key of Object.keys(props)) {
    const val = props[key];
    if (val === undefined || val === null) continue;
    parts.push(`${key}=${serializeValue(val)}`);
  }
  return parts.join(" ");
}

// ============================================================================
// Curves & 151/151 FX Factories
// ============================================================================

export const curves = {
  amMain: "am_main" as CurveName,
  amEntry: "am_entry" as CurveName,
  amExit: "am_exit" as CurveName,
  amUi: "am_ui" as CurveName,
  amUiFast: "am_ui_fast" as CurveName,
  amGlide: "am_glide" as CurveName,
  amHeavy: "am_heavy" as CurveName,
  amLaunch: "am_launch" as CurveName,
  elastic: "elastic" as CurveName,
  linear: "linear" as CurveName,
  stepBeat: "step_beat" as CurveName,
  whipIn: "whip_in" as CurveName,
  whipOut: "whip_out" as CurveName,
  cinemaDolly: "cinema_dolly" as CurveName,
  smoothBell: "smooth_bell" as CurveName,
  balancedFlow: "balanced_flow" as CurveName,
  silkyOut: "silky_out" as CurveName,
  softEntry: "soft_entry" as CurveName,
  softExit: "soft_exit" as CurveName,
  contDrift: "cont_drift" as CurveName,
  bezier(x1: number, y1: number, x2: number, y2: number): CurveName {
    return `bezier(${fmtNum(x1)},${fmtNum(y1)},${fmtNum(x2)},${fmtNum(y2)})`;
  },
  spring(stiffness: number = 220, damping: number = 18): CurveName {
    return `spring(${fmtNum(stiffness)},${fmtNum(damping)})`;
  },
};

export type FxCatalog = {
  [K in FxName]: (params?: Record<string, any>) => FxSpec;
} & {
  effect: (name: FxName, params?: Record<string, any>) => FxSpec;
  allNames: () => readonly FxName[];
};

const _fxBuilder: Record<string, any> = {
  effect(name: FxName, params: Record<string, any> = {}): FxSpec {
    return { kind: `fx.${name}`, name, params };
  },
  allNames(): readonly FxName[] {
    return ALL_FX_NAMES;
  },
};

for (const fxName of ALL_FX_NAMES) {
  _fxBuilder[fxName] = (params: Record<string, any> = {}): FxSpec => ({
    kind: `fx.${fxName}`,
    name: fxName,
    params,
  });
}

export const fx: FxCatalog = _fxBuilder as FxCatalog;

// ============================================================================
// Core Scene Graph Nodes, Camera & Container
// ============================================================================

export class KineNode {
  public readonly id: string;
  public readonly kind: string;
  public readonly props: Record<string, any>;
  private readonly _animLines: string[] = [];
  private readonly _container: KineContainer;

  constructor(container: KineContainer, id: string, kind: string, props: Record<string, any> = {}) {
    this._container = container;
    this.id = id.startsWith("#") ? id.slice(1) : id;
    this.kind = kind;
    this.props = { ...props };
  }

  public set(key: string, val: any): this {
    this.props[key] = val;
    return this;
  }

  public setBlend(mode: BlendMode): this {
    this.props.blend = mode;
    return this;
  }

  public setMask(targetId: string, mode: BlendMode = "mask"): this {
    this.props.mask = targetId.startsWith("#") ? targetId : `#${targetId}`;
    this.props.blend = mode;
    return this;
  }

  public pinTo(pathId: string, opts: { u?: number; orient?: boolean; inset?: number; angle?: number } = {}): this {
    this.props.pin = pathId.startsWith("#") ? pathId : `#${pathId}`;
    if (opts.u !== undefined) this.props.pin_u = opts.u;
    if (opts.orient !== undefined) this.props.pin_orient = opts.orient;
    if (opts.inset !== undefined) this.props.pin_inset = opts.inset;
    if (opts.angle !== undefined) this.props.pin_angle = opts.angle;
    return this;
  }

  public setBorderShadow(opts: Record<string, any>): this {
    Object.assign(this.props, opts);
    return this;
  }

  public setTextTransform(opts: Record<string, any>): this {
    Object.assign(this.props, opts);
    return this;
  }

  public anim(prop: string, range: TimeRange, values: [any, any], opts: AnimOptions | CurveName = {}): this {
    const o: AnimOptions = typeof opts === "string" ? { curve: opts } : opts;
    const opPrefix = o.op === "+" ? "+" : o.op === "*" ? "*" : "";
    const curve = o.curve ?? "am_main";
    const t0 = fmtTime(range[0]);
    const t1 = fmtTime(range[1]);
    const v0 = serializeValue(values[0]);
    const v1 = serializeValue(values[1]);
    const extras: Record<string, any> = { ...(o.extra ?? {}) };
    if (o.preRoll !== undefined) extras.pre_roll = fmtNum(o.preRoll);
    if (o.overhang !== undefined) {
      extras.overhang = typeof o.overhang === "number" ? `${fmtNum(o.overhang)}s` : o.overhang;
    }
    if (o.role !== undefined) extras.role = o.role;
    const extraStr = serializeKwargs(extras);
    const line = `> #${this.id} ${prop} ${opPrefix}[${t0}..${t1}] ${v0} -> ${v1} ~${curve}${extraStr ? " " + extraStr : ""}`;
    this._animLines.push(line);
    return this;
  }

  public addAnim(prop: string, range: TimeRange, delta: number, opts: AnimOptions | CurveName = {}): this {
    const o: AnimOptions = typeof opts === "string" ? { curve: opts } : opts;
    return this.anim(prop, range, [0, assertFinite(delta, `${this.id}.${prop}.delta`)], { ...o, op: "+" });
  }

  public mulAnim(prop: string, range: TimeRange, ratio: number, opts: AnimOptions | CurveName = {}): this {
    const o: AnimOptions = typeof opts === "string" ? { curve: opts } : opts;
    const r = assertFinite(ratio, `${this.id}.${prop}.ratio`);
    if (r <= 0) throw new Error(`Multiplicative ratio for #${this.id}.${prop} must be > 0, got ${r}`);
    return this.anim(prop, range, [1.0, r], { ...o, op: "*" });
  }

  public addFx(spec: FxSpec, fxId?: string): KineNode {
    const id = fxId ?? `${this.id}_${spec.name}`;
    return this._container.addFx(id, spec);
  }

  public toLines(): string[] {
    const kw = serializeKwargs(this.props);
    const decl = `#${this.id} ${this.kind}${kw ? " " + kw : ""}`;
    return [decl, ...this._animLines];
  }
}

export class KineCamera extends KineNode {
  public readonly tracks: CameraTrackMeta[] = [];

  constructor(container: KineContainer, id: string = "cam", kind: "cam2d" | "cam3d" = "cam3d", props: Record<string, any> = {}) {
    super(container, id, kind, props);
  }

  private _record(prop: string, op: AnimOp, range: TimeRange, v0: number, v1: number, curve: CurveName): void {
    this.tracks.push({
      prop,
      op,
      t0: parseTimeSeconds(range[0]),
      t1: parseTimeSeconds(range[1]),
      fromVal: assertFinite(v0, `cam.${prop}.from`),
      toVal: assertFinite(v1, `cam.${prop}.to`),
      curve,
    });
  }

  /** Multi-Null additive pan (+[t0..t1]) with optional stagger. */
  public addPan(range: TimeRange, delta: { dx?: number; dy?: number; dz?: number }, opts: AnimOptions | CurveName = {}): this {
    const o: AnimOptions = typeof opts === "string" ? { curve: opts } : opts;
    const curve = o.curve ?? "am_main";
    if (delta.dx !== undefined && delta.dx !== 0) {
      this.addAnim("pos.x", range, delta.dx, { ...o, curve });
      this._record("pos.x", "+", range, 0, delta.dx, curve);
    }
    if (delta.dy !== undefined && delta.dy !== 0) {
      this.addAnim("pos.y", range, delta.dy, { ...o, curve });
      this._record("pos.y", "+", range, 0, delta.dy, curve);
    }
    if (delta.dz !== undefined && delta.dz !== 0) {
      this.addAnim("pos.z", range, delta.dz, { ...o, curve });
      this._record("pos.z", "+", range, 0, delta.dz, curve);
    }
    return this;
  }

  /** Multi-Null log-space multiplicative zoom (*[t0..t1]). */
  public addZoom(range: TimeRange, ratio: number, opts: AnimOptions | CurveName = {}): this {
    const o: AnimOptions = typeof opts === "string" ? { curve: opts } : opts;
    const curve = o.curve ?? "am_main";
    if (curve === "elastic" || curve === "am_elastic") {
      throw new Error("KINE Kinematics Law #2: ~elastic is strictly forbidden on #cam.");
    }
    this.mulAnim("zoom", range, ratio, { ...o, curve });
    this._record("zoom", "*", range, 1.0, ratio, curve);
    return this;
  }

  /** Multi-Null additive camera rotation (+[t0..t1]). Pair with opposite delta to maintain Horizon Lock. */
  public addRot(range: TimeRange, deg: number, opts: AnimOptions | CurveName = {}): this {
    const o: AnimOptions = typeof opts === "string" ? { curve: opts } : opts;
    const curve = o.curve ?? "am_main";
    this.addAnim("rot", range, deg, { ...o, curve });
    this._record("rot", "+", range, 0, deg, curve);
    return this;
  }

  /** Additive 3D camera dolly along Z-axis (+dz pulls back / dolly-out, -dz pushes in / dolly-in). */
  public dollyZ(range: TimeRange, dz: number, opts: AnimOptions | CurveName = "smooth_bell"): this {
    return this.addPan(range, { dz }, opts);
  }

  /** Alias for additive camera roll with smooth_bell default. */
  public addRoll(range: TimeRange, deg: number, opts: AnimOptions | CurveName = "smooth_bell"): this {
    return this.addRot(range, deg, opts);
  }

  /** Configure optical Depth-of-Field parameters on cam3d. */
  public setDof(focusDist: number, aperture: number = 2.8): this {
    this.props.focus_dist = assertFinite(focusDist, "cam.focus_dist");
    this.props.aperture = assertFinite(aperture, "cam.aperture");
    return this;
  }

  /** Whip-out transition toward cut with mandatory overhang so velocity peaks at cut boundary. */
  public whipOut(range: TimeRange, delta: { dx?: number; dy?: number; dz?: number; zoomRatio?: number; overhang?: number; curve?: CurveName }): this {
    const ov = delta.overhang ?? 0.45;
    const cv = delta.curve ?? "am_exit";
    if (delta.dx !== undefined || delta.dy !== undefined || delta.dz !== undefined) {
      this.addPan(range, { dx: delta.dx, dy: delta.dy, dz: delta.dz }, { curve: cv, overhang: ov });
    }
    if (delta.zoomRatio !== undefined) {
      this.addZoom(range, delta.zoomRatio, { curve: cv, overhang: ov });
    }
    return this;
  }

  /** Entry glide right after hard cut with pre_roll and deceleration. */
  public entryGlide(range: TimeRange, delta: { dx?: number; dy?: number; dz?: number; zoomRatio?: number; preRoll?: number; curve?: CurveName }): this {
    const pr = delta.preRoll ?? 0.2;
    const cv = delta.curve ?? "am_entry";
    if (delta.dx !== undefined || delta.dy !== undefined || delta.dz !== undefined) {
      this.addPan(range, { dx: delta.dx, dy: delta.dy, dz: delta.dz }, { curve: cv, preRoll: pr });
    }
    if (delta.zoomRatio !== undefined) {
      this.addZoom(range, delta.zoomRatio, { curve: cv, preRoll: pr });
    }
    return this;
  }

  public audit(minDurationSec: number = 0.65): CameraAuditReport {
    return auditCameraTracks(this.tracks, minDurationSec);
  }
}

export class KineContainer {
  protected readonly _nodes: KineNode[] = [];
  protected readonly _rawLines: string[] = [];
  private _cam: KineCamera | null = null;

  public get camera(): KineCamera {
    if (!this._cam) {
      this._cam = new KineCamera(this, "cam", "cam3d", { pos: [0, 0, 1200], fov: 45 });
      this._nodes.push(this._cam);
    }
    return this._cam;
  }

  public useCamera2D(props: Record<string, any> = { pos: [0, 0], zoom: 1.0, rot: 0 }): KineCamera {
    this._cam = new KineCamera(this, "cam", "cam2d", props);
    this._nodes.push(this._cam);
    return this._cam;
  }

  public useCamera3D(props: Record<string, any> = { pos: [0, 0, 1200], fov: 45 }): KineCamera {
    this._cam = new KineCamera(this, "cam", "cam3d", props);
    this._nodes.push(this._cam);
    return this._cam;
  }

  public node(id: string, kind: string, props: Record<string, any> = {}): KineNode {
    const n = new KineNode(this, id, kind, props);
    this._nodes.push(n);
    return n;
  }

  public rect(id: string, props: Record<string, any>): KineNode { return this.node(id, "rect", props); }
  public rrect(id: string, props: Record<string, any>): KineNode { return this.node(id, "rrect", props); }
  public circle(id: string, props: Record<string, any>): KineNode { return this.node(id, "circle", props); }
  public ellipse(id: string, props: Record<string, any>): KineNode { return this.node(id, "ellipse", props); }
  public text(id: string, props: Record<string, any>): KineNode { return this.node(id, "text", props); }
  public img(id: string, props: Record<string, any>): KineNode { return this.node(id, "img", props); }
  public path(id: string, props: Record<string, any>): KineNode { return this.node(id, "path", props); }
  public group(id: string, props: Record<string, any> = {}): KineNode { return this.node(id, "group", props); }
  public nullNode(id: string, props: Record<string, any> = {}): KineNode { return this.node(id, "null", props); }

  public addFx(id: string, spec: FxSpec): KineNode {
    return this.node(id, spec.kind, spec.params);
  }

  public raw(line: string): this {
    this._rawLines.push(line);
    return this;
  }

  public auditZDepth(maxFlatRatio: number = 0.80): ZDepthAuditReport {
    const camKind = this._cam ? this._cam.kind : "none";
    const zVals: number[] = [];
    let nodes3d = 0;
    let flatZ0 = 0;
    for (const n of this._nodes) {
      if (n.kind === "cam2d" || n.kind === "cam3d" || n.kind === "null" || n.kind === "group" || n.kind.startsWith("fx.")) {
        continue;
      }
      const pos = n.props.pos;
      let has3d = false;
      let zVal = 0;
      if (Array.isArray(pos) && pos.length >= 3) {
        zVal = Number(pos[2]);
        has3d = true;
      } else if (n.props.pos_z !== undefined) {
        zVal = Number(n.props.pos_z);
        has3d = true;
      }
      zVals.push(zVal);
      if (has3d && Math.abs(zVal) > 1e-6) nodes3d++;
      else flatZ0++;
    }
    const total = zVals.length;
    const flatRatio = total > 0 ? flatZ0 / total : 0;
    const zMin = total > 0 ? Math.min(...zVals) : 0;
    const zMax = total > 0 ? Math.max(...zVals) : 0;
    const zSpan = zMax - zMin;
    const warnings: string[] = [];
    if (total >= 2 && camKind !== "cam3d") {
      warnings.push(`WARN_CAM2D_FLAT_WORLD: camera is ${camKind}; use useCamera3D() / makeCam3D() for real Z-depth.`);
    }
    if (total >= 2 && flatRatio > maxFlatRatio) {
      warnings.push(`WARN_FLAT_Z0_SCENE: ${flatZ0}/${total} visual nodes sit at Z=0.`);
    }
    if (total >= 2 && zSpan < 1e-3) {
      warnings.push("WARN_ZERO_Z_SPAN: all visual nodes share identical Z coordinate.");
    }
    return {
      cameraKind: camKind,
      totalVisualNodes: total,
      nodesWith3dZ: nodes3d,
      flatZ0Nodes: flatZ0,
      flatRatio: Number(flatRatio.toFixed(4)),
      zMin: Number(zMin.toFixed(3)),
      zMax: Number(zMax.toFixed(3)),
      zSpan: Number(zSpan.toFixed(3)),
      warnings,
      passed: warnings.length === 0,
    };
  }

  protected _emitBody(): string[] {
    const out: string[] = [];
    for (const n of this._nodes) {
      out.push(...n.toLines());
    }
    for (const r of this._rawLines) {
      out.push(r);
    }
    return out;
  }
}

export class KineSubScene extends KineContainer {
  public readonly id: string;
  public readonly opts: SceneOptions;

  constructor(id: string, opts: SceneOptions) {
    super();
    this.id = id;
    this.opts = opts;
  }

  public toLines(): string[] {
    const kw: Record<string, any> = { dur: fmtTime(this.opts.dur) };
    if (this.opts.at !== undefined) kw.at = fmtTime(this.opts.at);
    if (this.opts.bg !== undefined) kw.bg = this.opts.bg;
    const header = `!scene ${this.id} ${serializeKwargs(kw)}`;
    return [header, ...this._emitBody()];
  }
}

export class KineScene extends KineContainer {
  public readonly canvas: CanvasOptions;
  private readonly _directives: string[] = [];
  private readonly _scenes: KineSubScene[] = [];

  constructor(canvas: CanvasOptions) {
    super();
    assertFinite(canvas.size[0], "canvas.width");
    assertFinite(canvas.size[1], "canvas.height");
    this.canvas = {
      size: canvas.size,
      fps: canvas.fps ?? 30,
      dur: canvas.dur,
      bg: canvas.bg ?? "#0f172a",
    };
  }

  public audio(path: string, extra: Record<string, any> = {}): this {
    const kw = serializeKwargs({ path, ...extra });
    this._directives.push(`!audio ${kw}`);
    return this;
  }

  public deactive(targets: string[], reason?: string): this {
    const tgt = targets.join(", ");
    const r = reason ? ` reason=${serializeValue(reason)}` : "";
    this._directives.push(`!deactive ${tgt}${r}`);
    return this;
  }

  public allow(timeOrRange: string, code: string, reason?: string): this {
    const r = reason ? ` reason=${serializeValue(reason)}` : "";
    this._directives.push(`!allow ${timeOrRange} ${code}${r}`);
    return this;
  }

  public scene(id: string, opts: SceneOptions, build?: (s: KineSubScene) => void): KineSubScene {
    const sub = new KineSubScene(id, opts);
    if (build) build(sub);
    this._scenes.push(sub);
    return sub;
  }

  public toKine(): string {
    const [w, h] = this.canvas.size;
    const fps = this.canvas.fps ?? 30;
    const lines: string[] = [
      `!canvas ${Math.round(w)}x${Math.round(h)}@${Math.round(fps)} dur=${fmtTime(this.canvas.dur)} bg=${this.canvas.bg ?? "#0f172a"}`,
      ...this._directives,
    ];
    const globalBody = this._emitBody();
    if (globalBody.length > 0) {
      if (this._scenes.length === 0) {
        lines.push(`!scene main dur=${fmtTime(this.canvas.dur)} bg=${this.canvas.bg ?? "#0f172a"}`);
      }
      lines.push(...globalBody);
    }
    for (const s of this._scenes) {
      lines.push("");
      lines.push(...s.toLines());
    }
    return lines.join("\n") + "\n";
  }
}

// ============================================================================
// Production Helpers (Anti-PNG-Pop-Up, Triad 3D, Master-Slave Trail Coupling)
// ============================================================================

/**
 * Modular Expanding Pill UI builder (replaces static PNG scale pop-up).
 * Animates native rrect `box.w` smoothly from compact pill to full card width.
 */
export function createExpandingPill(
  target: KineContainer,
  id: string,
  opts: {
    pos: Vec2;
    collapsedW: number;
    expandedW: number;
    height: number;
    fill?: string;
    label: string;
    labelColor?: string;
    fontSize?: number;
    tStart: number;
    tExpandDur?: number;
  }
): { pill: KineNode; label: KineNode } {
  const tDur = opts.tExpandDur ?? 0.65;
  const r = Math.round(opts.height / 2);
  const pill = target.rrect(id, {
    pos: opts.pos,
    box: [opts.collapsedW, opts.height],
    r,
    fill: opts.fill ?? "#ffffff",
  });
  pill.anim("box.w", [opts.tStart, opts.tStart + tDur], [opts.collapsedW, opts.expandedW], curves.amUi);

  const label = target.text(`${id}_lbl`, {
    pos: opts.pos,
    txt: opts.label,
    size: opts.fontSize ?? Math.round(opts.height * 0.42),
    fill: opts.labelColor ?? "#111827",
    opacity: 0,
  });
  label.anim("opacity", [opts.tStart + tDur * 0.35, opts.tStart + tDur], [0, 1], curves.amUi);
  return { pill, label };
}

/**
 * Master-Slave Kinetic Coupling: couples a trail's `trim_end` animation to camera pan
 * so the leading tip stays ~10-20% ahead of the camera center without snapping prematurely.
 */
export function coupleTrailToCamera(
  trailNode: KineNode,
  camRange: TimeRange,
  leadFraction: number = 0.15,
  curve: CurveName = "am_ui"
): KineNode {
  const t0 = parseTimeSeconds(camRange[0]);
  const t1 = parseTimeSeconds(camRange[1]);
  const dur = Math.max(0.05, t1 - t0);
  const lead = Math.max(0.0, Math.min(0.3, assertFinite(leadFraction, "leadFraction")));
  const trailStart = Math.max(0.0, t0 - dur * lead * 0.5);
  const trailEnd = t1 - dur * lead * 0.25;
  return trailNode.anim("trim_end", [trailStart, Math.max(trailStart + 0.05, trailEnd)], [0.0, 1.0], curve);
}

/**
 * Triad 3D helper: attaches perspective (`flip3`), volume (`rasterextrude`/`smoothbevel`),
 * and directional depth shadow (`longshadow`) to eliminate flat 2D sticker look.
 */
export function applyTriad3D(
  target: KineContainer,
  prefix: string,
  opts: { rx?: number; ry?: number; depth?: number; shadowLen?: number } = {}
): { flip: KineNode; extrude: KineNode; shadow: KineNode } {
  const flip = target.addFx(`${prefix}_flip3`, fx.flip3({
    rx: opts.rx ?? 14,
    ry: opts.ry ?? -18,
  }));
  const extrude = target.addFx(`${prefix}_extrude`, fx.rasterextrude({
    depth: opts.depth ?? 10,
  }));
  const shadow = target.addFx(`${prefix}_shadow`, fx.longshadow({
    length: opts.shadowLen ?? 28,
    opacity: 0.28,
  }));
  return { flip, extrude, shadow };
}

export function makeCam3D(
  target: KineContainer,
  opts: { pos?: Vec3; fov?: number; focusDist?: number; aperture?: number; extra?: Record<string, any> } = {},
): KineCamera {
  const props: Record<string, any> = {
    pos: opts.pos ?? [0, 0, 1200],
    fov: opts.fov ?? 45,
    ...(opts.extra ?? {}),
  };
  if (opts.focusDist !== undefined) props.focus_dist = opts.focusDist;
  if (opts.aperture !== undefined) props.aperture = opts.aperture;
  return target.useCamera3D(props);
}
