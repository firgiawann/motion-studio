import React from "react";
import { useCurrentFrame } from "remotion";
import { clamp01, curves, microBob } from "../index.mjs";

export interface Stage3DPropProps {
  imageSrc?: string;
  children?: React.ReactNode;
  startFrame?: number;
  enterFrames?: number;
  width?: number;
  height?: number;
  rotXDeg?: number;
  rotYDeg?: number;
  rotZDeg?: number;
  orbitSpeed?: number;
  perspectivePx?: number;
  enableLivingHold?: boolean;
}

/**
 * Collaborative 3D Prop / Device Stage for Remotion (Mode C / Mode D zero-Python path).
 * Mounts either a transparent RGBA 3D prop cutout (imageSrc) or live 3D/DOM mockup children
 * inside a calibrated 3D perspective stage without filter:blur on the rotating preserve-3d node.
 */
export const Stage3DProp: React.FC<Stage3DPropProps> = ({
  imageSrc,
  children,
  startFrame = 0,
  enterFrames = 18,
  width = 520,
  height = 520,
  rotXDeg = 8,
  rotYDeg = -16,
  rotZDeg = 0,
  orbitSpeed = 0.03,
  perspectivePx = 1200,
  enableLivingHold = true,
}) => {
  const frame = useCurrentFrame();
  const local = frame - startFrame;
  const u = clamp01(local / Math.max(1, enterFrames));
  const p = curves.heavy_out(u);
  const bob = enableLivingHold ? microBob(frame, 0, 5.0, 0.12) : { dy: 0, rotDeg: 0 };
  const liveYaw = rotYDeg + Math.sin(frame * orbitSpeed) * 6.5;
  const livePitch = rotXDeg + Math.cos(frame * orbitSpeed * 0.8) * 3.0;

  return (
    <div
      style={{
        position: "relative",
        width: "100%",
        height: "100%",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        perspective: `${perspectivePx}px`,
      }}
    >
      {/* Flat sibling ground shadow (never apply CSS blur on rotating preserve-3d node) */}
      <div
        style={{
          position: "absolute",
          width: width * 0.72,
          height: 36,
          bottom: "14%",
          borderRadius: "50%",
          background: "radial-gradient(ellipse at center, rgba(0,0,0,0.42) 0%, rgba(0,0,0,0) 72%)",
          transform: `scale(${0.85 + 0.15 * p})`,
          opacity: p,
        }}
      />
      <div
        style={{
          width,
          height,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          transformStyle: "preserve-3d",
          opacity: p,
          transform: `translate3d(0, ${(1 - p) * 60 + bob.dy}px, 0) rotateX(${livePitch}deg) rotateY(${liveYaw}deg) rotateZ(${rotZDeg + bob.rotDeg * 0.3}deg) scale(${0.88 + 0.12 * p})`,
        }}
      >
        {imageSrc ? (
          <img
            src={imageSrc}
            alt="3D Prop"
            style={{ width: "100%", height: "100%", objectFit: "contain", display: "block" }}
          />
        ) : (
          children
        )}
      </div>
    </div>
  );
};
