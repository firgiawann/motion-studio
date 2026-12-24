# Standalone Remotion SDK Fallback & Vertical Boilerplate (`3:4` & `9:16`)

Use these zero-dependency snippets whenever `@motion-studio/sdk` is not installed in the project workspace.

---

## 1. Inline `src/lib/motionFallback.ts` (`curves`, `computeMinSafeZoom`, `useBeatPulse`)

```ts
import { Easing, useCurrentFrame, useVideoConfig } from "remotion";

export const curves = {
  smooth_bell: Easing.bezier(0.42, 0.0, 0.22, 1.0),
  balanced_flow: Easing.bezier(0.45, 0.0, 0.30, 1.0),
  silky_out: Easing.bezier(0.22, 0.0, 0.12, 1.0),
  soft_entry: Easing.bezier(0.12, 0.45, 0.18, 1.0),
  soft_exit: Easing.bezier(0.68, 0.0, 0.42, 1.0),
  cont_drift: Easing.bezier(0.35, 0.05, 0.35, 0.95),
  apple_settle: Easing.bezier(0.22, 0.88, 0.24, 1.02),
  app_switch: Easing.bezier(0.32, 0.72, 0.0, 1.0),
  am_main: Easing.bezier(0.42, 0.0, 0.0, 1.0),
  am_ui: Easing.bezier(0.34, 0.0, 0.0, 1.0),
  stack_exit: Easing.bezier(0.56, 0.0, 0.18, 1.0),
} as const;

export function computeMinSafeZoom({
  width = 1080, height = 1920, tx = 0, ty = 0,
  rollDeg = 0, yawDeg = 0, pitchDeg = 0, perspective = 1180, dofBlurPx = 0, margin = 0.026,
} = {}): number {
  const hw = width * 0.5, hh = height * 0.5, p = Math.max(100, perspective);
  const rz = (rollDeg * Math.PI) / 180, ry = (yawDeg * Math.PI) / 180, rx = (pitchDeg * Math.PI) / 180;
  const [cz, sz, cy, sy, cx, sx] = [Math.cos(rz), Math.sin(rz), Math.cos(ry), Math.sin(ry), Math.cos(rx), Math.sin(rx)];
  const r00 = cy * cz + sy * sx * sz, r01 = -cy * sz + sy * sx * cz;
  const r10 = cx * sz, r11 = cx * cz;
  const r20 = -sy * cz + cy * sx * sz, r21 = sy * sz + cy * sx * cz;
  let z = 1.0;
  for (const sxS of [-1, 1]) for (const syS of [-1, 1]) {
    const vx = sxS * hw - tx, vy = syS * hh - ty;
    const a11 = p * r00 + vx * r20, a12 = p * r01 + vx * r21, a21 = p * r10 + vy * r20, a22 = p * r11 + vy * r21;
    const det = a11 * a22 - a12 * a21;
    if (Math.abs(det) < 1e-6) continue;
    const u = (vx * p * a22 - vy * p * a12) / det, v = (a11 * vy * p - a21 * vx * p) / det;
    z = Math.max(z, Math.abs(u) / hw, Math.abs(v) / hh);
  }
  return Number((z * (1 + margin) + (4.5 * Math.max(0, dofBlurPx)) / Math.min(width, height)).toFixed(5));
}

export function useBeatPulse(beatTimesSec: number[], impulseDurSec = 0.30): number {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = frame / fps;
  let pulse = 0;
  for (const bt of beatTimesSec) {
    const dt = t - bt;
    if (dt >= 0 && dt <= impulseDurSec) {
      pulse = Math.max(pulse, Math.sin((dt / impulseDurSec) * Math.PI) * Math.exp(-dt * 5.0));
    }
  }
  return pulse;
}
```

---

## 2. Vertical Boilerplate (`3:4` 1080×1440 or `9:16` 1080×1920) + `isExportMode`

Always separate interactive preview HUD controls from the video canvas so zero badges/watermarks leak into MP4 exports:

```tsx
export interface ReelProps {
  isExportMode?: boolean; // Set true in defaultProps / render CLI; never render debug HUD when true
}

export const VerticalReel: React.FC<ReelProps> = ({ isExportMode = true }) => {
  return (
    <AbsoluteFill style={{ backgroundColor: "#FCF7F4", overflow: "hidden" }}>
      {/* Clean iOS card switcher with pixel-perfect overflow: hidden & backdropFilter */}
      <div style={{
        borderRadius: 44,
        overflow: "hidden",
        backdropFilter: "blur(22px) saturate(190%)",
        WebkitBackdropFilter: "blur(22px) saturate(190%)",
      }}>
        {/* Scene content */}
      </div>
      {!isExportMode && (
        <div style={{ position: "absolute", top: 12, right: 12, fontSize: 12, opacity: 0.6 }}>
          PREVIEW HUD
        </div>
      )}
    </AbsoluteFill>
  );
};
```
