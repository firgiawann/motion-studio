import React from "react";
import { useCurrentFrame, useVideoConfig } from "remotion";
import { curves, microBob } from "../index.mjs";

export interface CoverflowCardItem {
  id: string;
  content: React.ReactNode;
  background?: string;
}

export interface Coverflow3DProps {
  items: CoverflowCardItem[];
  activeIndex: number;
  cardWidth?: number;
  cardHeight?: number;
  spacingPx?: number;
  sideAngleDeg?: number;
  sideZOffset?: number;
  perspectivePx?: number;
  borderRadius?: number;
  enableLivingHold?: boolean;
}

/**
 * 3D Coverflow Focus Carousel for Remotion.
 * Center card sits flat at z=0 while neighbors angle symmetrically along Z depth.
 * Pattern adapted from RajaskaJanuardani/motion-craft (MIT).
 */
export const Coverflow3D: React.FC<Coverflow3DProps> = ({
  items,
  activeIndex,
  cardWidth = 420,
  cardHeight = 560,
  spacingPx = 280,
  sideAngleDeg = 52,
  sideZOffset = -180,
  perspectivePx = 1200,
  borderRadius = 28,
  enableLivingHold = true,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const clampedActive = Math.max(0, Math.min(items.length - 1, activeIndex));
  const ease = curves.app_switch;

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
        transformStyle: "preserve-3d",
      }}
    >
      {items.map((item, idx) => {
        const delta = idx - clampedActive;
        const absD = Math.abs(delta);
        const sign = delta === 0 ? 0 : delta > 0 ? 1 : -1;
        const weight = ease(Math.min(1, absD));
        const tx = delta * spacingPx;
        const tz = absD === 0 ? 0 : sideZOffset * weight - Math.max(0, absD - 1) * 90;
        const rotY = -sign * sideAngleDeg * weight;
        const opacity = Math.max(0.18, 1 - absD * 0.24);
        const scale = absD === 0 ? 1 : Math.max(0.76, 0.92 - (absD - 1) * 0.08);
        const bob = enableLivingHold && absD === 0 ? microBob(frame, idx, 3.0, 0.14 * (30 / Math.max(1, fps))) : { dy: 0, rotDeg: 0 };

        return (
          <div
            key={item.id}
            style={{
              position: "absolute",
              width: cardWidth,
              height: cardHeight,
              borderRadius,
              overflow: "hidden",
              background: item.background ?? "#161617",
              boxShadow: absD === 0 ? "0 30px 70px rgba(0,0,0,0.45)" : "0 18px 40px rgba(0,0,0,0.28)",
              transform: `translate3d(${tx}px, ${bob.dy}px, ${tz}px) rotateY(${rotY}deg) rotateZ(${bob.rotDeg}deg) scale(${scale})`,
              opacity,
              zIndex: items.length - Math.round(absD * 10),
              backfaceVisibility: "hidden",
            }}
          >
            {item.content}
          </div>
        );
      })}
    </div>
  );
};
