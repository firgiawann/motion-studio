import React from "react";
import { useCurrentFrame } from "remotion";
import { clamp01, curves, lerp, readableInk } from "../index.mjs";

export interface OversizedCursorProps {
  /** Destination X coordinate in viewport pixels where the cursor tip lands. */
  targetX: number;
  /** Destination Y coordinate in viewport pixels where the cursor tip lands. */
  targetY: number;
  /** Off-screen physical entry start X coordinate in pixels (default -140). */
  startX?: number;
  /** Off-screen physical entry start Y coordinate in pixels (default 1220). */
  startY?: number;
  /** Frame when physical entry glide begins (default 0). */
  startFrame?: number;
  /** Duration in frames of physical glide from startX/startY to targetX/targetY (default 18). */
  entryFrames?: number;
  /** Optional explicit width in pixels; defaults to responsive `7cqw` when omitted. */
  sizePx?: number;
  /** Optional frame when the asymmetric 1:2 click tap begins. */
  clickFrame?: number;
  /** Click press-down duration in frames (default 3f ~0.10s at 30fps). */
  clickDownFrames?: number;
  /** Click release duration in frames (default 7f ~0.22s at 30fps, ~1:2 asymmetric rhythm). */
  clickUpFrames?: number;
  /** Scale at peak press-down (default 0.84). */
  clickScale?: number;
  /** Optional Figma-style multiplayer brand-motif cursor label tag. */
  labelTag?: string;
  /** Background color for optional labelTag pill (default "#6366F1"). */
  tagColor?: string;
  /** Cursor arrow fill color (default "#FFFFFF"). */
  fill?: string;
  /** Cursor arrow outline stroke color (default "#0A0A0A"). */
  stroke?: string;
  /** Stacking layer index (default 50). */
  zIndex?: number;
}

/**
 * Oversized UI Cursor Rig for Remotion product demos & kinetic UI choreography.
 *
 * Clean-room implementation inspired by heygen-com/hyperframes (Apache-2.0):
 * - Oversized `7cqw` default presence (or explicit `sizePx`) so mobile viewers read pointer cues effortlessly.
 * - Mandatory physical entry from off-screen `startX/startY` -> `targetX/targetY` via `curves.ease_out_expo`
 *   (no teleport/opacity pop-in).
 * - Tip-anchored `transformOrigin: "21% 14%"` aligned to SVG tip vertex `(21, 14)` so click taps compress
 *   strictly around the pointer tip without target drift.
 * - Asymmetric 1:2 click tap (`scale 1 -> 0.84` over `clickDownFrames` default 3f, `0.84 -> 1.0` over
 *   `clickUpFrames` default 7f).
 * - Optional Figma-style multiplayer `labelTag` + `tagColor` with WCAG-safe `readableInk`.
 */
export const OversizedCursor: React.FC<OversizedCursorProps> = ({
  targetX,
  targetY,
  startX = -140,
  startY = 1220,
  startFrame = 0,
  entryFrames = 18,
  sizePx,
  clickFrame,
  clickDownFrames = 3,
  clickUpFrames = 7,
  clickScale = 0.84,
  labelTag,
  tagColor = "#6366F1",
  fill = "#FFFFFF",
  stroke = "#0A0A0A",
  zIndex = 50,
}) => {
  const frame = useCurrentFrame();
  if (frame < startFrame) {
    return null;
  }

  const ease = curves.ease_out_expo;
  const moveProgress = ease(clamp01((frame - startFrame) / Math.max(1, entryFrames)));
  const x = lerp(startX, targetX, moveProgress);
  const y = lerp(startY, targetY, moveProgress);

  let scale = 1;
  if (clickFrame !== undefined) {
    const cf = frame - clickFrame;
    const downDur = Math.max(1, clickDownFrames);
    const upDur = Math.max(1, clickUpFrames);
    if (cf >= 0 && cf < downDur) {
      const u = ease(clamp01(cf / downDur));
      scale = lerp(1, clickScale, u);
    } else if (cf >= downDur && cf < downDur + upDur) {
      const u = ease(clamp01((cf - downDur) / upDur));
      scale = lerp(clickScale, 1, u);
    }
  }

  const cursorWidth = sizePx !== undefined ? `${sizePx}px` : "7cqw";
  const tagInk = readableInk(tagColor);

  return (
    <div
      style={{
        position: "absolute",
        left: 0,
        top: 0,
        width: cursorWidth,
        aspectRatio: "1 / 1",
        transformOrigin: "21% 14%",
        transform: `translate3d(${x.toFixed(2)}px, ${y.toFixed(2)}px, 0) translate(-21%, -14%) scale(${scale.toFixed(4)})`,
        pointerEvents: "none",
        zIndex,
        willChange: "transform",
      }}
    >
      <svg
        viewBox="0 0 100 100"
        width="100%"
        height="100%"
        style={{
          display: "block",
          overflow: "visible",
          filter: "drop-shadow(0 8px 18px rgba(0, 0, 0, 0.34))",
        }}
      >
        <path
          d="M 21 14 L 21 82 L 39 64 L 51 88 L 61 83 L 49 59 L 76 58 Z"
          fill={fill}
          stroke={stroke}
          strokeWidth={5}
          strokeLinejoin="round"
          strokeLinecap="round"
        />
      </svg>
      {labelTag && (
        <div
          style={{
            position: "absolute",
            left: "56%",
            top: "68%",
            padding: "4px 12px",
            borderRadius: 999,
            background: tagColor,
            color: tagInk,
            fontFamily: "Inter, system-ui, sans-serif",
            fontSize: 15,
            fontWeight: 700,
            letterSpacing: "0.01em",
            whiteSpace: "nowrap",
            boxShadow: "0 6px 16px rgba(0, 0, 0, 0.28)",
          }}
        >
          {labelTag}
        </div>
      )}
    </div>
  );
};
