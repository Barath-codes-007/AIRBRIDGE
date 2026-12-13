import { Camera, Hand, MousePointer, Radio, Sparkles } from "lucide-react";
import { api } from "../services/api";
import type { InteractionMode, VisionFrameState } from "../types/airbridge";

interface TrackingScreenProps {
  vision: VisionFrameState;
  remotePendingCount: number;
  onCaptureNow: () => void;
  onPullWorkflowB: () => void;
  onToast: (kind: "info" | "success" | "warning" | "error", text: string) => void;
}

const GESTURE_CARDS = [
  {
    id: "open_palm",
    title: "Gesture A — Open Palm",
    desc: "Activates tracking & arms screenshot capture. On a receiving PC, initiates Workflow B pending retrieval.",
  },
  {
    id: "closed_fist",
    title: "Gesture B — Closed Fist",
    desc: "Transition from open palm to fist captures a full desktop screenshot (protected against repeated firing).",
  },
  {
    id: "hand_move",
    title: "Gesture C — Hand Movement",
    desc: "Index fingertip controls the smoothed air cursor across the 5-second popup and 3D device space.",
  },
  {
    id: "confirm",
    title: "Gesture D — Open Palm Release",
    desc: "While hovering a destination device in 3D space, steadily opening your palm confirms the transfer.",
  },
];

export function TrackingScreen({
  vision,
  remotePendingCount,
  onCaptureNow,
  onPullWorkflowB,
  onToast,
}: TrackingScreenProps) {
  const switchMode = async (mode: InteractionMode) => {
    try {
      await api.setVisionMode(mode);
      onToast("info", `Gesture mode set to ${mode}`);
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Failed to switch mode");
    }
  };

  return (
    <div className="page-container">
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: 12,
          marginBottom: 18,
        }}
      >
        <div>
          <h2 className="display-title" style={{ margin: "0 0 6px", fontSize: 26 }}>
            Gesture Tracking Studio
          </h2>
          <p style={{ margin: 0, fontSize: 13.5, color: "#94a3b8" }}>
            Unified context-aware gesture recognition shared identically across all AIRBRIDGE desktop nodes.
          </p>
        </div>

        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <button type="button" className="btn btn-emerald" onClick={onCaptureNow}>
            <Camera size={15} />
            Capture Screenshot
          </button>
          <button type="button" className="btn btn-primary" onClick={onPullWorkflowB}>
            <Radio size={15} />
            Receive Pending ({remotePendingCount})
          </button>
        </div>
      </div>

      <div className="grid-2" style={{ marginBottom: 20 }}>
        {/* Live Air Cursor Pad */}
        <div className="glass-panel" style={{ padding: 20 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <MousePointer size={16} color="#38bdf8" />
              <span style={{ fontWeight: 600 }}>Live Air Cursor Surface</span>
            </div>
            <span className={`badge ${vision.hand_detected ? "badge-online" : "badge-offline"}`}>
              {vision.hand_detected ? `Detected • ${vision.gesture.toUpperCase()}` : "No Hand Detected"}
            </span>
          </div>

          <div
            style={{
              position: "relative",
              width: "100%",
              height: 260,
              borderRadius: 12,
              background: "radial-gradient(circle at 50% 50%, #0b1836 0%, #040814 100%)",
              border: "1px solid rgba(56, 189, 248, 0.25)",
              overflow: "hidden",
            }}
          >
            <svg width="100%" height="100%">
              {vision.trail.length > 1 &&
                vision.trail.slice(1).map((pt, idx) => {
                  const prev = vision.trail[idx];
                  return (
                    <line
                      key={idx}
                      x1={`${prev[0] * 100}%`}
                      y1={`${prev[1] * 100}%`}
                      x2={`${pt[0] * 100}%`}
                      y2={`${pt[1] * 100}%`}
                      stroke="#38bdf8"
                      strokeOpacity={((idx + 1) / vision.trail.length) * 0.6}
                      strokeWidth="3"
                      strokeLinecap="round"
                    />
                  );
                })}
              {vision.hand_detected && (
                <circle
                  cx={`${vision.cursor_x * 100}%`}
                  cy={`${vision.cursor_y * 100}%`}
                  r="10"
                  fill={vision.gesture === "open_palm" ? "#34d399" : vision.gesture === "closed_fist" ? "#fbbf24" : "#38bdf8"}
                />
              )}
            </svg>
            <div
              className="mono"
              style={{
                position: "absolute",
                bottom: 10,
                left: 12,
                fontSize: 11,
                color: "#94a3b8",
              }}
            >
              X: {vision.cursor_x.toFixed(3)} • Y: {vision.cursor_y.toFixed(3)} • Mode: {vision.mode}
            </div>
          </div>

          <div style={{ display: "flex", gap: 8, marginTop: 12, flexWrap: "wrap" }}>
            <button
              type="button"
              className={`btn ${vision.mode === "sender_capture" ? "btn-primary" : ""}`}
              onClick={() => switchMode("sender_capture")}
              style={{ padding: "6px 11px", fontSize: 12 }}
            >
              Sender Capture Mode
            </button>
            <button
              type="button"
              className={`btn ${vision.mode === "receiver_idle" ? "btn-primary" : ""}`}
              onClick={() => switchMode("receiver_idle")}
              style={{ padding: "6px 11px", fontSize: 12 }}
            >
              Receiver Idle Mode
            </button>
          </div>
        </div>

        {/* Gesture State Diagnostics */}
        <div className="glass-panel" style={{ padding: 20 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 14 }}>
            <Hand size={17} color="#34d399" />
            <span style={{ fontWeight: 600 }}>Live Confidence & Hold Telemetry</span>
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            <div>
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12.5, marginBottom: 4 }}>
                <span>Open Palm Score</span>
                <span className="mono">{(vision.palm_score * 100).toFixed(0)}%</span>
              </div>
              <div style={{ height: 8, borderRadius: 999, background: "rgba(148,163,184,0.16)", overflow: "hidden" }}>
                <div
                  style={{
                    height: "100%",
                    width: `${vision.palm_score * 100}%`,
                    background: "#34d399",
                    transition: "width 0.08s linear",
                  }}
                />
              </div>
            </div>

            <div>
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12.5, marginBottom: 4 }}>
                <span>Closed Fist Score</span>
                <span className="mono">{(vision.fist_score * 100).toFixed(0)}%</span>
              </div>
              <div style={{ height: 8, borderRadius: 999, background: "rgba(148,163,184,0.16)", overflow: "hidden" }}>
                <div
                  style={{
                    height: "100%",
                    width: `${vision.fist_score * 100}%`,
                    background: "#fbbf24",
                    transition: "width 0.08s linear",
                  }}
                />
              </div>
            </div>

            <div>
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12.5, marginBottom: 4 }}>
                <span>Hold Confirmation Progress</span>
                <span className="mono">{(vision.hold_progress * 100).toFixed(0)}%</span>
              </div>
              <div style={{ height: 8, borderRadius: 999, background: "rgba(148,163,184,0.16)", overflow: "hidden" }}>
                <div
                  style={{
                    height: "100%",
                    width: `${vision.hold_progress * 100}%`,
                    background: "#38bdf8",
                    transition: "width 0.08s linear",
                  }}
                />
              </div>
            </div>

            <div className="badge badge-cyan" style={{ alignSelf: "flex-start" }}>
              <Sparkles size={13} />
              Last Event: {vision.event || "idle"}
            </div>
          </div>
        </div>
      </div>

      {/* Gesture Vocabulary Reference */}
      <div className="grid-2">
        {GESTURE_CARDS.map((card) => {
          const isActive = vision.gesture === card.id;
          return (
            <div
              key={card.id}
              className={isActive ? "glass-panel-glow" : "glass-panel"}
              style={{ padding: 16 }}
            >
              <div style={{ fontWeight: 600, fontSize: 14.5, marginBottom: 6 }}>{card.title}</div>
              <div style={{ fontSize: 13, color: "#94a3b8", lineHeight: 1.5 }}>{card.desc}</div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
