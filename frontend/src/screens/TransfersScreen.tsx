import { Box, CheckCircle2, Download, ExternalLink, Radio, RotateCcw, Trash2, AlertTriangle } from "lucide-react";
import { api } from "../services/api";
import type {
  PendingScreenshotMeta,
  ReceivedFileRecord,
  TransferProgressEvent,
} from "../types/airbridge";

interface TransfersScreenProps {
  localPending: PendingScreenshotMeta[];
  remotePending: PendingScreenshotMeta[];
  history: TransferProgressEvent[];
  receivedFiles: ReceivedFileRecord[];
  onEnterSpatialWith: (transferId: string) => void;
  onPullWorkflowB: () => void;
  onToast: (kind: "info" | "success" | "warning" | "error", text: string) => void;
}

export function TransfersScreen({
  localPending,
  remotePending,
  history,
  receivedFiles,
  onEnterSpatialWith,
  onPullWorkflowB,
  onToast,
}: TransfersScreenProps) {
  const handleCancel = async (transferId: string) => {
    try {
      await api.cancelPending(transferId);
      onToast("info", "Removed screenshot from pending queue.");
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Failed to cancel");
    }
  };

  const handleRetry = async (ev: TransferProgressEvent) => {
    try {
      await api.retryTransfer(
        ev.transfer_id,
        ev.workflow === "workflow_a" ? ev.target_device_id : undefined
      );
      onToast("info", `Retrying ${ev.filename}...`);
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Retry failed");
    }
  };

  const handleOpen = async (transferId: string) => {
    try {
      await api.openReceivedFile(transferId);
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Could not open file");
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
            Transfer Queue & History
          </h2>
          <p style={{ margin: 0, fontSize: 13.5, color: "#94a3b8" }}>
            Pending screenshots remain preserved after the 5-second popup until delivered and acknowledged or cancelled.
          </p>
        </div>

        <button type="button" className="btn btn-primary" onClick={onPullWorkflowB}>
          <Radio size={15} />
          Pull All Remote Pending ({remotePending.length})
        </button>
      </div>

      {/* Outgoing Local Pending Queue */}
      <div className="glass-panel" style={{ padding: 20, marginBottom: 20 }}>
        <h3 style={{ margin: "0 0 12px", fontSize: 16 }}>
          Local Pending Outgoing Queue ({localPending.length})
        </h3>
        {localPending.length === 0 ? (
          <div style={{ fontSize: 13, color: "#94a3b8" }}>
            No outgoing screenshots waiting. Close your palm into a fist to capture one.
          </div>
        ) : (
          <div className="grid-3">
            {localPending.map((item) => {
              const ttlMin = Math.max(0, Math.round((item.expires_at - Date.now() / 1000) / 60));
              return (
                <div
                  key={item.transfer_id}
                  style={{
                    padding: 12,
                    borderRadius: 12,
                    background: "rgba(255,255,255,0.03)",
                    border: "1px solid rgba(120,165,255,0.18)",
                    display: "flex",
                    flexDirection: "column",
                    gap: 8,
                  }}
                >
                  <img
                    src={item.thumbnail_b64}
                    alt={item.filename}
                    style={{ width: "100%", height: 130, objectFit: "cover", borderRadius: 8 }}
                  />
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                    <span style={{ fontWeight: 600, fontSize: 13 }}>
                      #{String(item.capture_index).padStart(3, "0")} • {item.status}
                    </span>
                    <span className="mono" style={{ fontSize: 11, color: "#94a3b8" }}>
                      TTL {ttlMin}m
                    </span>
                  </div>
                  <div className="mono" style={{ fontSize: 11, color: "#94a3b8" }}>
                    {(item.size_bytes / 1024).toFixed(1)} KB • {item.width}×{item.height}
                  </div>
                  <div style={{ display: "flex", gap: 6, marginTop: 4 }}>
                    <button
                      type="button"
                      className="btn btn-primary"
                      onClick={() => onEnterSpatialWith(item.transfer_id)}
                      style={{ flex: 1, padding: "6px 10px", fontSize: 12 }}
                    >
                      <Box size={13} />
                      Send in 3D
                    </button>
                    <button
                      type="button"
                      className="btn btn-danger"
                      onClick={() => handleCancel(item.transfer_id)}
                      style={{ padding: "6px 10px", fontSize: 12 }}
                      title="Cancel pending screenshot"
                    >
                      <Trash2 size={13} />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Remote Pending Available for Workflow B */}
      <div className="glass-panel" style={{ padding: 20, marginBottom: 20 }}>
        <h3 style={{ margin: "0 0 12px", fontSize: 16 }}>
          Available From Ecosystem PCs ({remotePending.length})
        </h3>
        {remotePending.length === 0 ? (
          <div style={{ fontSize: 13, color: "#94a3b8" }}>
            No pending screenshots waiting on other connected PCs.
          </div>
        ) : (
          <div className="grid-3">
            {remotePending.map((item) => (
              <div
                key={item.transfer_id}
                style={{
                  padding: 12,
                  borderRadius: 12,
                  background: "rgba(56, 189, 248, 0.05)",
                  border: "1px solid rgba(56, 189, 248, 0.25)",
                  display: "flex",
                  flexDirection: "column",
                  gap: 6,
                }}
              >
                <img
                  src={item.thumbnail_b64}
                  alt={item.filename}
                  style={{ width: "100%", height: 120, objectFit: "cover", borderRadius: 8 }}
                />
                <div style={{ fontWeight: 600, fontSize: 13 }}>
                  #{String(item.capture_index).padStart(3, "0")} from {item.source_device_name}
                </div>
                <div className="mono" style={{ fontSize: 11, color: "#94a3b8" }}>
                  {(item.size_bytes / 1024).toFixed(1)} KB • Open palm on this PC to pull
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Received Files + Transfer History */}
      <div className="grid-2">
        <div className="glass-panel" style={{ padding: 20 }}>
          <h3 style={{ margin: "0 0 12px", fontSize: 16 }}>
            Received Screenshots ({receivedFiles.length})
          </h3>
          {receivedFiles.length === 0 ? (
            <div style={{ fontSize: 13, color: "#94a3b8" }}>No screenshots received on this device yet.</div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              {receivedFiles.map((file) => (
                <div
                  key={file.transfer_id}
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: 10,
                    padding: 10,
                    borderRadius: 10,
                    background: "rgba(255,255,255,0.03)",
                    border: "1px solid rgba(120,165,255,0.14)",
                  }}
                >
                  {file.preview_b64 && (
                    <img
                      src={file.preview_b64}
                      alt={file.filename}
                      style={{ width: 64, height: 44, objectFit: "cover", borderRadius: 6 }}
                    />
                  )}
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ fontSize: 13, fontWeight: 600 }}>{file.filename}</div>
                    <div className="mono" style={{ fontSize: 11, color: "#94a3b8" }}>
                      From {file.source_device_name} • {(file.size_bytes / 1024).toFixed(1)} KB
                    </div>
                  </div>
                  <button
                    type="button"
                    className="btn btn-emerald"
                    onClick={() => handleOpen(file.transfer_id)}
                    style={{ padding: "5px 9px", fontSize: 11.5 }}
                  >
                    <ExternalLink size={12} />
                    Open
                  </button>
                  <a
                    className="btn"
                    href={`/api/transfers/received/${encodeURIComponent(file.transfer_id)}/file?download=true`}
                    download={file.filename}
                    style={{ padding: "5px 9px", fontSize: 11.5, textDecoration: "none" }}
                  >
                    <Download size={12} />
                  </a>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="glass-panel" style={{ padding: 20 }}>
          <h3 style={{ margin: "0 0 12px", fontSize: 16 }}>Transfer Activity Log</h3>
          {history.length === 0 ? (
            <div style={{ fontSize: 13, color: "#94a3b8" }}>No transfers recorded yet in this session.</div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              {history.map((ev) => (
                <div
                  key={`${ev.transfer_id}-${ev.target_device_id}`}
                  style={{
                    padding: 10,
                    borderRadius: 10,
                    background: "rgba(255,255,255,0.03)",
                    border: "1px solid rgba(120,165,255,0.14)",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: 10,
                  }}
                >
                  <div style={{ minWidth: 0 }}>
                    <div style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 13, fontWeight: 600 }}>
                      {ev.status === "delivered" ? (
                        <CheckCircle2 size={14} color="#34d399" />
                      ) : ev.status === "failed" ? (
                        <AlertTriangle size={14} color="#fb7185" />
                      ) : null}
                      <span>
                        {ev.source_device_name} → {ev.target_device_name}
                      </span>
                    </div>
                    <div className="mono" style={{ fontSize: 11, color: "#94a3b8", marginTop: 2 }}>
                      {ev.filename} • {ev.workflow} • {Math.round(ev.progress_pct)}%
                      {ev.error ? ` • ${ev.error}` : ""}
                    </div>
                  </div>

                  {ev.status === "failed" && (
                    <button
                      type="button"
                      className="btn"
                      onClick={() => handleRetry(ev)}
                      style={{ padding: "5px 9px", fontSize: 11.5 }}
                    >
                      <RotateCcw size={12} />
                      Retry
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
