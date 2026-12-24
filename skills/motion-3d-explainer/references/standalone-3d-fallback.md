# Standalone 3D Fallback & Transparent 3D Prop Cutout Mode

Use these self-contained workflows when `assets/studio3d/` or `motion render3d` CLI is not installed in the current workspace, OR when generating transparent 3D props (`3:4` or `9:16`) for compositing into `motion-kine` or `motion-remotion`.

---

## 1. Transparent 3D Prop Mode (For KINE / Remotion Compositing)
Instead of rendering a full science explainer, render isolated 3D hero props (vintage Polaroid camera, tilted iPhone bezel, 3D room shell, mechanical cutaway) as clean RGBA PNGs (`alpha: true`):
- **Three.js Headless Standalone:** Create a minimal local HTML page with `new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true })`, keep `scene.background = null`, add 3-point lighting (`HemisphereLight` + key/fill/rim `DirectionalLight`s so PBR/glTF never renders black), expose `window.setT(t)` and `window.READY = true`, serve via `python3 -m http.server`, and capture transparent PNGs with Chrome headless (`--headless=new --use-angle=swiftshader --enable-unsafe-swiftshader`).
- **Blender (`bpy`) Background Fallback:**
  ```python
  import bpy
  scene = bpy.context.scene
  scene.render.engine = "BLENDER_EEVEE_NEXT"
  scene.render.film_transparent = True
  scene.render.image_settings.file_format = "PNG"
  scene.render.image_settings.color_mode = "RGBA"
  scene.render.resolution_x, scene.render.resolution_y = 1080, 1440  # or 1080x1920
  scene.render.filepath = "//out/prop_rgba.png"
  bpy.ops.render.render(write_still=True)
  ```
- **2D Cutout Fallback (No WebGL / No Blender):** Generate the prop on solid `#FFFFFF` and strip only the exterior background via border flood-fill (preserving interior highlights), then import into KINE (`#prop img src="prop.png"`) with Triad 3D (`fx.flip3` + `fx.rasterextrude` + `fx.longshadow`).

## 2. Aspect Ratios Supported
- **Vertical Shorts / Reels (`9:16`):** `1080×1920 @ 30fps` (caption safe band at `69%` height).
- **Editorial / Instagram Feed (`3:4`):** `1080×1440 @ 30fps` (or `60fps` when composited into Remotion/KINE edits).
