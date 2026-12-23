import {
  KineScene,
  fx,
  curves,
  createExpandingPill,
  coupleTrailToCamera,
  applyTriad3D,
} from "./kine_sdk";

/**
 * KINE Engine v10.1.0 — TypeScript Mode (-typescript) Showcase
 * Demonstrates:
 *  - Multi-Null Overlapping Camera (40%+ overlap, 0 dead-gap, Horizon Lock = 0 deg)
 *  - Modular Expanding Pill UI (native rrect width morph, zero PNG pop-up)
 *  - Triad 3D (fx.flip3 + fx.rasterextrude + fx.longshadow + fx.torus3d)
 *  - Master-Slave Trail Coupling (trim_end coupled to camera pan)
 *  - 5-Layer Optical Stack (Clean Space First)
 */
const scene = new KineScene({
  size: [640, 360],
  fps: 30,
  dur: "3.0s",
  bg: "#0b1120",
});

scene.scene("hero_block_01", { dur: "3.0s", at: "0.0s" }, (s) => {
  // 1. Multi-Null Overlapping Camera (3D perspective, 0 dead-gaps, Horizon Lock = 0 deg)
  const cam = s.useCamera3D({ pos: [0, 0, 1100], fov: 45 });
  cam
    .addPan([0.0, 1.4], { dx: 120, dy: -20 }, curves.amMain)
    .addZoom([0.6, 2.0], 1.18, curves.amMain)      // 57% overlap with pan
    .addRot([0.6, 1.4], -3.2, curves.amMain)       // kinetic tilt on transition
    .addRot([1.4, 2.2], 3.2, curves.amMain)        // Horizon Lock: returns to exact 0.0 deg
    .addPan([1.3, 2.8], { dx: -120, dy: 20 }, curves.amMain); // 100% continuous momentum

  // Verify camera kinematics at compile time (zero dead-gaps, Horizon Locked)
  const camAudit = cam.audit(0.65);
  if (!camAudit.passed) {
    throw new Error(`Camera audit failed: ${JSON.stringify(camAudit)}`);
  }

  // 2. Layer 1 — Atmosphere & Depth (subtle living canvas)
  s.addFx("bg_grad", fx.fourcolor({
    c1: "#0f172a",
    c2: "#1e293b",
    c3: "#0c4a6e",
    c4: "#090d16",
    opacity: 0.9,
  }));
  s.addFx("bg_dots", fx.dots2({ spacing: 36, radius: 1.5, opacity: 0.07 }));

  // 3. Master-Slave Kinetic Coupled Trail
  const trail = s.path("route_trail", {
    d: "M -240,60 Q 0,-80 240,40",
    stroke: "#38bdf8",
    stroke_w: 6,
    fill: "none",
    trim_end: 0.0,
  });
  coupleTrailToCamera(trail, [0.0, 1.4], 0.15, curves.amUi);

  // 4. Hero 3D Badge + Triad 3D (Perspective + Volume + Shadow)
  const badge = s.node("hero_badge", "multifoil", {
    pos: [-160, -10],
    box: [110, 110],
    lobes: 6,
    fill: "#38bdf8",
    stroke: "#e0f2fe",
    stroke_w: 3,
  });
  badge.anim("scale", [0.1, 0.9], [0.4, 1.0], curves.amUi);
  applyTriad3D(s, "hero_3d", { rx: 14, ry: -16, depth: 8, shadowLen: 20 });

  // 5. Modular Expanding Pill UI (Native width morph, zero static PNG pop-up)
  createExpandingPill(s, "cta_pill", {
    pos: [70, 0],
    collapsedW: 72,
    expandedW: 270,
    height: 64,
    fill: "#f8fafc",
    label: "KINE TypeScript",
    labelColor: "#0f172a",
    fontSize: 22,
    tStart: 0.7,
    tExpandDur: 0.75,
  });

  // 6. Native 3D CPU-SIMD Accent + Layer 2/3/5 Optics (Clean Space First)
  s.addFx("accent_torus", fx.torus3d({ rx: 24, ry: 32, depth: 0.45 }));
  s.addFx("opt_glow", fx.softglow({ radius: 16, intensity: 0.22 }));
  s.addFx("opt_mb", fx.motionblur({ shutter: 0.35 }));
  s.addFx("opt_vignette", fx.vignette({ strength: 0.08 }));
  s.addFx("opt_grain", fx.filmgrain({ amount: 0.015 }));
});

export default scene;
