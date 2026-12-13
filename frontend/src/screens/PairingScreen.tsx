import { useState } from "react";
import { Check, Copy, Laptop, Link2, RefreshCw, Shield, Smartphone, Tablet, Trash2, Wifi } from "lucide-react";
import { api } from "../services/api";
import type { DeviceCategory, DeviceInfo, PairingInfo } from "../types/airbridge";

interface PairingScreenProps {
  pairingInfo: PairingInfo | null;
  devices: DeviceInfo[];
  onRefresh: () => void;
  onToast: (kind: "info" | "success" | "warning" | "error", text: string) => void;
}

function CategoryIcon({ category }: { category: DeviceCategory }) {
  if (category === "smartphone") return <Smartphone size={16} color="#38bdf8" />;
  if (category === "tablet") return <Tablet size={16} color="#818cf8" />;
  return <Laptop size={16} color="#34d399" />;
}

export function PairingScreen({
  pairingInfo,
  devices,
  onRefresh,
  onToast,
}: PairingScreenProps) {
  const [joinHost, setJoinHost] = useState("");
  const [joinPort, setJoinPort] = useState("8765");
  const [joinCode, setJoinCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);

  const handleRotate = async () => {
    setBusy(true);
    try {
      await api.rotatePairingCode();
      onRefresh();
      onToast("info", "Generated a fresh pairing code.");
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Failed to rotate code");
    } finally {
      setBusy(false);
    }
  };

  const handleCopy = async () => {
    if (!pairingInfo) return;
    try {
      await navigator.clipboard.writeText(pairingInfo.join_url);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      onToast("warning", "Clipboard unavailable — copy URL manually.");
    }
  };

  const handleJoin = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!joinHost.trim() || !joinCode.trim()) {
      onToast("warning", "Enter both host IP and pairing code.");
      return;
    }
    setBusy(true);
    try {
      const res = await api.joinEcosystem(joinHost.trim(), Number(joinPort) || 8765, joinCode.trim());
      onRefresh();
      onToast("success", `Joined ecosystem session ${res.session_id}`);
      setJoinCode("");
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Could not pair with host");
    } finally {
      setBusy(false);
    }
  };

  const handleUnpair = async (deviceId: string, name: string) => {
    try {
      await api.unpairDevice(deviceId);
      onRefresh();
      onToast("info", `Unpaired ${name}`);
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Failed to unpair");
    }
  };

  const discoveredPeers = pairingInfo?.discovered_peers || [];
  const remoteDevices = devices.filter((d) => !d.is_self);

  return (
    <div className="page-container">
      <div style={{ marginBottom: 18 }}>
        <h2 className="display-title" style={{ margin: "0 0 6px", fontSize: 26 }}>
          Device Pairing & Authentication
        </h2>
        <p style={{ margin: 0, fontSize: 13.5, color: "#94a3b8" }}>
          Pair desktop PCs, laptops, smartphones, and tablets over your local network. All transfers use AES-256-GCM encryption and signed session tokens.
        </p>
      </div>

      <div className="grid-2" style={{ marginBottom: 20 }}>
        {/* Host Pairing Card (Code + QR) */}
        <div className="glass-panel-glow" style={{ padding: 22 }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 14 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <Shield size={18} color="#38bdf8" />
              <h3 style={{ margin: 0, fontSize: 16 }}>Accept Devices Into This Ecosystem</h3>
            </div>
            <button type="button" className="btn" onClick={handleRotate} disabled={busy} style={{ padding: "6px 10px", fontSize: 12 }}>
              <RefreshCw size={13} />
              Rotate Code
            </button>
          </div>

          {pairingInfo ? (
            <div style={{ display: "flex", gap: 18, alignItems: "center", flexWrap: "wrap" }}>
              <div
                style={{
                  padding: 10,
                  borderRadius: 14,
                  background: "#070d1f",
                  border: "1px solid rgba(56, 189, 248, 0.35)",
                }}
              >
                <img
                  src={pairingInfo.qr_data_url}
                  alt="AIRBRIDGE Pairing QR Code"
                  style={{ width: 164, height: 164, display: "block", borderRadius: 6 }}
                />
              </div>

              <div style={{ flex: 1, minWidth: 210 }}>
                <div style={{ fontSize: 11.5, color: "#94a3b8", marginBottom: 4 }}>PAIRING CODE</div>
                <div
                  className="mono"
                  style={{
                    fontSize: 32,
                    fontWeight: 700,
                    letterSpacing: "0.18em",
                    color: "#38bdf8",
                    marginBottom: 10,
                  }}
                >
                  {pairingInfo.pairing_code}
                </div>

                <div style={{ fontSize: 12, color: "#94a3b8", marginBottom: 6 }}>
                  LAN Endpoint: <strong className="mono" style={{ color: "#eef4ff" }}>{pairingInfo.lan_ip}:{pairingInfo.port}</strong>
                </div>

                <div
                  className="mono"
                  style={{
                    fontSize: 11,
                    color: "#cbd5e1",
                    background: "rgba(4, 8, 20, 0.7)",
                    padding: "8px 10px",
                    borderRadius: 8,
                    border: "1px solid rgba(120, 165, 255, 0.16)",
                    wordBreak: "break-all",
                    marginBottom: 10,
                  }}
                >
                  {pairingInfo.join_url}
                </div>

                <button type="button" className="btn" onClick={handleCopy} style={{ padding: "6px 12px", fontSize: 12 }}>
                  {copied ? <Check size={13} color="#34d399" /> : <Copy size={13} />}
                  {copied ? "Copied Join URL" : "Copy Mobile / Browser Link"}
                </button>
              </div>
            </div>
          ) : (
            <div style={{ color: "#94a3b8", fontSize: 13 }}>Loading pairing credentials...</div>
          )}
        </div>

        {/* Join another AIRBRIDGE Host PC */}
        <div className="glass-panel" style={{ padding: 22 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 14 }}>
            <Link2 size={18} color="#34d399" />
            <h3 style={{ margin: 0, fontSize: 16 }}>Join Another PC&apos;s Ecosystem</h3>
          </div>

          <form onSubmit={handleJoin} style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            <div className="grid-2" style={{ gap: 10 }}>
              <div>
                <label style={{ display: "block", fontSize: 12, color: "#94a3b8", marginBottom: 5 }}>
                  Host LAN IP
                </label>
                <input
                  className="input-field mono"
                  placeholder="192.168.1.42"
                  value={joinHost}
                  onChange={(e) => setJoinHost(e.target.value)}
                />
              </div>
              <div>
                <label style={{ display: "block", fontSize: 12, color: "#94a3b8", marginBottom: 5 }}>
                  Port
                </label>
                <input
                  className="input-field mono"
                  placeholder="8765"
                  value={joinPort}
                  onChange={(e) => setJoinPort(e.target.value)}
                />
              </div>
            </div>

            <div>
              <label style={{ display: "block", fontSize: 12, color: "#94a3b8", marginBottom: 5 }}>
                6-Character Pairing Code
              </label>
              <input
                className="input-field mono"
                placeholder="ABCD23"
                value={joinCode}
                onChange={(e) => setJoinCode(e.target.value.toUpperCase())}
                style={{ letterSpacing: "0.14em", fontWeight: 600 }}
              />
            </div>

            <button type="submit" className="btn btn-primary" disabled={busy}>
              <Link2 size={15} />
              {busy ? "Connecting..." : "Authenticate & Join Ecosystem"}
            </button>
          </form>

          {discoveredPeers.length > 0 && (
            <div style={{ marginTop: 16 }}>
              <div style={{ fontSize: 12, color: "#94a3b8", marginBottom: 8 }}>
                Discovered Nearby Nodes
              </div>
              <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                {discoveredPeers.map((peer) => (
                  <div
                    key={peer.device_id}
                    style={{
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      padding: "8px 10px",
                      borderRadius: 10,
                      background: "rgba(255,255,255,0.03)",
                      border: "1px solid rgba(120, 165, 255, 0.14)",
                    }}
                  >
                    <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                      <CategoryIcon category={peer.device_category} />
                      <div>
                        <div style={{ fontSize: 13, fontWeight: 600 }}>{peer.device_name}</div>
                        <div className="mono" style={{ fontSize: 11, color: "#94a3b8" }}>
                          {peer.host}:{peer.port}
                        </div>
                      </div>
                    </div>
                    <button
                      type="button"
                      className="btn"
                      onClick={() => {
                        setJoinHost(peer.host);
                        setJoinPort(String(peer.port));
                      }}
                      style={{ padding: "5px 10px", fontSize: 11.5 }}
                    >
                      Fill Host
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Paired & Connected Devices List */}
      <div className="glass-panel" style={{ padding: 20 }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 14 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <Wifi size={17} color="#38bdf8" />
            <h3 style={{ margin: 0, fontSize: 15.5 }}>Connected & Paired Remote Devices ({remoteDevices.length})</h3>
          </div>
          <button type="button" className="btn" onClick={onRefresh} style={{ padding: "6px 10px", fontSize: 12 }}>
            <RefreshCw size={13} />
            Refresh
          </button>
        </div>

        {remoteDevices.length === 0 ? (
          <div style={{ fontSize: 13, color: "#94a3b8" }}>
            No remote devices paired yet. Scan the QR code from a phone/tablet browser or enter the pairing code on another PC.
          </div>
        ) : (
          <div className="grid-3">
            {remoteDevices.map((dev) => (
              <div
                key={dev.device_id}
                style={{
                  padding: 14,
                  borderRadius: 12,
                  background: "rgba(255,255,255,0.03)",
                  border: "1px solid rgba(120, 165, 255, 0.16)",
                  display: "flex",
                  flexDirection: "column",
                  gap: 8,
                }}
              >
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <CategoryIcon category={dev.device_category} />
                    <span style={{ fontWeight: 600, fontSize: 14 }}>{dev.device_name}</span>
                  </div>
                  <span className={`badge ${dev.online ? "badge-online" : "badge-offline"}`}>
                    {dev.online ? "Online" : "Offline"}
                  </span>
                </div>
                <div className="mono" style={{ fontSize: 11.5, color: "#94a3b8" }}>
                  {dev.device_id} • {dev.host}
                </div>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: 4 }}>
                  <span style={{ fontSize: 11.5, color: "#94a3b8" }}>
                    {dev.can_receive_workflow_b ? "Workflow A + B" : "Workflow A (Mobile)"}
                  </span>
                  <button
                    type="button"
                    className="btn btn-danger"
                    onClick={() => handleUnpair(dev.device_id, dev.device_name)}
                    style={{ padding: "4px 9px", fontSize: 11.5 }}
                  >
                    <Trash2 size={12} />
                    Unpair
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
