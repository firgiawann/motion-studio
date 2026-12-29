import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import { splineAt, splineVelocityAt, type SplineKeyframe } from "../index.mjs";

export interface SeamlessSceneShellProps {
  keyframes: ReadonlyArray<SplineKeyframe>;
  background?: string;
  enableVelocityBlur?: boolean;
  isExportMode?: boolean;
  debugLabel?: string;
  children: React.ReactNode;
}

const DEFAULT_OPAQUE_GROUND = "#000000";

/**
 * Stage Ground White-Flash Guard (clean-room pattern inspired by heygen-com/hyperframes, Apache-2.0).
 * Guarantees an explicit opaque stage ground so transparent/empty backgrounds can never flash white
 * across Chromium compositing seams, camera overscan edges, or sub-frame cuts.
 */
function resolveOpaqueGround(background?: string): string {
  const raw = (background ?? "").trim();
  if (!raw) return DEFAULT_OPAQUE_GROUND;
  const lower = raw.toLowerCase();
  if (
    lower === "transparent" ||
    lower === "none" ||
    lower === "initial" ||
    lower === "inherit" ||
    lower === "unset" ||
    /^rgba\(\s*\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*0(?:\.0+)?\s*\)$/.test(lower) ||
    /^hsla\(\s*[^,]+,\s*[^,]+,\s*[^,]+,\s*0(?:\.0+)?\s*\)$/.test(lower)
  ) {
    return DEFAULT_OPAQUE_GROUND;
  }
  return raw;
}

/**
 * C1 Zero-Overshoot Spline Camera wrapper with thresholded velocity motion blur,
 * Stage Ground White-Flash Guard (never falls back to "transparent"),
 * and strict isExportMode clean-frame guard (zero HUD/badge leak in MP4 exports).
 */
export const SeamlessSceneShell: React.FC<SeamlessSceneShellProps> = ({
  keyframes,
  background = DEFAULT_OPAQUE_GROUND,
  enableVelocityBlur = true,
  isExportMode = true,
  debugLabel,
  children,
}) => {
  const frame = useCurrentFrame();
  const pose = splineAt(frame, keyframes);
  const vel = enableVelocityBlur ? splineVelocityAt(frame, keyframes) : { blurPx: 0 };
  const opaqueGround = resolveOpaqueGround(background);

  return (
    <AbsoluteFill style={{ background: opaqueGround, backgroundColor: opaqueGround, overflow: "hidden" }}>
      <div
        style={{
          width: "100%",
          height: "100%",
          transform: `translate3d(${pose.tx}px, ${pose.ty}px, 0) scale(${pose.scale}) rotate(${pose.rot}deg)`,
          transformOrigin: "center center",
          filter: vel.blurPx > 0.05 ? `blur(${vel.blurPx.toFixed(2)}px)` : undefined,
        }}
      >
        {children}
      </div>
      {!isExportMode && debugLabel && (
        <div
          style={{
            position: "absolute",
            top: 14,
            right: 14,
            padding: "4px 10px",
            borderRadius: 999,
            background: "rgba(0,0,0,0.65)",
            color: "#FFFFFF",
            fontFamily: "JetBrains Mono, monospace",
            fontSize: 12,
          }}
        >
          {debugLabel} · f={frame}
        </div>
      )}
    </AbsoluteFill>
  );
};
