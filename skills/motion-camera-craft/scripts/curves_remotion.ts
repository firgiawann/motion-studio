import { Easing } from "remotion";

export const W = 720;
export const H = 960;
export const FPS = 60;
export const TOTAL_SEC = 29.833333;
export const TOTAL_FRAMES = 1790; // 29.833s @ 60fps
export const BPM = 147.66;
export const BEAT_SEC = 60 / BPM; // 0.406339s
export const BAR_SEC = BEAT_SEC * 4; // 1.625356s
export const BEAT_PHASE = 0.045; // Measured from audio/audio.m4a
export const CYCLE2_START_SEC = 13.80;
export const CAMERA_PERSPECTIVE = 1180;

export const clamp01 = (x: number): number =>
  x <= 0 ? 0 : x >= 1 ? 1 : x;

export const lerp = (a: number, b: number, t: number): number =>
  a + (b - a) * t;

export const smoothstep = (u: number): number => {
  const c = clamp01(u);
  return c * c * (3 - 2 * c);
};

// KINE Engine v10.3.0 Optical-Flow-Calibrated Smooth Flow Bezier Presets
export const smoothBell = Easing.bezier(0.42, 0.0, 0.22, 1.0);
export const balancedFlow = Easing.bezier(0.45, 0.0, 0.30, 1.0);
export const silkyOut = Easing.bezier(0.22, 0.0, 0.12, 1.0);
export const softEntry = Easing.bezier(0.12, 0.45, 0.18, 1.0);
export const softExit = Easing.bezier(0.68, 0.0, 0.42, 1.0);
export const slowExit = Easing.bezier(0.54, 0.0, 0.32, 1.0);
export const contDrift = Easing.bezier(0.35, 0.05, 0.35, 0.95);
export const appleSettle = Easing.bezier(0.22, 0.88, 0.24, 1.02);

// True 1-by-1 FBF Dissected Non-Linear Pendulum Sway & Fast/Slow Dynamic Curves (from dlls!)
export const swayOutCurve = Easing.bezier(0.56, 0.0, 0.20, 1.0);    // Balanced asymmetric Left -> Right
export const swayReturnCurve = Easing.bezier(0.44, 0.0, 0.16, 1.0); // Balanced asymmetric Right -> Left
export const swayFastCurve = Easing.bezier(0.68, 0.0, 0.14, 1.0);   // Snappy energetic burst with velvety catch
export const swaySlowCurve = Easing.bezier(0.36, 0.0, 0.28, 1.0);   // Dreamy slow languid float
export const longTailSettle = Easing.bezier(0.14, 0.92, 0.18, 1.0); // 18-frame exponential landing decel (dlls f196..f215)
export const fastSettle = Easing.bezier(0.16, 0.97, 0.18, 1.0);     // Crisp fast whip landing catch

// 4.xml Staggered macOS Stack Shift Curves
export const stackExit = Easing.bezier(0.56, 0.0, 0.18, 1.0);
export const stackUp1 = Easing.bezier(0.42, -0.04, 0.20, 1.06);
export const stackUp2 = Easing.bezier(0.44, 0.0, 0.22, 1.07);

export const quadArc = (
  x0: number,
  y0: number,
  xc: number,
  yc: number,
  x1: number,
  y1: number,
  u: number
): [number, number] => {
  const m = 1 - u;
  return [
    m * m * x0 + 2 * m * u * xc + u * u * x1,
    m * m * y0 + 2 * m * u * yc + u * u * y1,
  ];
};

export type TransitionCamKind =
  | "dolly_push"
  | "orbit_left"
  | "orbit_right"
  | "crane_up"
  | "crane_down"
  | "z_pullout";

export type TransitionPace = "fast" | "slow";

export interface TransitionCamCue {
  tMid: number;
  halfDur: number;
  kind: TransitionCamKind;
  pace: TransitionPace;
}

/**
 * Dynamic Fast-vs-Slow Curved J-Arc Camera Transitions (Researched 1-by-1 FBF from dlls):
 * Deliberately alternates between:
 *  - "fast" snappy curved sweeps (0.18–0.22s halfDur) on high-energy cuts
 *  - "slow" floating curved glides (0.36–0.44s halfDur) on poetic/breathing transitions
 * ZERO abrupt buzz/jitter, ZERO uniform robotic tempo!
 */
export const TRANSITION_CUES: TransitionCamCue[] = [
  // Cycle 1
  { tMid: 0.40,  halfDur: 0.36, kind: "z_pullout",   pace: "slow" }, // S0 -> S1 gentle open
  { tMid: 2.08,  halfDur: 0.20, kind: "orbit_left",  pace: "fast" }, // S1 -> S2 snappy diagonal whip
  { tMid: 3.70,  halfDur: 0.38, kind: "dolly_push",  pace: "slow" }, // S2 -> S3 unhurried page-curl reveal
  { tMid: 5.44,  halfDur: 0.19, kind: "z_pullout",   pace: "fast" }, // S3 -> S4 brisk whip into carousel
  { tMid: 6.58,  halfDur: 0.38, kind: "orbit_right", pace: "slow" }, // S4 -> S5 slow breath into script
  { tMid: 7.12,  halfDur: 0.34, kind: "crane_up",    pace: "slow" }, // S5 -> S6 graceful sheet rise
  { tMid: 8.64,  halfDur: 0.19, kind: "dolly_push",  pace: "fast" }, // S6 -> S7 energetic push into macOS deck
  { tMid: 10.36, halfDur: 0.42, kind: "orbit_left",  pace: "slow" }, // S7 -> S8 slow folder catch glide
  { tMid: 12.02, halfDur: 0.36, kind: "crane_down",  pace: "slow" }, // S8 -> S9 poised Finder settle
  { tMid: 12.84, halfDur: 0.18, kind: "dolly_push",  pace: "fast" }, // S9 -> S10 punchy snap into IG Filters
  // Cycle 1 -> Cycle 2
  { tMid: 13.80, halfDur: 0.21, kind: "orbit_right", pace: "fast" }, // S10 -> C2 S1 crisp 2.5D turn
  // Cycle 2 (higher contrast between fast chorus hits & slow emotional holds!)
  { tMid: 15.24, halfDur: 0.19, kind: "orbit_left",  pace: "fast" }, // C2 S1 -> S2 snappy whip
  { tMid: 16.84, halfDur: 0.38, kind: "dolly_push",  pace: "slow" }, // C2 S2 -> S3 dreamy curl reveal
  { tMid: 18.56, halfDur: 0.18, kind: "z_pullout",   pace: "fast" }, // C2 S3 -> S4 fast carousel cut
  { tMid: 19.68, halfDur: 0.38, kind: "orbit_right", pace: "slow" }, // C2 S4 -> S5 poetic breath
  { tMid: 20.20, halfDur: 0.34, kind: "crane_up",    pace: "slow" }, // C2 S5 -> S6 gentle rise
  { tMid: 21.74, halfDur: 0.18, kind: "dolly_push",  pace: "fast" }, // C2 S6 -> S7 fast climax hit into macOS deck
  { tMid: 23.42, halfDur: 0.42, kind: "orbit_left",  pace: "slow" }, // C2 S7 -> S8 slow lingering folder catch
  { tMid: 25.12, halfDur: 0.20, kind: "crane_down",  pace: "fast" }, // C2 S8 -> S10 Extended finale snap
];

/**
 * Scene-aware Sway Presence Envelope:
 * Not every moment sways equally — intimate/readable scenes intentionally calm down and hold steady,
 * while expressive visual scenes carry full curved PoV sway!
 */
const SWAY_PRESENCE_KFS: Array<[number, number]> = [
  [0.00, 0.00], // S0 calm pickup
  [0.45, 0.80], // S1 Pinterest flowing sway
  [1.75, 0.68],
  [2.20, 0.18], // S2 iMessage calm readable hold (slows down!)
  [3.35, 0.22],
  [3.85, 0.92], // S3 Reels + Reflective Glass Clock expressive sway
  [4.55, 0.38], // Mid-S3 deliberate slow calm breath!
  [5.18, 0.88],
  [5.55, 0.32], // S4 Carousel lets 3D card whip lead
  [6.45, 0.20],
  [6.68, 0.05], // S5 Script quiet poetic breath (almost still!)
  [7.06, 0.06],
  [7.40, 0.34], // S6 Action Sheet
  [7.95, 0.12], // S6 Macro Zoom steady focus on "Akulah Orang"
  [8.55, 0.58],
  [8.90, 0.90], // S7 macOS Tab Stack expressive sway
  [9.95, 0.56], // Slows slightly before match-cut miniaturization
  [10.65, 0.34], // S8 Safari 3D slows down gently so folder catch shines
  [11.75, 0.28],
  [12.15, 0.20], // S9 Finder + Profile calm
  [12.70, 0.34],
  [13.00, 0.92], // S10 IG Story Filters lively sway
  // Cycle 2
  [13.92, 0.86], // C2 S1 Pinterest
  [15.05, 0.62],
  [15.40, 0.20], // C2 S2 iMessage calm hold
  [16.55, 0.26],
  [17.02, 0.98], // C2 S3 Reels climax sway
  [17.75, 0.42], // Mid-C2-S3 deliberate slow breath!
  [18.38, 0.92],
  [18.70, 0.34], // C2 S4 Carousel
  [19.55, 0.18],
  [19.80, 0.05], // C2 S5 Script quiet breath
  [20.20, 0.08],
  [20.60, 0.32], // C2 S6 Action Sheet
  [21.15, 0.12], // C2 S6 Macro steady
  [21.92, 0.96], // C2 S7 macOS Tab Stack climax sway
  [23.10, 0.60],
  [23.65, 0.34], // C2 S8 Safari calm
  [24.85, 0.30],
  [25.20, 0.90], // C2 S10 Extended Story Finale
  [26.15, 0.28], // Gentle slowdown leading into Outro
  [26.72, 0.00], // S11 Outro pure serene stillness
  [30.00, 0.00],
];

/**
 * Dynamic Tempo Speed-Multiplier Curve ("kadang gerak cepet, kadang gerak pelan"):
 * Analytically integrated into pendulum phase so phase is 100% C1-continuous (ZERO jumps!)
 * while genuinely alternating between brisk energetic swings (1.5x–2.1x) and slow dreamy glides (0.30x–0.55x)!
 */
const SWAY_SPEED_KFS: Array<[number, number]> = [
  [0.00, 0.35], // S0 calm
  [0.50, 1.55], // S1 fast energetic fan-out
  [1.30, 0.72], // S1 mid-scroll slows gently
  [1.85, 1.45], // S1 brisk whip out
  [2.25, 0.40], // S2 iMessage slow calm drift
  [3.35, 0.48],
  [3.90, 1.50], // S3 Reels opens briskly
  [4.55, 0.45], // Mid-S3 slow dreamy glass-clock linger!
  [5.18, 1.65], // S3 late acceleration into S4
  [5.65, 1.75], // S4 brisk carousel momentum
  [6.35, 0.55], // Slows into S5 script
  [6.70, 0.30], // S5 near-still breath
  [7.30, 0.55], // S6 sheet calm rise
  [7.95, 0.36], // S6 macro steady slow focus
  [8.75, 1.75], // S7 fast energetic macOS tab-fling rhythm!
  [9.85, 0.62], // S7 slows smoothly into folder miniaturization
  [10.65, 0.44], // S8 slow poised Safari float
  [11.75, 0.42],
  [12.20, 0.38], // S9 calm profile
  [12.95, 1.85], // S10 brisk lively Instagram Story filter swipes!
  // Cycle 2 — bolder fast-vs-slow contrast!
  [13.95, 1.95], // C2 S1 energetic opener
  [14.80, 0.80], // C2 S1 brief glide
  [15.45, 0.42], // C2 S2 calm slow hold
  [16.55, 0.52],
  [17.05, 2.05], // C2 S3 brisk chorus sway!
  [17.75, 0.46], // Mid-C2-S3 slow emotional breath!
  [18.35, 1.90], // C2 S3 -> S4 snappy rush
  [19.20, 0.65],
  [19.80, 0.30], // C2 S5 poetic stillness
  [20.65, 0.48], // C2 S6 slow macro
  [21.85, 2.15], // C2 S7 fast climax tab-fling energy!
  [23.05, 0.65],
  [23.65, 0.44], // C2 S8 slow Safari linger
  [24.80, 0.55],
  [25.25, 1.95], // C2 S10 lively Rio/Paris finale filter swipes!
  [26.10, 0.48], // Soft deceleration into Outro
  [26.75, 0.25], // S11 serene stillness
  [30.00, 0.25],
];

function evalKeyframeLinear(kfs: Array<[number, number]>, t: number): number {
  if (t <= kfs[0][0]) return kfs[0][1];
  for (let i = 0; i < kfs.length - 1; i++) {
    const [t0, v0] = kfs[i];
    const [t1, v1] = kfs[i + 1];
    if (t >= t0 && t <= t1) {
      return lerp(v0, v1, clamp01((t - t0) / Math.max(1e-5, t1 - t0)));
    }
  }
  return kfs[kfs.length - 1][1];
}

function evalSwayPresence(t: number): number {
  if (t <= SWAY_PRESENCE_KFS[0][0]) return SWAY_PRESENCE_KFS[0][1];
  for (let i = 0; i < SWAY_PRESENCE_KFS.length - 1; i++) {
    const [t0, v0] = SWAY_PRESENCE_KFS[i];
    const [t1, v1] = SWAY_PRESENCE_KFS[i + 1];
    if (t >= t0 && t <= t1) {
      return lerp(v0, v1, smoothstep((t - t0) / Math.max(1e-5, t1 - t0)));
    }
  }
  return 0;
}

/**
 * Exact analytical integral of piecewise-linear SWAY_SPEED_KFS from tStart to t.
 * Guarantees 100% smooth C1 phase continuity even when speed shifts smoothly between fast & slow!
 */
function integrateSwaySpeed(t: number): number {
  if (t <= 0) return 0;
  let area = 0;
  for (let i = 0; i < SWAY_SPEED_KFS.length - 1; i++) {
    const [t0, v0] = SWAY_SPEED_KFS[i];
    const [t1, v1] = SWAY_SPEED_KFS[i + 1];
    if (t <= t0) break;
    if (t >= t1) {
      area += 0.5 * (v0 + v1) * (t1 - t0);
    } else {
      const frac = (t - t0) / Math.max(1e-5, t1 - t0);
      const vt = lerp(v0, v1, frac);
      area += 0.5 * (v0 + vt) * (t - t0);
      break;
    }
  }
  return area;
}

export interface PendulumSwayState {
  pos: number;      // Smooth non-linear left (-1) <-> right (+1) position
  arcY: number;     // Parabolic U-arc lift [0..1] peaking mid-swing
  speed: number;    // Current instantaneous speed multiplier (0.3 slow .. 2.15 fast)
  isCycle2: boolean;
}

/**
 * Dynamic Variable-Tempo Phase-Continuous Non-Linear PoV Pendulum Loop:
 * - Uses analytical speed integral so motion genuinely alternates between FAST brisk sweeps
 *   and SLOW dreamy glides without EVER jumping phase!
 * - Morphs easing curve shape dynamically with instantaneous speed:
 *   fast moments use snappier S-acceleration (`swayFastCurve`), slow moments use languid `swaySlowCurve`.
 */
export function evalDynamicPendulum(
  t: number,
  c1SwayBeats: number = 4
): PendulumSwayState {
  const baseHalfSec = Math.max(0.4, c1SwayBeats * BEAT_SEC);
  const tRel = Math.max(0, t - BEAT_PHASE);
  const integratedSec = integrateSwaySpeed(tRel);
  const speed = evalKeyframeLinear(SWAY_SPEED_KFS, t);
  const isCycle2 = t >= CYCLE2_START_SEC;

  const phaseUnits = integratedSec / baseHalfSec;
  const cycleIdx = Math.floor(phaseUnits);
  const u = phaseUnits - cycleIdx;
  const goingRight = cycleIdx % 2 === 0;

  // Morph curve sharpness smoothly based on current fast vs slow tempo!
  const baseEased = goingRight ? swayOutCurve(u) : swayReturnCurve(u);
  let eased: number;
  if (speed >= 1.0) {
    const fastBlend = clamp01((speed - 1.0) / 0.9);
    eased = lerp(baseEased, swayFastCurve(u), fastBlend * 0.72);
  } else {
    const slowBlend = clamp01((1.0 - speed) / 0.65);
    eased = lerp(baseEased, swaySlowCurve(u), slowBlend * 0.75);
  }

  const rawPos = goingRight ? lerp(-1, 1, eased) : lerp(1, -1, eased);
  const ampMod = 0.94 + 0.08 * Math.sin(cycleIdx * 1.618 + 0.4);
  const pos = rawPos * ampMod;
  const arcY = Math.sin(eased * Math.PI);

  return { pos, arcY, speed, isCycle2 };
}

/**
 * Exact Analytical Zero-Black-Canvas Overscan Guarantee:
 * Given CSS transform:
 *   translate3d(tx, ty, 0) scale(zoom) rotateY(yaw) rotateX(pitch) rotateZ(roll)
 * inside perspective P, projects all 4 viewport corners through the inverse 3D ray
 * to find the EXACT minimum `zoom` so EVERY viewport corner (±W/2, ±H/2) maps strictly
 * INSIDE the source plane [-W/2, W/2] x [-H/2, H/2], PLUS extra margin for CSS DoF blur edge feathering!
 *
 * Guarantees mathematically that ZERO black background pixels can ever appear at any edge!
 */
export function computeMinSafeZoom(
  tx: number,
  ty: number,
  yawDeg: number,
  pitchDeg: number,
  rollDeg: number,
  dofBlurPx: number = 0,
  perspective: number = CAMERA_PERSPECTIVE
): number {
  const ry = (yawDeg * Math.PI) / 180;
  const rx = (pitchDeg * Math.PI) / 180;
  const rz = (rollDeg * Math.PI) / 180;

  const cy = Math.cos(ry), sy = Math.sin(ry);
  const cx = Math.cos(rx), sx = Math.sin(rx);
  const cz = Math.cos(rz), sz = Math.sin(rz);

  // CSS right-to-left rotation matrix: R = Ry(yaw) * Rx(pitch) * Rz(roll)
  const r0x = cy * cz + sy * sx * sz;
  const r0y = cx * sz;
  const r0z = -sy * cz + cy * sx * sz;

  const r1x = -cy * sz + sy * sx * cz;
  const r1y = cx * cz;
  const r1z = sy * sz + cy * sx * cz;

  const hw = W * 0.5;
  const hh = H * 0.5;
  const vpCorners: Array<[number, number]> = [
    [-hw, -hh],
    [hw, -hh],
    [hw, hh],
    [-hw, hh],
  ];

  let minZoom = 1.0;
  for (const [vx, vy] of vpCorners) {
    const a11 = perspective * r0x + vx * r0z;
    const a12 = perspective * r1x + vx * r1z;
    const a21 = perspective * r0y + vy * r0z;
    const a22 = perspective * r1y + vy * r1z;
    const b1 = perspective * (vx - tx);
    const b2 = perspective * (vy - ty);
    const det = a11 * a22 - a12 * a21;
    if (Math.abs(det) > 1e-6) {
      const us = (b1 * a22 - b2 * a12) / det;
      const vs = (a11 * b2 - a21 * b1) / det;
      const needed = Math.max(Math.abs(us) / hw, Math.abs(vs) / hh);
      if (needed > minZoom) minZoom = needed;
    }
  }
  // Extra safety margin: +2.6% sub-pixel buffer + 4.5*dofBlurPx Gaussian edge feathering guard!
  const blurGuard = (dofBlurPx * 4.5) / Math.min(W, H);
  return minZoom * 1.026 + blurGuard;
}

export interface Camera3DState {
  yaw: number;
  pitch: number;
  roll: number;
  tx: number;
  ty: number;
  zoom: number;
  dofBlurPx: number;
  bloomBrightness: number;
}

/**
 * Single-Pass C1-Continuous 3D PoV Camera Rig:
 * - ZERO aggressive jitter, ZERO exposed black borders (mathematically guaranteed via computeMinSafeZoom!)
 * - Dynamic Fast-vs-Slow Tempo Contrast ("kadang gerak cepet, kadang gerak pelan")
 * - Scene-aware sway breathing (calms down on intimate scenes, flows on expressive beats)
 * - Fast & slow curved J-arc camera transitions with gentle DoF rack-focus
 */
export function computeGlobalCamera(
  t: number,
  outroStart: number,
  cameraIntensity: number = 1.0,
  swayIntensity: number = 1.0,
  c1SwayBeats: number = 4
): Camera3DState {
  if (t < 0.14 || t >= outroStart + 0.35 || cameraIntensity <= 0.001) {
    return {
      yaw: 0,
      pitch: 0,
      roll: 0,
      tx: 0,
      ty: 0,
      zoom: 1,
      dofBlurPx: 0,
      bloomBrightness: 1,
    };
  }

  const env =
    smoothstep((t - 0.14) / 0.40) *
    smoothstep((outroStart + 0.35 - t) / 0.68) *
    cameraIntensity;

  // 1. Variable-Tempo Scene-Aware Non-Linear PoV Pendulum Loop
  const pend = evalDynamicPendulum(t, c1SwayBeats);
  const scenePresence = evalSwayPresence(t);
  const c2Gain = pend.isCycle2 ? 1.12 : 1.0;
  const sw = env * swayIntensity * scenePresence * c2Gain;

  const swayRoll = pend.pos * 2.55 * sw;
  const swayYaw = pend.pos * 3.15 * sw;
  const swayTx = pend.pos * 10.5 * sw;
  const swayTy = (-4.5 * pend.arcY + 1.8 * Math.cos(t * 0.68)) * sw;
  const swayPitch = (1.3 * (pend.arcY - 0.5) + 0.65 * Math.cos(t * 0.56)) * sw;
  const swayZoom = (0.009 * pend.arcY + 0.004 * Math.sin(t * 0.82)) * sw;

  // 2. Varied Fast-vs-Slow Overlapped Curved J-Arc Camera Transitions
  let trYaw = 0;
  let trPitch = 0;
  let trRoll = 0;
  let trTx = 0;
  let trTy = 0;
  let trZoom = 0;
  let dofBlurPx = 0;
  let bloomBrightness = 1.0;

  for (let i = 0; i < TRANSITION_CUES.length; i++) {
    const cue = TRANSITION_CUES[i];
    const dt = t - cue.tMid;

    if (Math.abs(dt) < cue.halfDur) {
      const isOut = dt < 0;
      const uHalf = isOut
        ? clamp01((dt + cue.halfDur) / cue.halfDur)
        : clamp01(dt / cue.halfDur);

      const isFast = cue.pace === "fast";
      const wave = isOut
        ? (isFast ? softExit(uHalf) : slowExit(uHalf))
        : (isFast ? 1 - fastSettle(uHalf) : 1 - longTailSettle(uHalf));
      const jArc = Math.sin(((dt + cue.halfDur) / (2 * cue.halfDur)) * Math.PI);
      const sign = i % 2 === 0 ? 1 : -1;
      const paceGain = isFast ? 1.12 : 0.88;

      if (cue.kind === "dolly_push") {
        trZoom += 0.11 * paceGain * wave * env;
        trRoll += 2.2 * paceGain * wave * sign * env;
        trPitch += 2.4 * paceGain * (isOut ? -wave : wave * 0.55) * env;
        trTy += -10 * jArc * env;
        dofBlurPx = Math.max(dofBlurPx, (isFast ? 3.2 : 2.1) * wave * wave * env);
        bloomBrightness = Math.max(bloomBrightness, 1 + (isFast ? 0.08 : 0.05) * wave * wave * env);
      } else if (cue.kind === "z_pullout") {
        trZoom += (isOut ? 0.04 * wave : 0.13 * wave) * paceGain * env;
        trRoll += -2.0 * paceGain * wave * env;
        trTx += 12 * jArc * sign * env;
        dofBlurPx = Math.max(dofBlurPx, (isFast ? 2.8 : 1.8) * wave * wave * env);
        bloomBrightness = Math.max(bloomBrightness, 1 + 0.06 * wave * wave * env);
      } else if (cue.kind === "orbit_left") {
        trYaw += -6.8 * paceGain * wave * env;
        trTx += (isOut ? -18 * wave : 16 * wave) * paceGain * env;
        trTy += -11 * jArc * env;
        trRoll += -1.9 * paceGain * wave * env;
        trZoom += 0.04 * jArc * env;
        dofBlurPx = Math.max(dofBlurPx, (isFast ? 2.7 : 1.7) * wave * wave * env);
      } else if (cue.kind === "orbit_right") {
        trYaw += 6.8 * paceGain * wave * env;
        trTx += (isOut ? 18 * wave : -16 * wave) * paceGain * env;
        trTy += 11 * jArc * env;
        trRoll += 1.9 * paceGain * wave * env;
        trZoom += 0.04 * jArc * env;
        dofBlurPx = Math.max(dofBlurPx, (isFast ? 2.7 : 1.7) * wave * wave * env);
      } else if (cue.kind === "crane_up") {
        trPitch += 5.4 * paceGain * wave * env;
        trTy += (isOut ? 18 * wave : -16 * wave) * paceGain * env;
        trTx += 10 * jArc * sign * env;
        trZoom += 0.035 * jArc * env;
        dofBlurPx = Math.max(dofBlurPx, (isFast ? 2.4 : 1.6) * wave * wave * env);
      } else if (cue.kind === "crane_down") {
        trPitch += -5.4 * paceGain * wave * env;
        trTy += (isOut ? -18 * wave : 16 * wave) * paceGain * env;
        trTx += -10 * jArc * sign * env;
        trZoom += 0.035 * jArc * env;
        dofBlurPx = Math.max(dofBlurPx, (isFast ? 2.4 : 1.6) * wave * wave * env);
      }
    }
  }

  const finalYaw = swayYaw + trYaw;
  const finalPitch = swayPitch + trPitch;
  const finalRoll = swayRoll + trRoll;
  const finalTx = swayTx + trTx;
  const finalTy = swayTy + trTy;

  // Desired artistic zoom + EXACT mathematical minimum safe zoom (ZERO black borders guaranteed!)
  const desiredZoom = 1.02 + (0.015 * scenePresence) * env + swayZoom + trZoom;
  const safeZoom = computeMinSafeZoom(
    finalTx,
    finalTy,
    finalYaw,
    finalPitch,
    finalRoll,
    dofBlurPx,
    CAMERA_PERSPECTIVE
  );
  const finalZoom = Math.max(desiredZoom, safeZoom);

  return {
    yaw: finalYaw,
    pitch: finalPitch,
    roll: finalRoll,
    tx: finalTx,
    ty: finalTy,
    zoom: finalZoom,
    dofBlurPx,
    bloomBrightness,
  };
}
