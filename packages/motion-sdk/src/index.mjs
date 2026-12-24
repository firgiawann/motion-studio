/**
 * @motion-studio/sdk — Zero-dependency Curves, Camera Overscan, Dynamic Pendulum Sway,
 * Kinetic Typography Chunker, and 7 Style Packs for Remotion & Three.js.
 */

export const clamp01 = (x) => (x <= 0 ? 0 : x >= 1 ? 1 : x);
export const lerp = (a, b, t) => a + (b - a) * t;
export const smoothstep = (u) => {
  const c = clamp01(u);
  return c * c * (3 - 2 * c);
};

export function cubicBezier(x1, y1, x2, y2) {
  const ax = 3 * x1 - 3 * x2 + 1;
  const bx = 3 * x2 - 6 * x1;
  const cx = 3 * x1;
  const ay = 3 * y1 - 3 * y2 + 1;
  const by = 3 * y2 - 6 * y1;
  const cy = 3 * y1;
  const sampleX = (t) => ((ax * t + bx) * t + cx) * t;
  const sampleY = (t) => ((ay * t + by) * t + cy) * t;
  const sampleDx = (t) => (3 * ax * t + 2 * bx) * t + cx;

  return (u) => {
    if (u <= 0) return 0;
    if (u >= 1) return 1;
    let t = u;
    for (let i = 0; i < 8; i++) {
      const err = sampleX(t) - u;
      if (Math.abs(err) < 1e-6) return sampleY(t);
      const dx = sampleDx(t);
      if (Math.abs(dx) < 1e-6) break;
      t = clamp01(t - err / dx);
    }
    let lo = 0;
    let hi = 1;
    t = u;
    for (let i = 0; i < 18; i++) {
      const x = sampleX(t);
      if (Math.abs(x - u) < 1e-6) break;
      if (x < u) lo = t;
      else hi = t;
      t = 0.5 * (lo + hi);
    }
    return sampleY(t);
  };
}

export const CURVE_BEZIER_PARAMS = Object.freeze({
  linear: [0.0, 0.0, 1.0, 1.0],
  smooth_bell: [0.42, 0.0, 0.22, 1.0],
  balanced_flow: [0.45, 0.0, 0.30, 1.0],
  silky_out: [0.22, 0.0, 0.12, 1.0],
  soft_entry: [0.12, 0.45, 0.18, 1.0],
  soft_exit: [0.68, 0.0, 0.42, 1.0],
  slow_exit: [0.54, 0.0, 0.32, 1.0],
  cont_drift: [0.35, 0.05, 0.35, 0.95],
  apple_settle: [0.22, 0.88, 0.24, 1.02],
  app_switch: [0.32, 0.72, 0.0, 1.0],
  sway_out: [0.56, 0.0, 0.20, 1.0],
  sway_return: [0.44, 0.0, 0.16, 1.0],
  sway_fast: [0.68, 0.0, 0.14, 1.0],
  sway_slow: [0.36, 0.0, 0.28, 1.0],
  long_tail_settle: [0.14, 0.92, 0.18, 1.0],
  fast_settle: [0.16, 0.97, 0.18, 1.0],
  stack_exit: [0.56, 0.0, 0.18, 1.0],
  stack_up1: [0.42, -0.04, 0.20, 1.06],
  stack_up2: [0.44, 0.0, 0.22, 1.07],
  am_main: [0.42, 0.0, 0.0, 1.0],
  am_entry: [0.0, 0.0, 0.0, 1.0],
  am_exit: [0.89, 0.0, 0.32, 1.0],
  am_ui: [0.34, 0.0, 0.0, 1.0],
  am_card_fan: [0.93, 0.0, 0.05, 1.0],
  am_hollowbox_turn: [0.80, 0.0, 0.18, 1.0],
  am_page_curl: [0.57, 0.0, 0.0, 1.0],
});

export const curves = Object.fromEntries(
  Object.entries(CURVE_BEZIER_PARAMS).map(([k, p]) => [k, cubicBezier(...p)])
);

export function speedGraphToCubicBezier(outInfluence = 80, inInfluence = 80, outSpeed = 0, inSpeed = 0) {
  const x1 = clamp01(outInfluence / 200);
  const x2 = clamp01(1 - inInfluence / 200);
  const y1 = Math.max(-0.8, Math.min(1.8, x1 * outSpeed));
  const y2 = Math.max(-0.8, Math.min(1.8, 1 - (1 - x2) * inSpeed));
  return [Number(x1.toFixed(4)), Number(y1.toFixed(4)), Number(x2.toFixed(4)), Number(y2.toFixed(4))];
}

export function quadArc(x0, y0, xc, yc, x1, y1, u) {
  const m = 1 - u;
  return [m * m * x0 + 2 * m * u * xc + u * u * x1, m * m * y0 + 2 * m * u * yc + u * u * y1];
}

export function integratePiecewiseLinear(kfs, t) {
  if (!kfs.length || t <= kfs[0][0]) return 0;
  let area = 0;
  for (let i = 0; i < kfs.length - 1; i++) {
    const [t0, v0] = kfs[i];
    const [t1, v1] = kfs[i + 1];
    if (t <= t0) break;
    if (t >= t1) {
      area += 0.5 * (v0 + v1) * (t1 - t0);
    } else {
      const dt = t - t0;
      const vt = lerp(v0, v1, dt / Math.max(1e-6, t1 - t0));
      area += 0.5 * (v0 + vt) * dt;
      return area;
    }
  }
  const [lt, lv] = kfs[kfs.length - 1];
  if (t > lt) area += lv * (t - lt);
  return area;
}

export function computeMinSafeZoom({
  width = 1080,
  height = 1920,
  tx = 0,
  ty = 0,
  rollDeg = 0,
  yawDeg = 0,
  pitchDeg = 0,
  perspective = 1180,
  dofBlurPx = 0,
  margin = 0.026,
} = {}) {
  const hw = width * 0.5;
  const hh = height * 0.5;
  const p = Math.max(100, perspective);
  const rz = (rollDeg * Math.PI) / 180;
  const ry = (yawDeg * Math.PI) / 180;
  const rx = (pitchDeg * Math.PI) / 180;
  const [cz, sz] = [Math.cos(rz), Math.sin(rz)];
  const [cy, sy] = [Math.cos(ry), Math.sin(ry)];
  const [cx, sx] = [Math.cos(rx), Math.sin(rx)];

  const r00 = cy * cz + sy * sx * sz;
  const r01 = -cy * sz + sy * sx * cz;
  const r10 = cx * sz;
  const r11 = cx * cz;
  const r20 = -sy * cz + cy * sx * sz;
  const r21 = sy * sz + cy * sx * cz;

  let minZoom = 1.0;
  for (const sxSign of [-1, 1]) {
    for (const sySign of [-1, 1]) {
      const vx = sxSign * hw - tx;
      const vy = sySign * hh - ty;
      const a11 = p * r00 + vx * r20;
      const a12 = p * r01 + vx * r21;
      const a21 = p * r10 + vy * r20;
      const a22 = p * r11 + vy * r21;
      const det = a11 * a22 - a12 * a21;
      if (Math.abs(det) < 1e-6) continue;
      const u = (vx * p * a22 - vy * p * a12) / det;
      const v = (a11 * vy * p - a21 * vx * p) / det;
      minZoom = Math.max(minZoom, Math.abs(u) / Math.max(1, hw), Math.abs(v) / Math.max(1, hh));
    }
  }
  const blurGuard = (4.5 * Math.max(0, dofBlurPx)) / Math.max(1, Math.min(width, height));
  return Number((minZoom * (1 + margin) + blurGuard).toFixed(5));
}

export const STYLE_PACKS = Object.freeze({
  "whatsapp-neopop": { canvas: "#FCF4EC", brand: "#2CD464", ink: "#1A1A1A", stroke: "#0A0A0A" },
  "editorial-scrapbook": { canvas: "#FCF7F4", accent: "#1A78E9", ink: "#141414", folder: "#FABB13" },
  "velocity-am-beat": { canvas: "#090A0F", accent: "#38BDF8", flash: "#FFFFFF", crimson: "#F43F5E" },
  "saas-product-launch": { canvas: "#0B0F19", accent: "#6366F1", mint: "#10B981", ink: "#F9FAFB" },
  "vox-documentary": { canvas: "#F5F2EB", highlight: "#FACC15", red: "#DC2626", ink: "#1C1917" },
  "viral-creator-captions": { caption: "#FFFFFF", shadow: "#000000", highlight: "#2CD464" },
  "brutalist-y2k-poster": { canvas: "#ECEAE4", ink: "#0A0A0A", lime: "#CCFF00", cobalt: "#1D4ED8" },
});
