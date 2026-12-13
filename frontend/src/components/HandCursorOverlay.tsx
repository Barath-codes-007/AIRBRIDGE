import { useEffect, useState } from "react";
import type { VisionFrameState } from "../types/airbridge";

interface HandCursorOverlayProps {
  vision: VisionFrameState;
}

export function HandCursorOverlay({ vision }: HandCursorOverlayProps) {
  const [overInteractive, setOverInteractive] = useState(false);

  useEffect(() => {
    if (!vision.hand_detected) {
      setOverInteractive(false);
      return;
    }
    const px = Math.max(0, Math.min(1, vision.cursor_x)) * window.innerWidth;
    const py = Math.max(0, Math.min(1, vision.cursor_y)) * window.innerHeight;
    if (typeof document.elementFromPoint !== "function") {
      setOverInteractive(false);
      return;
    }
    const el = document.elementFromPoint(px, py);
    const hit = Boolean(el?.closest("[data-air-target], button, a, input, select"));
    setOverInteractive(hit);
  }, [vision.hand_detected, vision.cursor_x, vision.cursor_y]);

  if (!vision.hand_detected) {
    return null;
  }

  const xPct = Math.max(0, Math.min(1, vision.cursor_x)) * 100;
  const yPct = Math.max(0, Math.min(1, vision.cursor_y)) * 100;

  const isPalm = vision.gesture === "open_palm";
  const isFist = vision.gesture === "closed_fist";

  const color = isPalm ? "#10b981" : isFist ? "#f59e0b" : "#38bdf8";
  const radius = overInteractive ? 19 : 15;
  const circumference = 2 * Math.PI * radius;
  const holdOffset = circumference * (1 - Math.max(0, Math.min(1, vision.hold_progress)));

  return (
    <div
      style={{
        position: "fixed",
        inset: 0,
        pointerEvents: "none",
        zIndex: 95,
        overflow: "hidden",
      }}
    >
      {/* Subtle fingertip trail */}
      <svg
        width="100%"
        height="100%"
        style={{ position: "absolute", inset: 0, pointerEvents: "none" }}
      >
        {vision.trail.length > 1 &&
          vision.trail.slice(1).map((pt, idx) => {
            const prev = vision.trail[idx];
            const opacity = ((idx + 1) / vision.trail.length) * 0.36;
            return (
              <line
                key={idx}
                x1={`${prev[0] * 100}%`}
                y1={`${prev[1] * 100}%`}
                x2={`${pt[0] * 100}%`}
                y2={`${pt[1] * 100}%`}
                stroke={color}
                strokeWidth={1.5 + (idx / vision.trail.length) * 2}
                strokeLinecap="round"
                strokeOpacity={opacity}
              />
            );
          })}
      </svg>

      {/* High-contrast precision spatial reticle */}
      <div
        style={{
          position: "absolute",
          left: `${xPct}%`,
          top: `${yPct}%`,
          transform: "translate3d(-50%, -50%, 0)",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          transition: "transform 0.04s linear",
        }}
      >
        <svg width="52" height="52" viewBox="0 0 52 52">
          <circle
            cx="26"
            cy="26"
            r={radius + 2}
            fill="none"
            stroke="rgba(3, 6, 15, 0.72)"
            strokeWidth="4"
          />
          <circle
            cx="26"
            cy="26"
            r={radius}
            fill={overInteractive ? "rgba(56, 189, 248, 0.12)" : "rgba(3, 6, 15, 0.35)"}
            stroke={color}
            strokeOpacity={overInteractive ? 0.92 : 0.6}
            strokeWidth={overInteractive ? "2.2" : "1.6"}
          />
          {vision.hold_progress > 0 && (
            <circle
              cx="26"
              cy="26"
              r={radius}
              fill="none"
              stroke="#10b981"
              strokeWidth="3"
              strokeDasharray={circumference}
              strokeDashoffset={holdOffset}
              strokeLinecap="round"
              transform="rotate(-90 26 26)"
            />
          )}
          <circle cx="26" cy="26" r={isFist ? 3.5 : overInteractive ? 5 : 4.2} fill={color} />
        </svg>

        <div
          style={{
            position: "absolute",
            top: 46,
            padding: "2px 8px",
            borderRadius: 999,
            background: "rgba(3, 6, 15, 0.88)",
            border: `1px solid ${color}`,
            color: "#f1f5f9",
            fontSize: 9.5,
            fontWeight: 600,
            whiteSpace: "nowrap",
            letterSpacing: "0.06em",
          }}
        >
          {vision.hold_progress > 0
            ? `CONFIRM ${Math.round(vision.hold_progress * 100)}%`
            : isPalm
              ? "OPEN PALM"
              : isFist
                ? "FIST"
                : overInteractive
                  ? "TARGET"
                  : "CURSOR"}
        </div>
      </div>
    </div>
  );
}
