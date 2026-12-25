import test from "node:test";
import assert from "node:assert/strict";
import {
  curves,
  speedGraphToCubicBezier,
  computeMinSafeZoom,
  integratePiecewiseLinear,
  splineAt,
  splineVelocityAt,
  microBob,
  buildTypingCameraSpline,
  contrastRatio,
  readableInk,
  inspectGeometry,
  STYLE_PACKS,
} from "../src/index.mjs";

test("all calibrated bezier presets evaluate cleanly at boundaries and midpoint", () => {
  for (const [name, fn] of Object.entries(curves)) {
    assert.equal(fn(0), 0, `${name}(0) should be 0`);
    assert.equal(fn(1), 1, `${name}(1) should be 1`);
    const mid = fn(0.5);
    assert.ok(Number.isFinite(mid), `${name}(0.5) must be finite`);
  }
  assert.ok("ease_out_expo" in curves);
  assert.ok("swiss_cut" in curves);
  assert.ok("heavy_out" in curves);
  assert.ok("heavy_in" in curves);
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

test("splineAt preserves zero-overshoot flat holds and smooth motion blur", () => {
  const kfs = [
    [0, 1.0, 0, 0, 0],
    [20, 1.5, -240, -120, 0],
    [50, 1.5, -240, -120, 0],
    [70, 1.0, 0, 0, 0],
  ];
  for (let f = 20; f <= 50; f += 5) {
    const pose = splineAt(f, kfs);
    assert.equal(pose.scale, 1.5);
    assert.equal(pose.tx, -240);
    assert.equal(pose.ty, -120);
  }
  const holdVel = splineVelocityAt(35, kfs);
  const whipVel = splineVelocityAt(10, kfs);
  assert.equal(holdVel.blurPx, 0);
  assert.ok(whipVel.speedPx > 18);
  assert.ok(whipVel.blurPx > 0 && whipVel.blurPx <= 3.8);
});

test("microBob and buildTypingCameraSpline return finite poses", () => {
  const b0 = microBob(12, 0);
  const b1 = microBob(12, 1);
  assert.notEqual(b0.dy, b1.dy);
  const pts = buildTypingCameraSpline({ typeStartFrame: 20, typeEndFrame: 60, targetX: 600, targetY: 420 });
  assert.ok(pts.length >= 7);
});

test("readableInk guarantees WCAG >= 4.5 contrast", () => {
  assert.equal(readableInk("#0D1117", "#E6EDF3"), "#E6EDF3");
  assert.equal(readableInk("#FFFFFF", "#EAEAEA"), "#000000");
  assert.equal(readableInk("#111111", "#222222"), "#FFFFFF");
  assert.ok(contrastRatio("#000000", "#FFFFFF") >= 20.9);
});

test("inspectGeometry catches viewport clipping and subtitle overlap", () => {
  const ok = inspectGeometry({
    viewport: { width: 1080, height: 1920 },
    subtitleRect: { x: 80, y: 1620, w: 920, h: 140 },
    objects: [{ id: "hero", x: 100, y: 300, w: 880, h: 600 }],
    required: ["hero"],
  });
  assert.equal(ok.status, "PASS");

  const bad = inspectGeometry({
    viewport: { width: 1080, height: 1920 },
    subtitleRect: { x: 80, y: 1620, w: 920, h: 140 },
    objects: [
      { id: "clip", x: -20, y: 100, w: 200, h: 200 },
      { id: "sub_hit", x: 120, y: 1580, w: 400, h: 120 },
    ],
  });
  assert.equal(bad.status, "FAIL");
  assert.equal(bad.violations.length, 2);
});

test("all 12 style packs are exported", () => {
  assert.equal(Object.keys(STYLE_PACKS).length, 12);
});

test("pure-JS @motion-studio/sdk/audio synthesizes Foley SFX and valid RIFF WAV", async () => {
  const { SFX_KINDS, synthesizeSfx, encodeWavMono } = await import("../src/audio.mjs");
  assert.ok(SFX_KINDS.length >= 17);
  const samples = synthesizeSfx("ink_stamp");
  assert.ok(samples instanceof Float32Array);
  assert.ok(samples.length > 1000);
  const wav = encodeWavMono(samples);
  assert.equal(String.fromCharCode(...wav.slice(0, 4)), "RIFF");
  assert.equal(String.fromCharCode(...wav.slice(8, 12)), "WAVE");
  assert.equal(wav.length, 44 + samples.length * 2);
});
