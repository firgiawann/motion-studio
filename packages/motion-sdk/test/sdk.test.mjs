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
  validateSeamLedger,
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

test("validateSeamLedger passes coherent current and match-cut exemptions", () => {
  const rep = validateSeamLedger({
    fps: 30,
    current: { axis: "x", dir: 1 },
    seams: [
      { id: "s1", cut: 2.0, exit: { axis: "x", dir: 1 }, entry: { axis: "x", dir: 1 } },
      { id: "s2", cut: 4.5, exit: { axis: "x", dir: 1 }, entry: { axis: "x", dir: 1 } },
      { id: "mc", cut: 6.0, type: "match-cut", exit: { axis: "x", dir: 1 }, entry: { axis: "z", dir: -1 } },
    ],
  });
  assert.equal(rep.status, "PASS");
  assert.equal(rep.exit_code, 0);
  assert.equal(rep.seam_count, 3);
  assert.equal(rep.violations.length, 0);
  assert.equal(rep.warnings.length, 0);
});

test("validateSeamLedger flags Z_SCALE_SIGN_MIRROR, MIRRORED_VECTOR, and AXIS_MISMATCH", () => {
  const zMirror = validateSeamLedger({
    fps: 30,
    seams: [{ id: "sz", cut: 3.0, exit: { axis: "z", dir: -1 }, entry: { axis: "z", dir: 1 } }],
  });
  assert.equal(zMirror.status, "FAIL");
  assert.equal(zMirror.exit_code, 1);
  assert.equal(zMirror.violations[0].code, "Z_SCALE_SIGN_MIRROR");

  const xMirror = validateSeamLedger({
    fps: 30,
    seams: [{ id: "sx", cut: 1.5, exit: { axis: "x", dir: 1 }, entry: { axis: "x", dir: -1 } }],
  });
  assert.equal(xMirror.status, "FAIL");
  assert.equal(xMirror.violations[0].code, "MIRRORED_VECTOR");

  const axisMismatch = validateSeamLedger({
    fps: 30,
    seams: [{ id: "sa", cut: 2.0, exit: { axis: "x", dir: 1 }, entry: { axis: "y", dir: 1 } }],
  });
  assert.equal(axisMismatch.status, "FAIL");
  assert.equal(axisMismatch.violations[0].code, "AXIS_MISMATCH");
});

test("validateSeamLedger catches PING_PONG_CURRENT without cause and allows explicit cause", () => {
  const bad = validateSeamLedger({
    fps: 30,
    seams: [
      { id: "s1", cut: 2.0, exit: { axis: "x", dir: 1 }, entry: { axis: "x", dir: 1 } },
      { id: "s2", cut: 4.0, exit: { axis: "x", dir: -1 }, entry: { axis: "x", dir: -1 } },
    ],
  });
  assert.equal(bad.status, "FAIL");
  assert.equal(bad.violations.length, 1);
  assert.equal(bad.violations[0].code, "PING_PONG_CURRENT");

  const ok = validateSeamLedger({
    fps: 30,
    seams: [
      { id: "s1", cut: 2.0, exit: { axis: "x", dir: 1 }, entry: { axis: "x", dir: 1 } },
      {
        id: "s2",
        cut: 4.0,
        cause: "Back button click reverses drawer flow",
        exit: { axis: "x", dir: -1 },
        entry: { axis: "x", dir: -1 },
      },
    ],
  });
  assert.equal(ok.status, "PASS");
  assert.equal(ok.exit_code, 0);
});

test("validateSeamLedger warns on OFF_FRAME_GRID by default and fails with strictGrid", () => {
  const ledger = {
    fps: 30,
    seams: [{ id: "sg", cut: 2.012, exit: { axis: "y", dir: -1 }, entry: { axis: "y", dir: -1 } }],
  };
  const soft = validateSeamLedger(ledger);
  assert.equal(soft.status, "PASS");
  assert.equal(soft.exit_code, 0);
  assert.equal(soft.warnings.length, 1);
  assert.equal(soft.warnings[0].code, "OFF_FRAME_GRID");

  const strict = validateSeamLedger(ledger, { strictGrid: true });
  assert.equal(strict.status, "FAIL");
  assert.equal(strict.exit_code, 1);
  assert.equal(strict.warnings.length, 0);
  assert.equal(strict.violations.length, 1);
  assert.equal(strict.violations[0].code, "OFF_FRAME_GRID");
});

test("validateSeamLedger relaxes PING_PONG_CURRENT in music-amv mode but still flags Z_SCALE_SIGN_MIRROR", () => {
  const alternating = {
    fps: 30,
    creative_mode: "music-amv",
    seams: [
      { id: "b1", cut: 1.0, exit: { axis: "x", dir: -1 }, entry: { axis: "x", dir: -1 } },
      { id: "b2", cut: 2.0, exit: { axis: "x", dir: 1 }, entry: { axis: "x", dir: 1 } },
    ],
  };
  const pass = validateSeamLedger(alternating);
  assert.equal(pass.status, "PASS");
  assert.equal(pass.creative_mode, "music-amv");

  const badZ = {
    fps: 30,
    seams: [{ id: "z_bad", cut: 1.0, exit: { axis: "z", dir: -1 }, entry: { axis: "z", dir: 1 } }],
  };
  const fail = validateSeamLedger(badZ, { creativeMode: "music-amv" });
  assert.equal(fail.status, "FAIL");
  assert.equal(fail.violations[0].code, "Z_SCALE_SIGN_MIRROR");
});
