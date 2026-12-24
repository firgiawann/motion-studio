import React from "react";
import { useCurrentFrame } from "remotion";
import { clamp01, curves, microBob } from "../index.mjs";

export interface BentoTile {
  id: string;
  colSpan?: number;
  rowSpan?: number;
  content: React.ReactNode;
  background?: string;
}

export interface BentoGridRevealProps {
  tiles: BentoTile[];
  columns?: number;
  gapPx?: number;
  startFrame?: number;
  heroFrames?: number;
  staggerFrames?: number;
  borderRadius?: number;
  paddingPx?: number;
  enableLivingHold?: boolean;
}

/**
 * Apple-style Bento Grid Diagonal Wave Reveal for Remotion.
 * Hero tile (index 0) enters first, then secondary tiles cascade smoothly using ease_out_expo.
 * Pattern adapted from RajaskaJanuardani/motion-craft (MIT).
 */
export const BentoGridReveal: React.FC<BentoGridRevealProps> = ({
  tiles,
  columns = 3,
  gapPx = 20,
  startFrame = 0,
  heroFrames = 14,
  staggerFrames = 5,
  borderRadius = 24,
  paddingPx = 48,
  enableLivingHold = true,
}) => {
  const frame = useCurrentFrame();
  const ease = curves.ease_out_expo;

  return (
    <div
      style={{
        display: "grid",
        gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))`,
        gap: gapPx,
        padding: paddingPx,
        width: "100%",
        height: "100%",
        boxSizing: "border-box",
      }}
    >
      {tiles.map((tile, idx) => {
        const delay = idx === 0 ? 0 : Math.round(heroFrames * 0.45) + (idx - 1) * staggerFrames;
        const local = frame - startFrame - delay;
        const dur = idx === 0 ? heroFrames : 12;
        const t = ease(clamp01(local / Math.max(1, dur)));
        const bob = enableLivingHold && local > dur ? microBob(frame, idx, 2.2, 0.12) : { dy: 0, rotDeg: 0 };

        return (
          <div
            key={tile.id}
            style={{
              gridColumn: `span ${tile.colSpan ?? 1}`,
              gridRow: `span ${tile.rowSpan ?? 1}`,
              borderRadius,
              overflow: "hidden",
              background: tile.background ?? "#161617",
              opacity: t,
              transform: `translate3d(0, ${(1 - t) * 34 + bob.dy}px, 0) scale(${0.92 + 0.08 * t}) rotateZ(${bob.rotDeg * 0.25}deg)`,
              boxShadow: "0 16px 40px rgba(0,0,0,0.22)",
            }}
          >
            {tile.content}
          </div>
        );
      })}
    </div>
  );
};
