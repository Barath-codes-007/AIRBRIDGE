import { useEffect, useRef, useState } from "react";
import { ArrowUpRight, CheckCircle2, Hand, X } from "lucide-react";
import type { PopupState, VisionFrameState } from "../types/airbridge";

interface FloatingPopupProps {
  popup: PopupState;
  vision: VisionFrameState;
  dwellMs?: number;
  onActivateTo3D: () => void;
  onDismiss: () => void;
}

export function FloatingPopup({
  popup,
  vision,
  dwellMs = 450,
  onActivateTo3D,
  onDismiss,
}: FloatingPopupProps) {
  const cardRef = useRef<HTMLDivElement>(null);
  const [cursorInside, setCursorInside] = useState(false);
  const [dwellProgress, setDwellProgress] = useState(0);
  const [rendered, setRendered] = useState(popup.visible);
  const [exiting, setExiting] = useState(false);

  const triggeredRef = useRef(false);
  const dwellStartRef = useRef<number | null>(null);
  const onActivateRef = useRef(onActivateTo3D);

  useEffect(() => {
    onActivateRef.current = onActivateTo3D;
  }, [onActivateTo3D]);

  // Smooth entrance & exit animation lifecycle
  useEffect(() => {
    if (popup.visible) {
      setRendered(true);
      setExiting(false);
      triggeredRef.current = false;
      dwellStartRef.current = null;
      setCursorInside(false);
      setDwellProgress(0);
      return;
    }
    if (rendered) {
      setExiting(true);
      const t = window.setTimeout(() => {
        setRendered(false);
        setExiting(false);
      }, 220);
      return () => clearTimeout(t);
    }
  }, [popup.visible, rendered]);

  // Reset one-shot trigger when a new capture replaces an already-visible popup
  useEffect(() => {
    if (popup.visible) {
      triggeredRef.current = false;
      dwellStartRef.current = null;
      setCursorInside(false);
      setDwellProgress(0);
    }
  }, [popup.visible, popup.transfer_id]);

  // Workflow A: Entire card interactive area + configurable dwell with cancel-on-exit
  useEffect(() => {
    if (!popup.visible || !vision.hand_detected || !cardRef.current) {
      dwellStartRef.current = null;
      setCursorInside(false);
      setDwellProgress(0);
      return;
    }
    if (triggeredRef.current) {
      return;
    }

    const rect = cardRef.current.getBoundingClientRect();
    const cx = vision.cursor_x * window.innerWidth;
    const cy = vision.cursor_y * window.innerHeight;
    const margin = 28;
    const inside =
      cx >= rect.left - margin &&
      cx <= rect.right + margin &&
      cy >= rect.top - margin &&
      cy <= rect.bottom + margin;

    setCursorInside(inside);
    if (!inside) {
      // Cancel dwell immediately if hand leaves popup before confirmation
      dwellStartRef.current = null;
      setDwellProgress(0);
      return;
    }

    if (dwellStartRef.current === null) {
      dwellStartRef.current = Date.now();
    }

    const safeDwell = Math.max(120, dwellMs);
    const interval = window.setInterval(() => {
      if (dwellStartRef.current === null || triggeredRef.current) return;
      const elapsed = Date.now() - dwellStartRef.current;
      const pct = Math.min(1, elapsed / safeDwell);
      setDwellProgress(pct);
      if (elapsed >= safeDwell) {
        triggeredRef.current = true;
        window.clearInterval(interval);
        onActivateRef.current();
      }
    }, 30);

    return () => window.clearInterval(interval);
  }, [popup.visible, vision.hand_detected, vision.cursor_x, vision.cursor_y, dwellMs]);

  if (!rendered) {
    return null;
  }

  const duration = Math.max(0.1, popup.duration_seconds || 10);
  const remaining = Math.max(0, popup.remaining_seconds);
  const progressRatio = Math.max(0, Math.min(1, remaining / duration));
  const pct = progressRatio * 100;

  const ringRadius = 11;
  const ringCirc = 2 * Math.PI * ringRadius;
  const ringOffset = ringCirc * (1 - progressRatio);

  const handleCardActivate = () => {
    if (triggeredRef.current) return;
    triggeredRef.current = true;
    onActivateTo3D();
  };

  return (
    <div
      ref={cardRef}
      role="button"
      tabIndex={0}
      data-air-target="popup"
      aria-label="Captured screenshot notification. Move hand cursor anywhere over this card or click to open 3D Space."
      onClick={handleCardActivate}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          handleCardActivate();
        }
      }}
      className={`floating-popup glass-panel-glow ${exiting ? "popup-exit" : "popup-enter"} ${cursorInside ? "cursor-hot" : ""}`}
      style={{ cursor: "pointer", userSelect: "none" }}
    >
      {/* Header row with capture confirmation + 10s ring */}
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 10,
          marginBottom: 12,
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <CheckCircle2 size={16} color="#10b981" />
          <div>
            <div style={{ fontSize: 13, fontWeight: 600, color: "#f1f5f9", lineHeight: 1.2 }}>
              Screenshot Captured #{String(popup.capture_index ?? 1).padStart(3, "0")}
            </div>
            <div style={{ fontSize: 11, color: "#94a3b8" }}>
              Saved to pending transfer queue
            </div>
          </div>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <div style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
            <svg width="28" height="28" viewBox="0 0 28 28" aria-hidden="true">
              <circle
                cx="14"
                cy="14"
                r={ringRadius}
                fill="none"
                stroke="rgba(148, 163, 184, 0.2)"
                strokeWidth="2.5"
              />
              <circle
                cx="14"
                cy="14"
                r={ringRadius}
                fill="none"
                stroke="#38bdf8"
                strokeWidth="2.5"
                strokeDasharray={ringCirc}
                strokeDashoffset={ringOffset}
                strokeLinecap="round"
                transform="rotate(-90 14 14)"
                style={{ transition: "stroke-dashoffset 0.1s linear" }}
              />
            </svg>
            <span className="mono" style={{ fontSize: 12, fontWeight: 600, color: "#7dd3fc", minWidth: 34 }}>
              {remaining.toFixed(1)}s
            </span>
          </div>

          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              onDismiss();
            }}
            aria-label="Dismiss popup"
            style={{
              background: "rgba(255,255,255,0.04)",
              border: "1px solid rgba(148,163,184,0.16)",
              borderRadius: 7,
              color: "#94a3b8",
              cursor: "pointer",
              width: 28,
              height: 28,
              display: "inline-flex",
              alignItems: "center",
              justifyContent: "center",
            }}
          >
            <X size={14} />
          </button>
        </div>
      </div>

      {/* Thumbnail preview */}
      <div
        style={{
          position: "relative",
          width: "100%",
          borderRadius: 11,
          overflow: "hidden",
          border: `1px solid ${cursorInside ? "rgba(56, 189, 248, 0.75)" : "rgba(148, 163, 184, 0.22)"}`,
          marginBottom: 11,
          background: "#020617",
        }}
      >
        {popup.thumbnail_b64 ? (
          <img
            src={popup.thumbnail_b64}
            alt="Captured screenshot thumbnail"
            style={{ width: "100%", height: 186, objectFit: "cover", display: "block" }}
          />
        ) : (
          <div style={{ height: 150, display: "flex", alignItems: "center", justifyContent: "center", color: "#64748b" }}>
            Preview Ready
          </div>
        )}
        <div
          style={{
            position: "absolute",
            inset: 0,
            background:
              "linear-gradient(to top, rgba(3, 6, 15, 0.9) 0%, rgba(3, 6, 15, 0.14) 55%, transparent 100%)",
            display: "flex",
            alignItems: "flex-end",
            justifyContent: "space-between",
            padding: "10px 12px",
          }}
        >
          <span
            style={{
              fontSize: 12,
              fontWeight: 500,
              color: cursorInside ? "#7dd3fc" : "#e2e8f0",
              display: "flex",
              alignItems: "center",
              gap: 6,
            }}
          >
            <Hand size={14} color={cursorInside ? "#10b981" : "#38bdf8"} />
            {cursorInside
              ? `Confirming 3D Space... ${Math.round(dwellProgress * 100)}%`
              : "Hover hand anywhere on card to enter 3D Space"}
          </span>
          <ArrowUpRight size={15} color="#38bdf8" />
        </div>
      </div>

      {/* Dwell confirmation progress bar */}
      <div
        style={{
          height: 4,
          width: "100%",
          borderRadius: 999,
          background: "rgba(148, 163, 184, 0.14)",
          overflow: "hidden",
          marginBottom: 6,
        }}
      >
        <div
          style={{
            height: "100%",
            width: `${Math.round(dwellProgress * 100)}%`,
            background: "#10b981",
            transition: "width 0.04s linear",
          }}
        />
      </div>

      {/* Smooth 10s countdown bar */}
      <div
        style={{
          height: 3,
          width: "100%",
          borderRadius: 999,
          background: "rgba(148, 163, 184, 0.12)",
          overflow: "hidden",
          marginBottom: 8,
        }}
      >
        <div
          style={{
            height: "100%",
            width: `${pct}%`,
            background: "linear-gradient(90deg, #0284c7, #38bdf8)",
            transition: "width 0.1s linear",
          }}
        />
      </div>

      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", fontSize: 11, color: "#94a3b8" }}>
        <span>Entire card is interactive</span>
        <span>Stays pending after 10s</span>
      </div>
    </div>
  );
}
