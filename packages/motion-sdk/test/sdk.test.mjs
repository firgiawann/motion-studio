import test from "node:test";
import assert from "node:assert/strict";
import {
  curves,
  speedGraphToCubicBezier,
  computeMinSafeZoom,
  integratePiecewiseLinear,
  STYLE_PACKS,
} from "../src/index.mjs";

test("all calibrated bezier presets evaluate cleanly at boundaries and midpoint", () => {
  for (const [name, fn] of Object.entries(curves)) {
    assert.equal(fn(0), 0, `${name}(0) should be 0`);
    assert.equal(fn(1), 1, `${name}(1) should be 1`);
    const mid = fn(0.5);
    assert.ok(Number.isFinite(mid), `${name}(0.5) must be finite`);
  }
});

test("speedGraphToCubicBezier maps influence/200 accurately", () => {
  const [x1, y1, x2, y2] = speedGraphToCubicBezier(80, 60, 0, 0);
  assert.equal(x1, 0.4);
  assert.equal(y1, 0);
  assert.equal(x2, 0.7);
  assert.equal(y2, 1);
});

test("computeMinSafeZoom guarantees overscan > 1.0 under tilt and translation", () => {
  const zBase = computeMinSafeZoom({ width: 1080, height: 1920 });
  const zTilt = computeMinSafeZoom({ width: 1080, height: 1920, tx: 30, rollDeg: 4.5, yawDeg: 5.0, dofBlurPx: 3.0 });
  assert.ok(zBase >= 1.025);
  assert.ok(zTilt > zBase);
});

test("integratePiecewiseLinear is exact for linear ramps", () => {
  const area = integratePiecewiseLinear([[0, 0], [2, 2]], 2);
  assert.ok(Math.abs(area - 2.0) < 1e-6);
});

test("all 7 style packs are exported", () => {
  assert.equal(Object.keys(STYLE_PACKS).length, 7);
});
