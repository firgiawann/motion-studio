/**
 * @motion-studio/sdk — Zero-dependency Curves, C1 Hermite Spline Camera, Velocity Motion Blur,
 * WCAG readableInk, Screen-Space Geometry QA, Camera Overscan, Dynamic Pendulum Sway,
 * and 12 Visual Style Packs for Remotion & Three.js.
 *
 * Includes MIT-licensed C1 zero-overshoot spline, microBob, readableInk, and screen-space
 * geometry QA algorithms adapted from RajaskaJanuardani/motion-craft (MIT), plus clean-room
 * kinetic seam vector ledger doctrine inspired by heygen-com/hyperframes (Apache-2.0).
 */

export const clamp01 = (x) => (x <= 0 ? 0 : x >= 1 ? 1 : x);
export const clamp = (x, lo, hi) => Math.max(lo, Math.min(hi, x));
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
  // After Effects editorial curves (adapted from RajaskaJanuardani/motion-craft, MIT)
  ease_out_expo: [0.16, 1.0, 0.30, 1.0],
  swiss_cut: [0.77, 0.0, 0.175, 1.0],
  heavy_out: [0.19, 1.0, 0.22, 1.0],
  heavy_in: [0.95, 0.05, 0.795, 0.035],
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

/**
 * C1 Cubic Hermite Spline Camera with Zero-Overshoot Flat Holds.
 * Waypoint tuple: [frame, scale, tx, ty, rotDeg?]
 * Tangents automatically clamp to 0 whenever adjacent keyframes share a value,
 * guaranteeing rock-steady holds with zero wobble or overshoot.
 * Adapted from RajaskaJanuardani/motion-craft (MIT).
 */
export function splineAt(frame, keyframes) {
  if (!keyframes || keyframes.length === 0) {
    return { scale: 1, tx: 0, ty: 0, rot: 0 };
  }
  const norm = (kf) => [kf[0], kf[1], kf[2], kf[3], kf[4] ?? 0];
  if (keyframes.length === 1 || frame <= keyframes[0][0]) {
    const [, scale, tx, ty, rot] = norm(keyframes[0]);
    return { scale, tx, ty, rot };
  }
  const last = norm(keyframes[keyframes.length - 1]);
  if (frame >= last[0]) {
    return { scale: last[1], tx: last[2], ty: last[3], rot: last[4] };
  }

  let idx = 0;
  for (let i = 0; i < keyframes.length - 1; i++) {
    if (frame >= keyframes[i][0] && frame <= keyframes[i + 1][0]) {
      idx = i;
      break;
    }
  }

  const p0 = norm(keyframes[Math.max(0, idx - 1)]);
  const p1 = norm(keyframes[idx]);
  const p2 = norm(keyframes[idx + 1]);
  const p3 = norm(keyframes[Math.min(keyframes.length - 1, idx + 2)]);

  const dt = Math.max(1e-6, p2[0] - p1[0]);
  const u = clamp01((frame - p1[0]) / dt);
  const u2 = u * u;
  const u3 = u2 * u;

  const h00 = 2 * u3 - 3 * u2 + 1;
  const h10 = u3 - 2 * u2 + u;
  const h01 = -2 * u3 + 3 * u2;
  const h11 = u3 - u2;

  const interpChannel = (ch) => {
    const v0 = p0[ch];
    const v1 = p1[ch];
    const v2 = p2[ch];
    const v3 = p3[ch];
    if (Math.abs(v2 - v1) < 1e-6) return v1;

    const dPrev = v1 - v0;
    const dCurr = v2 - v1;
    const dNext = v3 - v2;

    const m1 =
      idx === 0 || Math.abs(dPrev) < 1e-6 || dPrev * dCurr <= 0
        ? 0
        : 0.5 * (dPrev + dCurr);
    const m2 =
      idx + 1 === keyframes.length - 1 || Math.abs(dNext) < 1e-6 || dCurr * dNext <= 0
        ? 0
        : 0.5 * (dCurr + dNext);

    return h00 * v1 + h10 * m1 + h01 * v2 + h11 * m2;
  };

  return {
    scale: interpChannel(1),
    tx: interpChannel(2),
    ty: interpChannel(3),
    rot: interpChannel(4),
  };
}

/**
 * Velocity-Driven Motion Blur helper paired with splineAt.
 * Keeps blurPx = 0 during reading holds (< 18 px/f) and caps at maxBlurPx (3.8px) on fast whips.
 */
export function splineVelocityAt(frame, keyframes, { thresholdPx = 18, maxBlurPx = 3.8 } = {}) {
  const prev = splineAt(frame - 0.5, keyframes);
  const next = splineAt(frame + 0.5, keyframes);
  const vx = next.tx - prev.tx;
  const vy = next.ty - prev.ty;
  const vScale = next.scale - prev.scale;
  const speedPx = Math.hypot(vx, vy) + Math.abs(vScale) * 520;
  const blurPx =
    speedPx < thresholdPx ? 0 : Math.min(maxBlurPx, (speedPx - thresholdPx) * 0.048);
  return {
    vx: Number(vx.toFixed(4)),
    vy: Number(vy.toFixed(4)),
    vScale: Number(vScale.toFixed(5)),
    speedPx: Number(speedPx.toFixed(3)),
    blurPx: Number(blurPx.toFixed(3)),
  };
}

/**
 * Phase-shifted subtle breathing hold micro-motion (Living Hold helper).
 */
export function microBob(frame, elementIndex = 0, amplitudePx = 3.5, speed = 0.22) {
  const phase = elementIndex * 1.85;
  const dy = Math.sin(frame * speed + phase) * amplitudePx;
  const rotDeg = Math.cos(frame * (speed * 0.8) + phase) * (amplitudePx * 0.25);
  return { dy, rotDeg };
}

/**
 * Generates safe-zone-clamped zoom-follow typing camera waypoints with 3-frame anticipation pullback.
 */
export function buildTypingCameraSpline({
  typeStartFrame,
  typeEndFrame,
  targetX,
  targetY,
  typingSpanWidth = 280,
  zoomScale = 1.62,
  viewportWidth = 1920,
  viewportHeight = 1080,
  anticipation = true,
}) {
  const centerX = viewportWidth / 2;
  const centerY = viewportHeight * 0.46;
  const maxPanX = viewportWidth * (zoomScale - 1) * 0.85;
  const maxPanY = viewportHeight * (zoomScale - 1) * 0.85;

  const startTx = clamp(centerX - targetX * zoomScale, -maxPanX, maxPanX * 0.25);
  const endTx = clamp(centerX - (targetX + typingSpanWidth) * zoomScale, -maxPanX, maxPanX * 0.25);
  const focusTy = clamp(centerY - targetY * zoomScale, -maxPanY, maxPanY * 0.35);

  const preStart = Math.max(0, typeStartFrame - 15);
  const anticFrame = Math.max(0, typeStartFrame - 11);
  const pts = [
    [0, 1.0, 0, 0, 0],
    [preStart, 1.0, 0, 0, 0],
  ];
  if (anticipation && typeStartFrame >= 14) {
    pts.push([anticFrame, 0.982, 14, 8, 0]);
  }
  pts.push(
    [typeStartFrame, zoomScale, startTx, focusTy, 0],
    [Math.round((typeStartFrame + typeEndFrame) / 2), zoomScale, (startTx + endTx) / 2, focusTy, 0],
    [typeEndFrame, zoomScale, endTx, focusTy, 0],
    [typeEndFrame + 8, zoomScale, endTx, focusTy, 0],
    [typeEndFrame + 24, 1.0, 0, 0, 0]
  );
  return pts;
}

function _hexToRgb(hex) {
  const raw = String(hex).replace("#", "").trim();
  const full = raw.length === 3 ? raw.split("").map((c) => c + c).join("") : raw;
  const n = parseInt(full, 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

function _relativeLuminance(hex) {
  const [r, g, b] = _hexToRgb(hex).map((v) => {
    const s = v / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contrastRatio(hexA, hexB) {
  const l1 = _relativeLuminance(hexA);
  const l2 = _relativeLuminance(hexB);
  const [hi, lo] = l1 >= l2 ? [l1, l2] : [l2, l1];
  return (hi + 0.05) / (lo + 0.05);
}

/**
 * WCAG 4.5:1 automatic foreground ink solver.
 * Returns preferredHex when contrast >= minRatio, else chooses #000000 or #FFFFFF.
 * Adapted from RajaskaJanuardani/motion-craft (MIT).
 */
export function readableInk(surfaceHex, preferredHex = null, minRatio = 4.5) {
  if (preferredHex && contrastRatio(surfaceHex, preferredHex) >= minRatio) {
    return preferredHex;
  }
  const cDark = contrastRatio(surfaceHex, "#000000");
  const cLight = contrastRatio(surfaceHex, "#FFFFFF");
  return cDark >= cLight ? "#000000" : "#FFFFFF";
}

/**
 * Screen-space geometry & subtitle-overlap QA validator.
 * Checks viewport clipping and subtitleRect overlap for measured screen-space object rects.
 * Adapted from RajaskaJanuardani/motion-craft (MIT).
 */
export function inspectGeometry(data, { requireComplete = false } = {}) {
  const vp = data?.viewport || { width: 1080, height: 1920 };
  const sub = data?.subtitleRect || null;
  const objects = Array.isArray(data?.objects) ? data.objects : [];
  const required = Array.isArray(data?.required) ? data.required : [];
  const violations = [];

  for (const obj of objects) {
    const id = obj.id || "unnamed";
    const { x = 0, y = 0, w = 0, h = 0 } = obj;
    if (x < 0 || y < 0 || x + w > vp.width || y + h > vp.height) {
      violations.push({ id, type: "OUT_OF_VIEWPORT", rect: { x, y, w, h } });
    }
    if (sub) {
      const overlaps =
        x < sub.x + sub.w && x + w > sub.x && y < sub.y + sub.h && y + h > sub.y;
      if (overlaps) {
        violations.push({ id, type: "OVERLAPS_SUBTITLE", rect: { x, y, w, h } });
      }
    }
  }

  const presentIds = new Set(objects.map((o) => o.id));
  const missingRequired = required.filter((id) => !presentIds.has(id));
  const hasCompleteCoverage = missingRequired.length === 0;
  let status = "PASS";
  if (violations.length > 0) status = "FAIL";
  else if (!hasCompleteCoverage) status = requireComplete ? "FAIL" : "PARTIAL";

  return { status, violations, missingRequired, hasCompleteCoverage };
}

const FRAME_GRID_TOLERANCE_SEC = 0.002;

function _normAxis(axis) {
  if (axis == null) return null;
  const a = String(axis).trim().toLowerCase();
  return a || null;
}

function _normDir(dir) {
  if (dir == null || typeof dir === "boolean") return null;
  const n = Number(dir);
  if (!Number.isFinite(n)) return null;
  return n < 0 ? -1 : n > 0 ? 1 : 0;
}

/**
 * Static Vector Ledger Validator for kinetic seam continuity.
 * Clean-room implementation inspired by heygen-com/hyperframes (Apache-2.0).
 *
 * Validates every non-`match-cut` seam for:
 * - AXIS_MISMATCH: exit.axis !== entry.axis
 * - MIRRORED_VECTOR / Z_SCALE_SIGN_MIRROR: exit.dir !== entry.dir on the same axis
 * - PING_PONG_CURRENT: consecutive non-match-cut seams on same axis with opposite dir and no cause
 * - OFF_FRAME_GRID: cut deviates from nearest 1/fps frame by > 0.002s (warning, or violation when strictGrid=true)
 */
export function validateSeamLedger(ledger, { strictGrid = false, creativeMode } = {}) {
  const fpsRaw = ledger?.fps;
  const fpsNum = typeof fpsRaw === "boolean" ? NaN : Number(fpsRaw);
  const fps = Number.isFinite(fpsNum) && fpsNum > 0 ? fpsNum : 30;
  const rawMode = creativeMode ?? ledger?.creative_mode ?? ledger?.mode;
  const mode = typeof rawMode === "string" && rawMode.trim() ? rawMode.trim().toLowerCase() : "product-explainer";
  const allowPingPong = mode === "music-amv";
  const seams = Array.isArray(ledger?.seams) ? ledger.seams : [];

  const violations = [];
  const warnings = [];
  let prevFlow = null;

  for (let i = 0; i < seams.length; i++) {
    const seam = seams[i] || {};
    const id = String(seam.id ?? `seam_${i + 1}`);
    const seamType = String(seam.type ?? "seam").trim().toLowerCase();
    if (seamType === "match-cut") {
      continue;
    }

    const cutRaw = seam.cut;
    const hasCut =
      cutRaw !== undefined &&
      cutRaw !== null &&
      typeof cutRaw !== "boolean" &&
      Number.isFinite(Number(cutRaw));
    const cut = hasCut ? Number(cutRaw) : null;

    if (hasCut) {
      const nearestFrame = Math.round(cut * fps);
      const nearestSec = nearestFrame / fps;
      const deltaSec = Math.abs(cut - nearestSec);
      if (deltaSec > FRAME_GRID_TOLERANCE_SEC + 1e-9) {
        const issue = {
          id,
          cut,
          code: "OFF_FRAME_GRID",
          delta_sec: Number(deltaSec.toFixed(6)),
          nearest_frame: nearestFrame,
          nearest_sec: Number(nearestSec.toFixed(6)),
          message: `Seam '${id}' cut=${cut}s deviates from nearest ${fps}fps frame (${nearestFrame} @ ${nearestSec.toFixed(4)}s) by ${(deltaSec * 1000).toFixed(2)}ms (> 2ms).`,
        };
        if (strictGrid) violations.push(issue);
        else warnings.push(issue);
      }
    }

    const exitVec = seam.exit && typeof seam.exit === "object" ? seam.exit : null;
    const entryVec = seam.entry && typeof seam.entry === "object" ? seam.entry : null;
    const exitAxis = exitVec ? _normAxis(exitVec.axis) : null;
    const exitDir = exitVec ? _normDir(exitVec.dir) : null;
    const entryAxis = entryVec ? _normAxis(entryVec.axis) : null;
    const entryDir = entryVec ? _normDir(entryVec.dir) : null;

    let seamCoherent = false;
    let flowAxis = null;
    let flowDir = null;

    if (exitAxis && entryAxis && exitDir !== null && entryDir !== null) {
      if (exitAxis !== entryAxis) {
        violations.push({
          id,
          cut,
          code: "AXIS_MISMATCH",
          exit: { axis: exitAxis, dir: exitDir },
          entry: { axis: entryAxis, dir: entryDir },
          message: `Seam '${id}' changes axis across cut (${exitAxis} -> ${entryAxis}) without match-cut.`,
        });
        flowAxis = entryAxis;
        flowDir = entryDir;
      } else if (exitDir !== entryDir) {
        const code = exitAxis === "z" ? "Z_SCALE_SIGN_MIRROR" : "MIRRORED_VECTOR";
        violations.push({
          id,
          cut,
          code,
          exit: { axis: exitAxis, dir: exitDir },
          entry: { axis: entryAxis, dir: entryDir },
          message:
            exitAxis === "z"
              ? `Seam '${id}' mirrors Z-scale sign across cut (${exitDir} -> ${entryDir}; shrink->grow or grow->shrink mirror).`
              : `Seam '${id}' mirrors vector direction on '${exitAxis}' axis across cut (${exitDir} -> ${entryDir}).`,
        });
        flowAxis = entryAxis;
        flowDir = entryDir;
      } else {
        seamCoherent = true;
        flowAxis = exitAxis;
        flowDir = exitDir;
      }
    } else if (entryAxis && entryDir !== null) {
      seamCoherent = true;
      flowAxis = entryAxis;
      flowDir = entryDir;
    } else if (exitAxis && exitDir !== null) {
      seamCoherent = true;
      flowAxis = exitAxis;
      flowDir = exitDir;
    }

    const cause = typeof seam.cause === "string" ? seam.cause.trim() : "";
    if (
      !allowPingPong &&
      seamCoherent &&
      prevFlow &&
      flowAxis &&
      flowDir !== null &&
      prevFlow.axis === flowAxis &&
      prevFlow.dir !== 0 &&
      flowDir !== 0 &&
      prevFlow.dir !== flowDir &&
      !cause
    ) {
      violations.push({
        id,
        cut,
        code: "PING_PONG_CURRENT",
        axis: flowAxis,
        previous_id: prevFlow.id,
        previous_dir: prevFlow.dir,
        dir: flowDir,
        message: `Seam '${id}' reverses '${flowAxis}' current from previous seam '${prevFlow.id}' (${prevFlow.dir} -> ${flowDir}) without an explicit cause.`,
      });
    }

    if (flowAxis && flowDir !== null) {
      prevFlow = { id, axis: flowAxis, dir: flowDir };
    }
  }

  const status = violations.length === 0 ? "PASS" : "FAIL";
  const exit_code = status === "PASS" ? 0 : 1;

  return {
    status,
    exit_code,
    fps,
    strict_grid: Boolean(strictGrid),
    creative_mode: mode,
    seam_count: seams.length,
    violations,
    warnings,
  };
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
  "apple-keynote-cinema": { canvas: "#000000", surface: "#161617", ink: "#F5F5F7", accent: "#2997FF" },
  "swiss-international": { canvas: "#F4F3EE", ink: "#111111", red: "#E10600", rule: "#1A1A1A" },
  "terminal-cli": { canvas: "#0D1117", surface: "#161B22", ink: "#E6EDF3", accent: "#3FB950" },
  "risograph-zine": { canvas: "#F7F0E4", ink: "#1E1B4B", fluorescent: "#FF4D6D", teal: "#00A896" },
  "blueprint-technical": { canvas: "#0A2342", grid: "#1D4E89", ink: "#F0F7FF", cyan: "#38BDF8" },
});
