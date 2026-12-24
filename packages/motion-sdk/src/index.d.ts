export declare const clamp01: (x: number) => number;
export declare const clamp: (x: number, lo: number, hi: number) => number;
export declare const lerp: (a: number, b: number, t: number) => number;
export declare const smoothstep: (u: number) => number;
export declare function cubicBezier(x1: number, y1: number, x2: number, y2: number): (u: number) => number;
export declare const CURVE_BEZIER_PARAMS: Readonly<Record<string, readonly [number, number, number, number]>>;
export declare const curves: Readonly<Record<string, (u: number) => number>>;
export declare function speedGraphToCubicBezier(
  outInfluence?: number,
  inInfluence?: number,
  outSpeed?: number,
  inSpeed?: number
): [number, number, number, number];
export declare function quadArc(
  x0: number, y0: number, xc: number, yc: number, x1: number, y1: number, u: number
): [number, number];
export declare function integratePiecewiseLinear(kfs: ReadonlyArray<readonly [number, number]>, t: number): number;

export type SplineKeyframe =
  | readonly [number, number, number, number]
  | readonly [number, number, number, number, number];

export interface SplinePose {
  scale: number;
  tx: number;
  ty: number;
  rot: number;
}

export interface SplineVelocity {
  vx: number;
  vy: number;
  vScale: number;
  speedPx: number;
  blurPx: number;
}

export declare function splineAt(frame: number, keyframes: ReadonlyArray<SplineKeyframe>): SplinePose;
export declare function splineVelocityAt(
  frame: number,
  keyframes: ReadonlyArray<SplineKeyframe>,
  opts?: { thresholdPx?: number; maxBlurPx?: number }
): SplineVelocity;
export declare function microBob(
  frame: number,
  elementIndex?: number,
  amplitudePx?: number,
  speed?: number
): { dy: number; rotDeg: number };

export interface TypingCameraOptions {
  typeStartFrame: number;
  typeEndFrame: number;
  targetX: number;
  targetY: number;
  typingSpanWidth?: number;
  zoomScale?: number;
  viewportWidth?: number;
  viewportHeight?: number;
  anticipation?: boolean;
}
export declare function buildTypingCameraSpline(opts: TypingCameraOptions): Array<[number, number, number, number, number]>;

export declare function contrastRatio(hexA: string, hexB: string): number;
export declare function readableInk(surfaceHex: string, preferredHex?: string | null, minRatio?: number): string;

export interface Rect {
  x: number;
  y: number;
  w: number;
  h: number;
}
export interface GeometryInput {
  viewport?: { width: number; height: number };
  subtitleRect?: Rect | null;
  objects?: Array<Rect & { id: string }>;
  required?: string[];
}
export interface GeometryReport {
  status: "PASS" | "FAIL" | "PARTIAL";
  violations: Array<{ id: string; type: "OUT_OF_VIEWPORT" | "OVERLAPS_SUBTITLE"; rect: Rect }>;
  missingRequired: string[];
  hasCompleteCoverage: boolean;
}
export declare function inspectGeometry(
  data: GeometryInput,
  opts?: { requireComplete?: boolean }
): GeometryReport;

export interface OverscanOptions {
  width?: number;
  height?: number;
  tx?: number;
  ty?: number;
  rollDeg?: number;
  yawDeg?: number;
  pitchDeg?: number;
  perspective?: number;
  dofBlurPx?: number;
  margin?: number;
}
export declare function computeMinSafeZoom(opts?: OverscanOptions): number;
export declare const STYLE_PACKS: Readonly<Record<string, Readonly<Record<string, string>>>>;
