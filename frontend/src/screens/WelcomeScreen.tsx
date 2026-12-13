import {
  ArrowUpRight,
  Box,
  Camera,
  Check,
  CheckCircle2,
  Copy,
  Hand,
  Laptop,
  Link2,
  Monitor,
  Radio,
  Send,
  Smartphone,
  Tablet,
  Wifi,
  AlertTriangle,
} from "lucide-react";
import { useState } from "react";
import { api } from "../services/api";
import type {
  AppScreen,
  DeviceCategory,
  DeviceInfo,
  PairingInfo,
  PendingScreenshotMeta,
  TransferProgressEvent,
  VisionFrameState,
} from "../types/airbridge";

interface WelcomeScreenProps {
  pairingInfo: PairingInfo | null;
  devices: DeviceInfo[];
  localPending: PendingScreenshotMeta[];
  remotePending: PendingScreenshotMeta[];
  history: TransferProgressEvent[];
  vision: VisionFrameState;
  onNavigate: (screen: AppScreen) => void;
  onCaptureNow: () => void;
  onPullWorkflowB: () => void;
  onToast: (kind: "info" | "success" | "warning" | "error", text: string) => void;
}

const CATEGORY_LABEL: Record<DeviceCategory, string> = {
  desktop_pc: "Desktop PC",
  laptop: "Laptop",
  smartphone: "Smartphone",
  tablet: "Tablet",
};

function DeviceCategoryIcon({ category }: { category: DeviceCategory }) {
  if (category === "desktop_pc") return <Monitor size={17} color="#38bdf8" />;
  if (category === "laptop") return <Laptop size={17} color="#60a5fa" />;
  if (category === "smartphone") return <Smartphone size={17} color="#7dd3fc" />;
  return <Tablet size={17} color="#93c5fd" />;
}

export function WelcomeScreen({
  pairingInfo,
  devices,
  localPending,
  remotePending,
  history,
  vision,
  onNavigate,
  onCaptureNow,
  onPullWorkflowB,
  onToast,
}: WelcomeScreenProps) {
  const [copied, setCopied] = useState(false);
  const onlineCount = devices.filter((d) => d.online).length;
  const totalPending = localPending.length + remotePending.length;
  const latestLocal = localPending[localPending.length - 1];

  const handleCopyUrl = async () => {
    if (!pairingInfo) return;
    try {
      await navigator.clipboard.writeText(pairingInfo.join_url);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      onToast("warning", "Clipboard unavailable — copy URL from Pairing.");
    }
  };

  const handleQuickSend = async (transferId: string, targetId: string) => {
    try {
      await api.triggerWorkflowA(transferId, targetId);
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Transfer failed");
    }
  };

  return (
    <div className="page-container">
      {/* Executive Spatial Header */}
      <div
        className="glass-panel"
        style={{
          padding: "24px 26px",
          marginBottom: 18,
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 18,
          flexWrap: "wrap",
        }}
      >
        <div style={{ maxWidth: 660 }}>
          <div className="section-label" style={{ color: "#38bdf8", marginBottom: 6 }}>
            AIRBRIDGE SPATIAL ECOSYSTEM
          </div>
          <h1 className="display-title" style={{ margin: "0 0 8px", fontSize: 28, lineHeight: 1.18 }}>
            Spatial Screenshot Sharing &amp; Universal Queue
          </h1>
          <p style={{ margin: 0, fontSize: 13.5, color: "#94a3b8", lineHeight: 1.55 }}>
            Capture with an open-palm-to-fist gesture, move into the 3D device space within 10 seconds, or pull all pending captures from any paired PC later with an open palm.
          </p>
        </div>

        <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
          <button type="button" className="btn btn-primary" onClick={() => onNavigate("spatial")}>
            <Box size={15} />
            Open 3D Space
          </button>
          <button type="button" className="btn btn-emerald" onClick={onCaptureNow}>
            <Camera size={15} />
            Capture Screen
          </button>
          <button type="button" className="btn" onClick={onPullWorkflowB}>
            <Radio size={15} />
            Receive Pending ({remotePending.length})
          </button>
        </div>
      </div>

      {/* Key Operational Telemetry Strip */}
      <div className="grid-4" style={{ marginBottom: 18 }}>
        <div className="glass-panel" style={{ padding: "14px 16px" }}>
          <div className="section-label" style={{ marginBottom: 6 }}>Webcam Status</div>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 600 }}>
              <Camera size={16} color={vision.camera_available ? "#10b981" : "#f59e0b"} />
              <span>{vision.camera_available ? "Online" : "Offline"}</span>
            </div>
            <span className="mono" style={{ fontSize: 12, color: "#94a3b8" }}>
              {vision.camera_available ? `${vision.fps} FPS` : "Check Webcam"}
            </span>
          </div>
          <div style={{ fontSize: 11.5, color: "#64748b", marginTop: 6 }}>
            Lighting: {vision.lighting_quality}
          </div>
        </div>

        <div className="glass-panel" style={{ padding: "14px 16px" }}>
          <div className="section-label" style={{ marginBottom: 6 }}>Gesture Recognition</div>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 600 }}>
              <Hand size={16} color={vision.hand_detected ? "#38bdf8" : "#64748b"} />
              <span>{vision.hand_detected ? vision.gesture.replace("_", " ").toUpperCase() : "Standby"}</span>
            </div>
            <span className="mono" style={{ fontSize: 11.5, color: "#94a3b8" }}>
              {vision.mode.replace("_", " ")}
            </span>
          </div>
          <div style={{ fontSize: 11.5, color: "#64748b", marginTop: 6 }}>
            Palm {(vision.palm_score * 100).toFixed(0)}% • Fist {(vision.fist_score * 100).toFixed(0)}%
          </div>
        </div>

        <div className="glass-panel" style={{ padding: "14px 16px" }}>
          <div className="section-label" style={{ marginBottom: 6 }}>Pending Screenshots</div>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
            <span style={{ fontSize: 22, fontWeight: 700, fontFamily: "var(--font-display)" }}>
              {totalPending}
            </span>
            <button
              type="button"
              className="btn"
              onClick={() => onNavigate("transfers")}
              style={{ minHeight: 28, padding: "4px 10px", fontSize: 11.5 }}
            >
              Queue <ArrowUpRight size={12} />
            </button>
          </div>
          <div style={{ fontSize: 11.5, color: "#64748b", marginTop: 4 }}>
            {localPending.length} local • {remotePending.length} remote
          </div>
        </div>

        <div className="glass-panel" style={{ padding: "14px 16px" }}>
          <div className="section-label" style={{ marginBottom: 6 }}>Device Ecosystem</div>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <Wifi size={16} color="#38bdf8" />
              <span style={{ fontSize: 22, fontWeight: 700, fontFamily: "var(--font-display)" }}>
                {onlineCount}/{devices.length}
              </span>
            </div>
            <button
              type="button"
              className="btn"
              onClick={() => onNavigate("devices")}
              style={{ minHeight: 28, padding: "4px 10px", fontSize: 11.5 }}
            >
              Devices <ArrowUpRight size={12} />
            </button>
          </div>
          <div style={{ fontSize: 11.5, color: "#64748b", marginTop: 4 }}>
            {pairingInfo ? `${pairingInfo.lan_ip}:${pairingInfo.port}` : "Detecting LAN"}
          </div>
        </div>
      </div>

      {/* Main Split: Connected Devices + Recent Transfers | Pairing & QR */}
      <div className="dashboard-split">
        <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
          {/* Connected Device Cards */}
          <div className="glass-panel" style={{ padding: 20 }}>
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 14 }}>
              <div>
                <h2 style={{ margin: 0, fontSize: 15.5, fontWeight: 600 }}>Connected Devices</h2>
                <div style={{ fontSize: 12, color: "#94a3b8" }}>
                  Workstations, laptops, smartphones, and tablets in your authenticated session
                </div>
              </div>
              <button
                type="button"
                className="btn"
                onClick={() => onNavigate("pairing")}
                style={{ minHeight: 32, padding: "5px 11px", fontSize: 12 }}
              >
                <Link2 size={13} />
                Pair Device
              </button>
            </div>

            <div className="grid-2" style={{ gap: 12 }}>
              {devices.map((dev) => (
                <div
                  key={dev.device_id}
                  style={{
                    padding: "13px 14px",
                    borderRadius: 11,
                    background: dev.is_self ? "rgba(56, 189, 248, 0.06)" : "rgba(255, 255, 255, 0.025)",
                    border: `1px solid ${dev.is_self ? "rgba(56, 189, 248, 0.28)" : "rgba(148, 163, 184, 0.14)"}`,
                    display: "flex",
                    flexDirection: "column",
                    gap: 8,
                  }}
                >
                  <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
                    <div style={{ display: "flex", alignItems: "center", gap: 9, minWidth: 0 }}>
                      <DeviceCategoryIcon category={dev.device_category} />
                      <div style={{ minWidth: 0 }}>
                        <div style={{ fontSize: 13.5, fontWeight: 600, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                          {dev.device_name} {dev.is_self ? "(This PC)" : ""}
                        </div>
                        <div style={{ fontSize: 11.5, color: "#94a3b8" }}>
                          {CATEGORY_LABEL[dev.device_category]}
                        </div>
                      </div>
                    </div>

                    <span className={`badge ${dev.online ? "badge-online" : "badge-offline"}`}>
                      {dev.online ? "Online" : "Offline"}
                    </span>
                  </div>

                  <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
                    <span className="mono" style={{ fontSize: 11, color: "#64748b" }}>
                      {dev.host}:{dev.port || "web"}
                    </span>

                    {!dev.is_self && dev.online && latestLocal ? (
                      <button
                        type="button"
                        className="btn btn-primary"
                        onClick={() => handleQuickSend(latestLocal.transfer_id, dev.device_id)}
                        style={{ minHeight: 26, padding: "3px 9px", fontSize: 11 }}
                      >
                        <Send size={11} />
                        Send #{String(latestLocal.capture_index).padStart(3, "0")}
                      </button>
                    ) : (
                      <span style={{ fontSize: 11, color: "#94a3b8" }}>
                        {dev.can_receive_workflow_b ? "Workflow A + B" : "Workflow A"}
                      </span>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Recent Transfer History */}
          <div className="glass-panel" style={{ padding: 20 }}>
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 12 }}>
              <h2 style={{ margin: 0, fontSize: 15.5, fontWeight: 600 }}>Recent Transfer History</h2>
              <button
                type="button"
                className="btn"
                onClick={() => onNavigate("transfers")}
                style={{ minHeight: 30, padding: "4px 10px", fontSize: 11.5 }}
              >
                View All
              </button>
            </div>

            {history.length === 0 ? (
              <div style={{ fontSize: 13, color: "#64748b", padding: "6px 0" }}>
                No transfers recorded in this session yet. Capture a screenshot to begin.
              </div>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                {history.slice(0, 5).map((ev) => (
                  <div
                    key={`${ev.transfer_id}-${ev.target_device_id}`}
                    style={{
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      gap: 10,
                      padding: "9px 12px",
                      borderRadius: 10,
                      background: "rgba(255, 255, 255, 0.025)",
                      border: "1px solid rgba(148, 163, 184, 0.12)",
                    }}
                  >
                    <div style={{ display: "flex", alignItems: "center", gap: 9, minWidth: 0 }}>
                      {ev.status === "delivered" ? (
                        <CheckCircle2 size={15} color="#10b981" />
                      ) : ev.status === "failed" ? (
                        <AlertTriangle size={15} color="#f43f5e" />
                      ) : (
                        <Send size={14} color="#38bdf8" />
                      )}
                      <div style={{ minWidth: 0 }}>
                        <div style={{ fontSize: 12.5, fontWeight: 600 }}>
                          {ev.source_device_name} → {ev.target_device_name}
                        </div>
                        <div className="mono" style={{ fontSize: 11, color: "#94a3b8" }}>
                          {ev.filename} • {ev.workflow}
                        </div>
                      </div>
                    </div>

                    <span
                      className={`badge ${
                        ev.status === "delivered"
                          ? "badge-online"
                          : ev.status === "failed"
                            ? "badge-rose"
                            : "badge-cyan"
                      }`}
                    >
                      {ev.status === "delivered" ? "Verified" : `${Math.round(ev.progress_pct)}%`}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Pairing Code & QR Presentation */}
        <div className="glass-panel" style={{ padding: 20 }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 14 }}>
            <div>
              <h2 style={{ margin: 0, fontSize: 15.5, fontWeight: 600 }}>Quick Pairing</h2>
              <div style={{ fontSize: 12, color: "#94a3b8" }}>Scan on mobile or enter on another PC</div>
            </div>
            <button
              type="button"
              className="btn"
              onClick={() => onNavigate("pairing")}
              style={{ minHeight: 30, padding: "4px 10px", fontSize: 11.5 }}
            >
              Manage
            </button>
          </div>

          {pairingInfo ? (
            <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 14 }}>
              <div
                style={{
                  padding: 10,
                  borderRadius: 12,
                  background: "#070d1f",
                  border: "1px solid rgba(56, 189, 248, 0.25)",
                }}
              >
                <img
                  src={pairingInfo.qr_data_url}
                  alt="Pairing QR Code"
                  style={{ width: 168, height: 168, display: "block", borderRadius: 6 }}
                />
              </div>

              <div style={{ width: "100%", textAlign: "center" }}>
                <div className="section-label" style={{ marginBottom: 4 }}>PAIRING CODE</div>
                <div
                  className="mono"
                  style={{
                    fontSize: 28,
                    fontWeight: 700,
                    letterSpacing: "0.2em",
                    color: "#38bdf8",
                  }}
                >
                  {pairingInfo.pairing_code}
                </div>
                <div className="mono" style={{ fontSize: 11.5, color: "#94a3b8", marginTop: 4 }}>
                  {pairingInfo.lan_ip}:{pairingInfo.port}
                </div>
              </div>

              <button type="button" className="btn" onClick={handleCopyUrl} style={{ width: "100%" }}>
                {copied ? <Check size={14} color="#10b981" /> : <Copy size={14} />}
                {copied ? "Copied Join Link" : "Copy Mobile / Browser Join URL"}
              </button>
            </div>
          ) : (
            <div style={{ fontSize: 13, color: "#64748b" }}>Loading pairing code...</div>
          )}
        </div>
      </div>
    </div>
  );
}
