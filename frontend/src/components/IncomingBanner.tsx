import { AlertTriangle, CheckCircle2, Download, ExternalLink, ShieldCheck, X } from "lucide-react";
import { api } from "../services/api";
import type { TransferProgressEvent } from "../types/airbridge";

interface IncomingBannerProps {
  notifications: TransferProgressEvent[];
  onDismiss: (transferId: string) => void;
  onClearAll: () => void;
  onError: (msg: string) => void;
}

export function IncomingBanner({
  notifications,
  onDismiss,
  onClearAll,
  onError,
}: IncomingBannerProps) {
  if (notifications.length === 0) return null;

  const visible = notifications.slice(0, 4);
  const overflowCount = notifications.length - visible.length;

  const handleOpen = async (transferId: string) => {
    try {
      await api.openReceivedFile(transferId);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Could not open screenshot");
    }
  };

  return (
    <div className="incoming-stack" role="region" aria-label="Incoming screenshot transfers">
      {notifications.length > 1 && (
        <div
          style={{
            pointerEvents: "auto",
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            padding: "4px 10px",
            borderRadius: 999,
            background: "rgba(7, 13, 27, 0.9)",
            border: "1px solid rgba(148, 163, 184, 0.2)",
            fontSize: 11.5,
            color: "#94a3b8",
            alignSelf: "flex-end",
          }}
        >
          <span>{notifications.length} incoming transfers</span>
          <button
            type="button"
            onClick={onClearAll}
            style={{
              marginLeft: 10,
              background: "transparent",
              border: "none",
              color: "#7dd3fc",
              cursor: "pointer",
              fontSize: 11.5,
              fontWeight: 500,
              padding: 0,
            }}
          >
            Clear all
          </button>
        </div>
      )}

      {visible.map((event) => {
        const isDelivered = event.status === "delivered";
        const isFailed = event.status === "failed";

        return (
          <div
            key={event.transfer_id}
            className="incoming-card glass-panel-glow"
            role="status"
            aria-live="polite"
          >
            <div style={{ display: "flex", alignItems: "flex-start", gap: 12 }}>
              {event.preview_b64 && (
                <img
                  src={event.preview_b64}
                  alt={event.filename}
                  style={{
                    width: 86,
                    height: 56,
                    objectFit: "cover",
                    borderRadius: 8,
                    border: "1px solid rgba(56, 189, 248, 0.3)",
                    flexShrink: 0,
                  }}
                />
              )}

              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                    {isDelivered ? (
                      <CheckCircle2 size={15} color="#10b981" />
                    ) : isFailed ? (
                      <AlertTriangle size={15} color="#f43f5e" />
                    ) : (
                      <ShieldCheck size={15} color="#38bdf8" />
                    )}
                    <span style={{ fontSize: 13, fontWeight: 600, color: "#f1f5f9" }}>
                      {isDelivered
                        ? "Screenshot Received"
                        : isFailed
                          ? "Transfer Interrupted"
                          : "Receiving Screenshot"}
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={() => onDismiss(event.transfer_id)}
                    aria-label={`Dismiss ${event.filename}`}
                    style={{
                      background: "transparent",
                      border: "none",
                      color: "#94a3b8",
                      cursor: "pointer",
                      padding: 2,
                      display: "inline-flex",
                    }}
                  >
                    <X size={14} />
                  </button>
                </div>

                <div style={{ fontSize: 12, color: "#94a3b8", marginTop: 2 }}>
                  From <strong style={{ color: "#f1f5f9" }}>{event.source_device_name}</strong> •{" "}
                  <span className="mono">{event.filename}</span>
                </div>

                <div
                  style={{
                    marginTop: 7,
                    height: 4,
                    borderRadius: 999,
                    background: "rgba(148, 163, 184, 0.16)",
                    overflow: "hidden",
                  }}
                >
                  <div
                    style={{
                      height: "100%",
                      width: `${Math.max(2, Math.min(100, event.progress_pct))}%`,
                      background: isFailed
                        ? "#f43f5e"
                        : isDelivered
                          ? "#10b981"
                          : "linear-gradient(90deg, #0284c7, #38bdf8)",
                      transition: "width 0.14s ease",
                    }}
                  />
                </div>

                <div
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    marginTop: 8,
                    gap: 8,
                    flexWrap: "wrap",
                  }}
                >
                  <span className="mono" style={{ fontSize: 11, color: "#94a3b8" }}>
                    {isFailed
                      ? event.error || "Transfer failed"
                      : `${Math.round(event.progress_pct)}% • ${(event.bytes_transferred / 1024).toFixed(1)} / ${(event.total_bytes / 1024).toFixed(1)} KB`}
                    {event.verified ? " • Verified" : ""}
                  </span>

                  {isDelivered && (
                    <div style={{ display: "flex", gap: 6 }}>
                      <button
                        type="button"
                        className="btn btn-emerald"
                        onClick={() => handleOpen(event.transfer_id)}
                        style={{ minHeight: 28, padding: "4px 10px", fontSize: 11.5 }}
                      >
                        <ExternalLink size={12} />
                        Open
                      </button>
                      <a
                        className="btn"
                        href={`/api/transfers/received/${encodeURIComponent(event.transfer_id)}/file?download=true`}
                        download={event.filename}
                        style={{ minHeight: 28, padding: "4px 10px", fontSize: 11.5, textDecoration: "none" }}
                      >
                        <Download size={12} />
                        Save
                      </a>
                    </div>
                  )}
                </div>
              </div>
            </div>
          </div>
        );
      })}

      {overflowCount > 0 && (
        <div
          className="glass-panel"
          style={{
            pointerEvents: "auto",
            padding: "6px 12px",
            fontSize: 11.5,
            color: "#94a3b8",
            textAlign: "center",
          }}
        >
          +{overflowCount} additional incoming screenshot(s) in Transfers
        </div>
      )}
    </div>
  );
}
