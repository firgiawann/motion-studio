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

/**
 * C1 Zero-Overshoot Spline Camera wrapper with thresholded velocity motion blur
 * and strict isExportMode clean-frame guard (zero HUD/badge leak in MP4 exports).
 */
export const SeamlessSceneShell: React.FC<SeamlessSceneShellProps> = ({
  keyframes,
  background = "#000000",
  enableVelocityBlur = true,
  isExportMode = true,
  debugLabel,
  children,
}) => {
  const frame = useCurrentFrame();
  const pose = splineAt(frame, keyframes);
  const vel = enableVelocityBlur ? splineVelocityAt(frame, keyframes) : { blurPx: 0 };

  return (
    <AbsoluteFill style={{ background, overflow: "hidden" }}>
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
