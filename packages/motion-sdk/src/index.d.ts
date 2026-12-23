export declare const clamp01: (x: number) => number;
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
