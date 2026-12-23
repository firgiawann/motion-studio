const {
  KineScene,
  fx,
  curves,
  createExpandingPill,
  coupleTrailToCamera,
  applyTriad3D,
} = require("./kine_sdk");

/**
 * KINE Engine v10.2.0 — JavaScript Mode (-javascript) Showcase
 * Demonstrates full Multi-Null Overlapping Camera, Horizon Lock,
 * Modular Expanding Pill UI, Triad 3D, Master-Slave Trail Coupling,
 * and 5-Layer Optical Stack in pure JavaScript (CommonJS or ESM).
 */
const scene = new KineScene({
  size: [640, 360],
  fps: 30,
  dur: "3.0s",
  bg: "#0b1120",
});

scene.scene("js_block_01", { dur: "3.0s", at: "0.0s" }, (s) => {
  const cam = s.useCamera3D({ pos: [0, 0, 1100], fov: 45 });
  cam
    .addPan([0.0, 1.4], { dx: 110, dy: -16 }, curves.amMain)
    .addZoom([0.6, 2.0], 1.16, curves.amMain)
    .addRot([0.6, 1.4], -2.8, curves.amMain)
    .addRot([1.4, 2.2], 2.8, curves.amMain) // Horizon Lock = 0.0 deg
    .addPan([1.3, 2.8], { dx: -110, dy: 16 }, curves.amMain);

  const audit = cam.audit(0.65);
  if (!audit.passed) {
    throw new Error(`JS Camera audit failed: ${JSON.stringify(audit)}`);
  }

  s.addFx("bg_grad", fx.fourcolor({
    c1: "#0f172a", c2: "#1e1b4b", c3: "#0c4a6e", c4: "#090d16", opacity: 0.9,
  }));
  s.addFx("bg_dots", fx.dots2({ spacing: 36, radius: 1.5, opacity: 0.07 }));

  const trail = s.path("js_trail", {
    d: "M -240,55 Q 0,-75 240,35",
    stroke: "#facc15",
    stroke_w: 6,
    fill: "none",
    trim_end: 0.0,
  });
  coupleTrailToCamera(trail, [0.0, 1.4], 0.15, curves.amUi);

  const badge = s.node("js_badge", "multifoil", {
    pos: [-160, -8],
    box: [108, 108],
    lobes: 6,
    fill: "#facc15",
    stroke: "#fef9c3",
    stroke_w: 3,
  });
  badge.anim("scale", [0.1, 0.9], [0.4, 1.0], curves.amUi);
  applyTriad3D(s, "js_3d", { rx: 14, ry: -16, depth: 8, shadowLen: 20 });

  createExpandingPill(s, "js_pill", {
    pos: [70, 0],
    collapsedW: 72,
    expandedW: 270,
    height: 64,
    fill: "#f8fafc",
    label: "KINE JavaScript",
    labelColor: "#0f172a",
    fontSize: 22,
    tStart: 0.7,
    tExpandDur: 0.75,
  });

  s.addFx("accent_torus", fx.torus3d({ rx: 24, ry: 32, depth: 0.45 }));
  s.addFx("opt_glow", fx.softglow({ radius: 16, intensity: 0.22 }));
  s.addFx("opt_mb", fx.motionblur({ shutter: 0.35 }));
  s.addFx("opt_vignette", fx.vignette({ strength: 0.08 }));
  s.addFx("opt_grain", fx.filmgrain({ amount: 0.015 }));
});

module.exports = scene;
