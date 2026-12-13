import { useEffect, useState } from "react";
import { Activity, RefreshCw, RotateCcw, Save, Terminal } from "lucide-react";
import { api } from "../services/api";
import type { AirbridgeSettings, DiagnosticsData } from "../types/airbridge";

interface SettingsScreenProps {
  onToast: (kind: "info" | "success" | "warning" | "error", text: string) => void;
  onRefreshPairing: () => void;
  onDwellChanged?: (ms: number) => void;
}

export function SettingsScreen({ onToast, onRefreshPairing, onDwellChanged }: SettingsScreenProps) {
  const [settings, setSettings] = useState<AirbridgeSettings | null>(null);
  const [diag, setDiag] = useState<DiagnosticsData | null>(null);
  const [saving, setSaving] = useState(false);

  const loadAll = async () => {
    try {
      const [s, d] = await Promise.all([api.getSettings(), api.getDiagnostics()]);
      setSettings(s);
      setDiag(d);
    } catch {
      // ignore transient
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!settings) return;
    setSaving(true);
    try {
      const updated = await api.updateSettings({
        device_name: settings.device_name,
        popup_duration_seconds: settings.popup_duration_seconds,
        popup_dwell_ms: settings.popup_dwell_ms,
        run_in_background: settings.run_in_background,
        enable_native_overlay: settings.enable_native_overlay,
        session_ttl_seconds: settings.session_ttl_seconds,
        receiver_palm_hold_ms: settings.receiver_palm_hold_ms,
        gesture_cooldown_ms: settings.gesture_cooldown_ms,
        hover_dwell_ms: settings.hover_dwell_ms,
        mirror_camera: settings.mirror_camera,
      });
      setSettings(updated);
      onDwellChanged?.(updated.popup_dwell_ms);
      onRefreshPairing();
      onToast("success", "Application settings saved.");
      loadAll();
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Failed to save settings");
    } finally {
      setSaving(false);
    }
  };

  const handleResetSession = async () => {
    try {
      await fetch("/api/pairing/reset", { method: "POST" });
      onRefreshPairing();
      loadAll();
      onToast("info", "Created a fresh ecosystem session and rotated keys.");
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Failed to reset session");
    }
  };

  return (
    <div className="page-container">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 18 }}>
        <div>
          <h2 className="display-title" style={{ margin: "0 0 6px", fontSize: 26 }}>
            Settings & System Diagnostics
          </h2>
          <p style={{ margin: 0, fontSize: 13.5, color: "#94a3b8" }}>
            Configure popup timing, pending-session expiration, gesture timing, and inspect live subsystem health.
          </p>
        </div>
        <button type="button" className="btn" onClick={loadAll}>
          <RefreshCw size={14} />
          Refresh Diagnostics
        </button>
      </div>

      <div className="grid-2" style={{ marginBottom: 20 }}>
        {/* Application Settings */}
        <div className="glass-panel" style={{ padding: 20 }}>
          <h3 style={{ margin: "0 0 14px", fontSize: 16 }}>Application Configuration</h3>
          {settings ? (
            <form onSubmit={handleSave} style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              <div>
                <label style={{ display: "block", fontSize: 12, color: "#94a3b8", marginBottom: 4 }}>
                  Device Display Name
                </label>
                <input
                  className="input-field"
                  value={settings.device_name}
                  onChange={(e) => setSettings({ ...settings, device_name: e.target.value })}
                />
              </div>

              <div className="grid-2" style={{ gap: 10 }}>
                <div>
                  <label style={{ display: "block", fontSize: 12, color: "#94a3b8", marginBottom: 4 }}>
                    Popup Duration (seconds)
                  </label>
                  <input
                    type="number"
                    step="0.5"
                    min="2"
                    max="15"
                    className="input-field mono"
                    value={settings.popup_duration_seconds}
                    onChange={(e) =>
                      setSettings({ ...settings, popup_duration_seconds: Number(e.target.value) })
                    }
                  />
                </div>
                <div>
                  <label style={{ display: "block", fontSize: 12, color: "#94a3b8", marginBottom: 4 }}>
                    Pending Queue TTL (seconds)
                  </label>
                  <input
                    type="number"
                    min="60"
                    max="86400"
                    className="input-field mono"
                    value={settings.session_ttl_seconds}
                    onChange={(e) =>
                      setSettings({ ...settings, session_ttl_seconds: Number(e.target.value) })
                    }
                  />
                </div>
              </div>

              <div className="grid-2" style={{ gap: 10 }}>
                <div>
                  <label style={{ display: "block", fontSize: 12, color: "#94a3b8", marginBottom: 4 }}>
                    Popup Hover Dwell (ms)
                  </label>
                  <input
                    type="number"
                    min="150"
                    max="2000"
                    className="input-field mono"
                    value={settings.popup_dwell_ms}
                    onChange={(e) =>
                      setSettings({ ...settings, popup_dwell_ms: Number(e.target.value) })
                    }
                  />
                </div>
                <div>
                  <label style={{ display: "block", fontSize: 12, color: "#94a3b8", marginBottom: 4 }}>
                    Gesture Cooldown (ms)
                  </label>
                  <input
                    type="number"
                    min="300"
                    max="4000"
                    className="input-field mono"
                    value={settings.gesture_cooldown_ms}
                    onChange={(e) =>
                      setSettings({ ...settings, gesture_cooldown_ms: Number(e.target.value) })
                    }
                  />
                </div>
              </div>

              <div className="grid-2" style={{ gap: 10 }}>
                <label style={{ display: "flex", alignItems: "center", gap: 8, cursor: "pointer", fontSize: 13 }}>
                  <input
                    type="checkbox"
                    checked={settings.run_in_background}
                    onChange={(e) =>
                      setSettings({ ...settings, run_in_background: e.target.checked })
                    }
                  />
                  <span>Continue webcam tracking when minimized</span>
                </label>
                <label style={{ display: "flex", alignItems: "center", gap: 8, cursor: "pointer", fontSize: 13 }}>
                  <input
                    type="checkbox"
                    checked={settings.enable_native_overlay}
                    onChange={(e) =>
                      setSettings({ ...settings, enable_native_overlay: e.target.checked })
                    }
                  />
                  <span>Native Windows desktop overlay</span>
                </label>
              </div>

              <div style={{ display: "flex", gap: 10, marginTop: 6, flexWrap: "wrap" }}>
                <button type="submit" className="btn btn-primary" disabled={saving}>
                  <Save size={15} />
                  {saving ? "Saving..." : "Save Settings"}
                </button>
                <button type="button" className="btn btn-danger" onClick={handleResetSession}>
                  <RotateCcw size={15} />
                  Reset Session & Keys
                </button>
              </div>
            </form>
          ) : (
            <div style={{ fontSize: 13, color: "#94a3b8" }}>Loading settings...</div>
          )}
        </div>

        {/* Subsystem Diagnostics */}
        <div className="glass-panel" style={{ padding: 20 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 14 }}>
            <Activity size={17} color="#38bdf8" />
            <h3 style={{ margin: 0, fontSize: 16 }}>Live Subsystem Health</h3>
          </div>
          {diag ? (
            <div className="mono" style={{ fontSize: 12, display: "flex", flexDirection: "column", gap: 10, color: "#cbd5e1" }}>
              <div>
                <div style={{ color: "#94a3b8", fontSize: 11 }}>IDENTITY</div>
                Device: {diag.device.device_name} ({diag.device.device_category})
                <br />
                Device ID: {diag.device.device_id}
                <br />
                Session ID: {diag.device.session_id}
              </div>
              <div>
                <div style={{ color: "#94a3b8", fontSize: 11 }}>VISION & MEDIAPIPE</div>
                Camera: {diag.camera.available ? `Online (${diag.camera.fps} FPS)` : `Offline — ${diag.camera.error || "unavailable"}`}
                <br />
                Tracker: {diag.camera.tracker_backend} {diag.camera.tracker_error ? `(${diag.camera.tracker_error})` : ""}
                <br />
                Lighting: {diag.camera.lighting_quality} (brightness {diag.camera.brightness})
              </div>
              <div>
                <div style={{ color: "#94a3b8", fontSize: 11 }}>NETWORK & DISCOVERY</div>
                LAN Endpoint: {diag.network.lan_ip}:{diag.network.port}
                <br />
                Discovery: {diag.network.discovery_status} {diag.network.discovery_error ? `(${diag.network.discovery_error})` : ""}
                <br />
                Connected: {diag.network.connected_devices} / {diag.network.total_devices}
              </div>
              <div>
                <div style={{ color: "#94a3b8", fontSize: 11 }}>TRANSFER QUEUE</div>
                Local Pending: {diag.transfers.local_pending_count} • Remote Pending: {diag.transfers.remote_pending_count} • Received: {diag.transfers.received_count}
              </div>
            </div>
          ) : (
            <div style={{ fontSize: 13, color: "#94a3b8" }}>Loading diagnostics...</div>
          )}
        </div>
      </div>

      {/* Event Logs */}
      <div className="glass-panel" style={{ padding: 20 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 12 }}>
          <Terminal size={16} color="#34d399" />
          <h3 style={{ margin: 0, fontSize: 15.5 }}>Runtime Event Logs</h3>
        </div>
        <div
          className="mono"
          style={{
            maxHeight: 260,
            overflowY: "auto",
            background: "rgba(2, 6, 18, 0.75)",
            borderRadius: 10,
            padding: 12,
            border: "1px solid rgba(120,165,255,0.14)",
            fontSize: 11.5,
            display: "flex",
            flexDirection: "column",
            gap: 5,
          }}
        >
          {diag?.logs.length ? (
            diag.logs.map((entry, idx) => (
              <div key={idx} style={{ color: entry.level === "error" ? "#fda4af" : entry.level === "warning" ? "#fde68a" : "#cbd5e1" }}>
                [{new Date(entry.timestamp * 1000).toLocaleTimeString()}] [{entry.source}] {entry.message}
              </div>
            ))
          ) : (
            <div style={{ color: "#64748b" }}>No logs recorded yet.</div>
          )}
        </div>
      </div>
    </div>
  );
}
