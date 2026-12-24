import React from "react";
import { useCurrentFrame } from "remotion";
import { clamp01, curves, microBob } from "../index.mjs";

export interface PolaroidCardItem {
  id: string;
  imageSrc: string;
  caption?: string;
  targetX: number;
  targetY: number;
  targetRotDeg?: number;
  dropStartFrame?: number;
  width?: number;
}

export interface PolaroidDropTableProps {
  items: PolaroidCardItem[];
  dropDurationFrames?: number;
  startScale?: number;
  enableLivingHold?: boolean;
}

/**
 * Polaroid Drop-to-Table Scatter Rig for Remotion.
 * Prints fall from above camera onto a textured surface with organic ±8°–20° scatter.
 * Pair each card's dropStartFrame + dropDurationFrames with `motion sound sfx --sfx-type ink_stamp`.
 * Pattern adapted from RajaskaJanuardani/motion-craft (MIT).
 */
export const PolaroidDropTable: React.FC<PolaroidDropTableProps> = ({
  items,
  dropDurationFrames = 14,
  startScale = 1.45,
  enableLivingHold = true,
}) => {
  const frame = useCurrentFrame();
  const ease = curves.heavy_out;

  return (
    <div style={{ position: "relative", width: "100%", height: "100%", overflow: "hidden" }}>
      {items.map((item, idx) => {
        const dropStart = item.dropStartFrame ?? idx * 10;
        const local = frame - dropStart;
        const u = clamp01(local / Math.max(1, dropDurationFrames));
        const p = ease(u);
        const targetRot = item.targetRotDeg ?? (idx % 2 === 0 ? -1 : 1) * (8 + ((idx * 7) % 11));
        const scale = startScale + (1 - startScale) * p;
        const opacity = clamp01(local / 4);
        const bob = enableLivingHold && u >= 1 ? microBob(frame, idx, 2.0, 0.11) : { dy: 0, rotDeg: 0 };
        const cardW = item.width ?? 360;
        const shadowBlur = 42 - 24 * p;
        const shadowY = 38 - 22 * p;

        if (local < 0) return null;

        return (
          <div
            key={item.id}
            style={{
              position: "absolute",
              left: item.targetX,
              top: item.targetY,
              width: cardW,
              padding: "16px 16px 56px 16px",
              background: "#FFFDF9",
              borderRadius: 4,
              boxSizing: "border-box",
              opacity,
              transform: `translate(-50%, -50%) translate3d(0, ${(1 - p) * -120 + bob.dy}px, 0) scale(${scale}) rotate(${targetRot + bob.rotDeg * 0.35}deg)`,
              boxShadow: `0 ${shadowY}px ${shadowBlur}px rgba(15, 15, 20, ${0.22 - 0.06 * p})`,
              zIndex: idx + 1,
            }}
          >
            <img
              src={item.imageSrc}
              alt={item.caption ?? item.id}
              style={{
                width: "100%",
                aspectRatio: "1 / 1",
                objectFit: "cover",
                display: "block",
                borderRadius: 2,
              }}
            />
            {item.caption && (
              <div
                style={{
                  position: "absolute",
                  bottom: 16,
                  left: 16,
                  right: 16,
                  textAlign: "center",
                  fontFamily: "Inter, sans-serif",
                  fontSize: 20,
                  color: "#1A1A1A",
                }}
              >
                {item.caption}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
};
