import { Box, Laptop, Monitor, Radio, Send, Smartphone, Tablet, Wifi } from "lucide-react";
import type { AppScreen, DeviceCategory, DeviceInfo, PendingScreenshotMeta } from "../types/airbridge";

interface DevicesScreenProps {
  devices: DeviceInfo[];
  localPending: PendingScreenshotMeta[];
  remotePending: PendingScreenshotMeta[];
  onNavigate: (screen: AppScreen) => void;
  onEnterSpatial: () => void;
  onSendQuick: (transferId: string, targetDeviceId: string) => void;
  onPullWorkflowB: () => void;
}

const CATEGORY_LABEL: Record<DeviceCategory, string> = {
  desktop_pc: "Desktop PC",
  laptop: "Laptop",
  smartphone: "Smartphone",
  tablet: "Tablet",
};

function DeviceIcon({ category }: { category: DeviceCategory }) {
  if (category === "desktop_pc") return <Monitor size={20} color="#38bdf8" />;
  if (category === "laptop") return <Laptop size={20} color="#34d399" />;
  if (category === "smartphone") return <Smartphone size={20} color="#818cf8" />;
  return <Tablet size={20} color="#fbbf24" />;
}

export function DevicesScreen({
  devices,
  localPending,
  remotePending,
  onNavigate,
  onEnterSpatial,
  onSendQuick,
  onPullWorkflowB,
}: DevicesScreenProps) {
  const latestPending = localPending[localPending.length - 1];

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
            Connected Device Ecosystem
          </h2>
          <p style={{ margin: 0, fontSize: 13.5, color: "#94a3b8" }}>
            Real-time view of all paired computers, smartphones, and tablets participating in this AIRBRIDGE session.
          </p>
        </div>

        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <button type="button" className="btn btn-primary" onClick={onEnterSpatial}>
            <Box size={15} />
            Open 3D Space
          </button>
          <button type="button" className="btn btn-emerald" onClick={onPullWorkflowB}>
            <Radio size={15} />
            Pull Remote Pending ({remotePending.length})
          </button>
        </div>
      </div>

      <div className="grid-3">
        {devices.map((dev) => (
          <div
            key={dev.device_id}
            className={dev.is_self ? "glass-panel-glow" : "glass-panel"}
            style={{ padding: 18, display: "flex", flexDirection: "column", gap: 12 }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
              <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                <div
                  style={{
                    width: 40,
                    height: 40,
                    borderRadius: 10,
                    background: "rgba(56, 189, 248, 0.1)",
                    border: "1px solid rgba(56, 189, 248, 0.25)",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                  }}
                >
                  <DeviceIcon category={dev.device_category} />
                </div>
                <div>
                  <div style={{ fontWeight: 600, fontSize: 15 }}>
                    {dev.device_name} {dev.is_self ? "(This PC)" : ""}
                  </div>
                  <div style={{ fontSize: 12, color: "#94a3b8" }}>
                    {CATEGORY_LABEL[dev.device_category]}
                  </div>
                </div>
              </div>

              <span className={`badge ${dev.online ? "badge-online" : "badge-offline"}`}>
                <Wifi size={11} />
                {dev.online ? "Online" : "Offline"}
              </span>
            </div>

            <div className="mono" style={{ fontSize: 11.5, color: "#94a3b8" }}>
              ID: {dev.device_id}
              <br />
              Endpoint: {dev.host}:{dev.port || "browser"}
            </div>

            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              <span className="badge badge-cyan" style={{ fontSize: 11 }}>
                {dev.can_receive_workflow_b ? "Workflow A & B" : "Workflow A Receiver"}
              </span>
              {dev.is_self && localPending.length > 0 && (
                <span className="badge badge-amber" style={{ fontSize: 11 }}>
                  {localPending.length} Pending Outgoing
                </span>
              )}
            </div>

            {!dev.is_self && dev.online && latestPending && (
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => onSendQuick(latestPending.transfer_id, dev.device_id)}
                style={{ padding: "7px 12px", fontSize: 12 }}
              >
                <Send size={13} />
                Send #{String(latestPending.capture_index).padStart(3, "0")}
              </button>
            )}
          </div>
        ))}
      </div>

      {devices.filter((d) => !d.is_self).length === 0 && (
        <div className="glass-panel" style={{ padding: 24, marginTop: 20, textAlign: "center" }}>
          <div style={{ fontSize: 15, fontWeight: 600, marginBottom: 6 }}>
            Only this workstation is currently connected
          </div>
          <p style={{ margin: "0 0 14px", fontSize: 13, color: "#94a3b8" }}>
            Open the Pairing screen to connect another PC, laptop, smartphone, or tablet.
          </p>
          <button type="button" className="btn btn-primary" onClick={() => onNavigate("pairing")}>
            Go to Pairing
          </button>
        </div>
      )}
    </div>
  );
}
