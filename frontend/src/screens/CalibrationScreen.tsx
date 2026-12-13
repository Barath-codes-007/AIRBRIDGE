import { useEffect, useRef, useState } from "react";
import { AlertTriangle, Camera, CheckCircle2, RefreshCw, Save, Sun } from "lucide-react";
import { api } from "../services/api";
import type { AirbridgeSettings, VisionFrameState } from "../types/airbridge";

interface CalibrationScreenProps {
  vision: VisionFrameState;
  onToast: (kind: "info" | "success" | "warning" | "error", text: string) => void;
}

const HAND_CONNECTIONS: [number, number][] = [
  [0, 1], [1, 2], [2, 3], [3, 4],
  [0, 5], [5, 6], [6, 7], [7, 8],
  [5, 9], [9, 10], [10, 11], [11, 12],
  [9, 13], [13, 14], [14, 15], [15, 16],
  [13, 17], [17, 18], [18, 19], [19, 20],
  [0, 17],
];

export function CalibrationScreen({ vision, onToast }: CalibrationScreenProps) {
  const [previewB64, setPreviewB64] = useState<string | null>(null);
  const [settings, setSettings] = useState<AirbridgeSettings | null>(null);
  const [saving, setSaving] = useState(false);
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    api.getSettings().then(setSettings).catch(() => {});
  }, []);

  // Poll camera preview frames cleanly while on calibration screen
  useEffect(() => {
    let active = true;
    const tick = async () => {
      try {
        const res = await api.getVisionPreview();
        if (active && res.preview_b64) {
          setPreviewB64(res.preview_b64);
        }
      } catch {
        // ignore transient poll failure
      }
    };
    tick();
    const id = window.setInterval(tick, 110);
    return () => {
      active = false;
      clearInterval(id);
    };
  }, []);

  // Draw 21 hand landmarks onto overlay canvas
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    ctx.clearRect(0, 0, canvas.width, canvas.height);
    if (!vision.hand_detected || vision.landmarks.length < 21) return;

    const w = canvas.width;
    const h = canvas.height;
    ctx.strokeStyle = "#38bdf8";
    ctx.lineWidth = 2;
    for (const [a, b] of HAND_CONNECTIONS) {
      const pa = vision.landmarks[a];
      const pb = vision.landmarks[b];
      ctx.beginPath();
      ctx.moveTo(pa.x * w, pa.y * h);
      ctx.lineTo(pb.x * w, pb.y * h);
      ctx.stroke();
    }

    vision.landmarks.forEach((pt, idx) => {
      ctx.beginPath();
      ctx.arc(pt.x * w, pt.y * h, idx === 8 ? 6 : 3.5, 0, Math.PI * 2);
      ctx.fillStyle = idx === 8 ? "#34d399" : "#eef4ff";
      ctx.fill();
    });
  }, [vision.hand_detected, vision.landmarks]);

  const handleRetryCamera = async () => {
    try {
      const res = await api.retryCamera();
      if (res.camera_available) {
        onToast("success", "Webcam initialized successfully.");
      } else {
        onToast("warning", res.camera_error || "Webcam still unavailable.");
      }
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Camera retry failed");
    }
  };

  const handleSave = async () => {
    if (!settings) return;
    setSaving(true);
    try {
      const updated = await api.updateSettings({
        palm_threshold: settings.palm_threshold,
        fist_threshold: settings.fist_threshold,
        cursor_smoothing: settings.cursor_smoothing,
        cursor_deadzone: settings.cursor_deadzone,
        mirror_camera: settings.mirror_camera,
        camera_index: settings.camera_index,
      });
      setSettings(updated);
      onToast("success", "Calibration settings saved.");
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Save failed");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="page-container">
      <div style={{ marginBottom: 18 }}>
        <h2 className="display-title" style={{ margin: "0 0 6px", fontSize: 26 }}>
          Webcam Permission & Gesture Calibration
        </h2>
        <p style={{ margin: 0, fontSize: 13.5, color: "#94a3b8" }}>
          Inspect webcam feed, verify lighting conditions, and tune hand gesture sensitivity across all AIRBRIDGE interactions.
        </p>
      </div>

      <div className="grid-2">
        {/* Camera Preview + Landmarks */}
        <div className="glass-panel" style={{ padding: 20 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <Camera size={17} color="#38bdf8" />
              <span style={{ fontWeight: 600 }}>Live Webcam & Landmark Feed</span>
            </div>
            <button type="button" className="btn" onClick={handleRetryCamera} style={{ padding: "5px 10px", fontSize: 12 }}>
              <RefreshCw size={13} />
              Retry Camera
            </button>
          </div>

          <div
            style={{
              position: "relative",
              width: "100%",
              aspectRatio: "4 / 3",
              borderRadius: 12,
              overflow: "hidden",
              background: "#020617",
              border: "1px solid rgba(120, 165, 255, 0.22)",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
            }}
          >
            {previewB64 && vision.camera_available ? (
              <img
                src={previewB64}
                alt="Webcam preview"
                style={{ width: "100%", height: "100%", objectFit: "cover" }}
              />
            ) : (
              <div style={{ padding: 24, textAlign: "center", maxWidth: 340 }}>
                <AlertTriangle size={28} color="#fbbf24" style={{ marginBottom: 10 }} />
                <div style={{ fontWeight: 600, marginBottom: 6 }}>
                  {vision.permission_denied ? "Webcam Permission Denied" : "No Webcam Detected"}
                </div>
                <div style={{ fontSize: 12.5, color: "#94a3b8", lineHeight: 1.5 }}>
                  {vision.camera_error ||
                    "Connect a USB/integrated webcam or enable Camera Access in Windows Privacy Settings, then click Retry Camera."}
                </div>
              </div>
            )}
            <canvas
              ref={canvasRef}
              width={640}
              height={480}
              style={{ position: "absolute", inset: 0, width: "100%", height: "100%", pointerEvents: "none" }}
            />
          </div>

          {/* Real-time Lighting & Gesture Meters */}
          <div style={{ display: "flex", gap: 8, marginTop: 12, flexWrap: "wrap" }}>
            <span className={`badge ${vision.camera_available ? "badge-online" : "badge-amber"}`}>
              {vision.camera_available ? <CheckCircle2 size={12} /> : <AlertTriangle size={12} />}
              {vision.camera_available ? `${vision.fps} FPS` : "Unavailable"}
            </span>
            <span className={`badge ${vision.lighting_quality === "good" ? "badge-online" : "badge-amber"}`}>
              <Sun size={12} />
              Lighting: {vision.lighting_quality} ({vision.brightness})
            </span>
            <span className="badge badge-cyan mono">
              Palm: {(vision.palm_score * 100).toFixed(0)}% • Fist: {(vision.fist_score * 100).toFixed(0)}%
            </span>
          </div>
        </div>

        {/* Calibration Controls */}
        <div className="glass-panel" style={{ padding: 20 }}>
          <h3 style={{ margin: "0 0 14px", fontSize: 16 }}>Gesture Sensitivity & Smoothing</h3>
          {settings ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
              <div>
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12.5, marginBottom: 4 }}>
                  <span>Open Palm Threshold</span>
                  <span className="mono">{settings.palm_threshold.toFixed(2)}</span>
                </div>
                <input
                  type="range"
                  min={0.5}
                  max={0.95}
                  step={0.01}
                  value={settings.palm_threshold}
                  onChange={(e) => setSettings({ ...settings, palm_threshold: Number(e.target.value) })}
                  style={{ width: "100%" }}
                />
              </div>

              <div>
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12.5, marginBottom: 4 }}>
                  <span>Closed Fist Threshold</span>
                  <span className="mono">{settings.fist_threshold.toFixed(2)}</span>
                </div>
                <input
                  type="range"
                  min={0.35}
                  max={0.9}
                  step={0.01}
                  value={settings.fist_threshold}
                  onChange={(e) => setSettings({ ...settings, fist_threshold: Number(e.target.value) })}
                  style={{ width: "100%" }}
                />
              </div>

              <div>
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12.5, marginBottom: 4 }}>
                  <span>Cursor Smoothing (Lower = Smoother)</span>
                  <span className="mono">{settings.cursor_smoothing.toFixed(2)}</span>
                </div>
                <input
                  type="range"
                  min={0.1}
                  max={0.85}
                  step={0.05}
                  value={settings.cursor_smoothing}
                  onChange={(e) => setSettings({ ...settings, cursor_smoothing: Number(e.target.value) })}
                  style={{ width: "100%" }}
                />
              </div>

              <div className="grid-2" style={{ gap: 10 }}>
                <div>
                  <label style={{ display: "block", fontSize: 12, color: "#94a3b8", marginBottom: 4 }}>
                    Camera Index
                  </label>
                  <input
                    type="number"
                    min={0}
                    max={5}
                    className="input-field mono"
                    value={settings.camera_index}
                    onChange={(e) => setSettings({ ...settings, camera_index: Number(e.target.value) })}
                  />
                </div>
                <div style={{ display: "flex", alignItems: "flex-end" }}>
                  <label style={{ display: "flex", alignItems: "center", gap: 8, cursor: "pointer", paddingBottom: 10 }}>
                    <input
                      type="checkbox"
                      checked={settings.mirror_camera}
                      onChange={(e) => setSettings({ ...settings, mirror_camera: e.target.checked })}
                    />
                    <span style={{ fontSize: 13 }}>Mirror Webcam Feed</span>
                  </label>
                </div>
              </div>

              <button type="button" className="btn btn-primary" onClick={handleSave} disabled={saving}>
                <Save size={15} />
                {saving ? "Saving..." : "Apply & Save Calibration"}
              </button>
            </div>
          ) : (
            <div style={{ color: "#94a3b8", fontSize: 13 }}>Loading calibration settings...</div>
          )}
        </div>
      </div>
    </div>
  );
}
