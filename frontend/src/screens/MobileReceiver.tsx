import { useEffect, useRef, useState } from "react";
import { CheckCircle2, Download, Link2, ShieldCheck, Smartphone, Wifi } from "lucide-react";
import { api } from "../services/api";
import { sha256Hex } from "../utils/sha256";
import type { DeviceCategory } from "../types/airbridge";

interface ReceivedMobileItem {
  transferId: string;
  filename: string;
  sourceDeviceName: string;
  sizeBytes: number;
  sha256: string;
  dataUrl: string;
  receivedAt: number;
}

interface IncomingProgress {
  transferId: string;
  filename: string;
  sourceDeviceName: string;
  totalBytes: number;
  receivedBytes: number;
  pct: number;
}

function detectDefaultDeviceName(): string {
  const ua = navigator.userAgent;
  if (/iPhone/i.test(ua)) return "iPhone";
  if (/iPad/i.test(ua)) return "iPad";
  if (/Android/i.test(ua)) return window.innerWidth >= 768 ? "Android Tablet" : "Android Phone";
  return "Browser Receiver";
}

function detectBrowserCategory(): DeviceCategory {
  const ua = navigator.userAgent;
  if (/iPad|Tablet/i.test(ua) || (/Android/i.test(ua) && !/Mobile/i.test(ua))) {
    return "tablet";
  }
  if (/iPhone|Android|Mobile/i.test(ua)) {
    return window.innerWidth >= 768 ? "tablet" : "smartphone";
  }
  return window.innerWidth <= 600 ? "smartphone" : "laptop";
}

export function MobileReceiver() {
  const params = new URLSearchParams(window.location.search);
  const [code, setCode] = useState((params.get("code") || "").toUpperCase());
  const [deviceName, setDeviceName] = useState(detectDefaultDeviceName());
  const [category, setCategory] = useState<DeviceCategory>(detectBrowserCategory());
  const [status, setStatus] = useState<"unpaired" | "connecting" | "connected" | "error">("unpaired");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [hostName, setHostName] = useState<string>("AIRBRIDGE PC");
  const [incoming, setIncoming] = useState<IncomingProgress | null>(null);
  const [received, setReceived] = useState<ReceivedMobileItem[]>([]);

  const wsRef = useRef<WebSocket | null>(null);
  const buffersRef = useRef<
    Map<
      string,
      {
        filename: string;
        sourceDeviceId: string;
        sourceDeviceName: string;
        totalBytes: number;
        totalChunks: number;
        expectedSha: string;
        chunks: Map<number, Uint8Array>;
      }
    >
  >(new Map());

  useEffect(() => {
    return () => {
      wsRef.current?.close();
    };
  }, []);

  const handlePair = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!code.trim()) {
      setErrorMsg("Enter the 6-character pairing code shown on the PC.");
      return;
    }
    setStatus("connecting");
    setErrorMsg(null);

    try {
      const auth = await api.authorizeMobileDevice({
        code: code.trim().toUpperCase(),
        device_name: deviceName.trim() || "Mobile Device",
        device_category: category,
        screen_width: window.innerWidth,
      });

      setHostName(auth.host_device.device_name);

      const proto = window.location.protocol === "https:" ? "wss" : "ws";
      const caps = ["browser_receiver"];
      if (window.crypto?.subtle) caps.push("subtle_crypto");

      const wsUrl =
        `${proto}://${window.location.host}/ws/peer` +
        `?device_id=${encodeURIComponent(auth.assigned_device_id)}` +
        `&token=${encodeURIComponent(auth.device_token)}` +
        `&device_name=${encodeURIComponent(deviceName.trim() || "Mobile Device")}` +
        `&device_category=${encodeURIComponent(auth.assigned_category)}` +
        `&host=${encodeURIComponent(window.location.hostname)}` +
        `&port=0` +
        `&capabilities=${encodeURIComponent(caps.join(","))}`;

      const ws = new WebSocket(wsUrl);
      wsRef.current = ws;

      ws.onopen = () => {
        setStatus("connected");
      };

      ws.onmessage = async (ev) => {
        try {
          const msg = JSON.parse(ev.data);
          if (msg.type === "TRANSFER_START") {
            buffersRef.current.set(msg.transfer_id, {
              filename: msg.filename,
              sourceDeviceId: msg.source_device_id,
              sourceDeviceName: msg.source_device_name || hostName,
              totalBytes: Number(msg.total_bytes),
              totalChunks: Number(msg.total_chunks),
              expectedSha: msg.sha256,
              chunks: new Map(),
            });
            setIncoming({
              transferId: msg.transfer_id,
              filename: msg.filename,
              sourceDeviceName: msg.source_device_name || hostName,
              totalBytes: Number(msg.total_bytes),
              receivedBytes: 0,
              pct: 0,
            });
          } else if (msg.type === "TRANSFER_CHUNK") {
            const buf = buffersRef.current.get(msg.transfer_id);
            if (!buf) return;
            let bytes: Uint8Array | null = null;
            if (msg.plain_b64) {
              const bin = atob(msg.plain_b64);
              bytes = new Uint8Array(bin.length);
              for (let i = 0; i < bin.length; i++) {
                bytes[i] = bin.charCodeAt(i);
              }
            } else if (msg.payload_b64 && window.crypto?.subtle) {
              const bin = atob(msg.payload_b64);
              const rawEnc = new Uint8Array(bin.length);
              for (let i = 0; i < bin.length; i++) {
                rawEnc[i] = bin.charCodeAt(i);
              }
              const keyBin = atob(auth.session_key_b64);
              const keyBytes = new Uint8Array(keyBin.length);
              for (let i = 0; i < keyBin.length; i++) {
                keyBytes[i] = keyBin.charCodeAt(i);
              }
              const cryptoKey = await window.crypto.subtle.importKey(
                "raw",
                keyBytes,
                { name: "AES-GCM" },
                false,
                ["decrypt"]
              );
              const nonce = rawEnc.slice(0, 12);
              const ciphertext = rawEnc.slice(12);
              const aad = new TextEncoder().encode(`${msg.transfer_id}:${msg.chunk_index}`);
              const decrypted = await window.crypto.subtle.decrypt(
                { name: "AES-GCM", iv: nonce, additionalData: aad },
                cryptoKey,
                ciphertext
              );
              bytes = new Uint8Array(decrypted);
            }
            if (!bytes) return;
            buf.chunks.set(Number(msg.chunk_index), bytes);
            let sum = 0;
            buf.chunks.forEach((c) => {
              sum += c.length;
            });
            setIncoming({
              transferId: msg.transfer_id,
              filename: buf.filename,
              sourceDeviceName: buf.sourceDeviceName,
              totalBytes: buf.totalBytes,
              receivedBytes: sum,
              pct: Math.round((sum / Math.max(1, buf.totalBytes)) * 100),
            });
          } else if (msg.type === "TRANSFER_COMPLETE") {
            const buf = buffersRef.current.get(msg.transfer_id);
            if (!buf) return;
            const merged = new Uint8Array(buf.totalBytes);
            let offset = 0;
            for (let i = 0; i < buf.totalChunks; i++) {
              const part = buf.chunks.get(i);
              if (!part) {
                setErrorMsg(`Missing chunk ${i} for ${buf.filename}`);
                return;
              }
              merged.set(part, offset);
              offset += part.length;
            }
            const actualSha = await sha256Hex(merged);
            const ok = actualSha === buf.expectedSha;

            ws.send(
              JSON.stringify({
                type: "TRANSFER_ACK",
                origin_device_id: auth.assigned_device_id,
                target_device_id: buf.sourceDeviceId,
                transfer_id: msg.transfer_id,
                receiver_device_id: auth.assigned_device_id,
                receiver_device_name: deviceName.trim() || "Mobile Device",
                sha256: actualSha,
                ok,
                workflow: "workflow_a",
              })
            );

            if (ok) {
              const blob = new Blob([merged], { type: "image/png" });
              const dataUrl = URL.createObjectURL(blob);
              setReceived((prev) => [
                {
                  transferId: msg.transfer_id,
                  filename: buf.filename,
                  sourceDeviceName: buf.sourceDeviceName,
                  sizeBytes: buf.totalBytes,
                  sha256: actualSha,
                  dataUrl,
                  receivedAt: Date.now(),
                },
                ...prev,
              ]);
            } else {
              setErrorMsg("SHA-256 verification failed on received screenshot.");
            }
            buffersRef.current.delete(msg.transfer_id);
            window.setTimeout(() => setIncoming(null), 1200);
          }
        } catch {
          // ignore malformed frames
        }
      };

      ws.onclose = () => {
        setStatus("error");
        setErrorMsg("Connection to AIRBRIDGE PC closed. Tap Pair again to reconnect.");
      };
    } catch (err) {
      setStatus("error");
      setErrorMsg(err instanceof Error ? err.message : "Pairing failed");
    }
  };

  return (
    <div style={{ minHeight: "100vh", padding: "18px 16px 40px", maxWidth: 520, margin: "0 auto" }}>
      {/* Top incoming transfer notification */}
      {incoming && (
        <div className="glass-panel-glow" style={{ padding: 14, marginBottom: 16 }}>
          <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13, fontWeight: 600 }}>
            <span>Receiving from {incoming.sourceDeviceName}</span>
            <span className="mono">{incoming.pct}%</span>
          </div>
          <div
            style={{
              marginTop: 8,
              height: 6,
              borderRadius: 999,
              background: "rgba(148,163,184,0.18)",
              overflow: "hidden",
            }}
          >
            <div
              style={{
                height: "100%",
                width: `${incoming.pct}%`,
                background: "linear-gradient(90deg, #38bdf8, #34d399)",
              }}
            />
          </div>
        </div>
      )}

      <div className="glass-panel-glow" style={{ padding: 20, marginBottom: 18 }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 12 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <Smartphone size={20} color="#38bdf8" />
            <span className="display-title" style={{ fontSize: 19, fontWeight: 700 }}>
              AIRBRIDGE Mobile
            </span>
          </div>
          <span className={`badge ${status === "connected" ? "badge-online" : "badge-cyan"}`}>
            <Wifi size={12} />
            {status === "connected" ? "Paired & Ready" : status === "connecting" ? "Pairing..." : "Unpaired"}
          </span>
        </div>

        {status !== "connected" ? (
          <form onSubmit={handlePair} style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            <div>
              <label style={{ display: "block", fontSize: 12, color: "#94a3b8", marginBottom: 4 }}>
                Pairing Code
              </label>
              <input
                className="input-field mono"
                value={code}
                onChange={(e) => setCode(e.target.value.toUpperCase())}
                placeholder="ABCD23"
                style={{ fontSize: 20, letterSpacing: "0.18em", fontWeight: 700 }}
              />
            </div>

            <div>
              <label style={{ display: "block", fontSize: 12, color: "#94a3b8", marginBottom: 4 }}>
                Device Name
              </label>
              <input
                className="input-field"
                value={deviceName}
                onChange={(e) => setDeviceName(e.target.value)}
              />
            </div>

            <div>
              <label style={{ display: "block", fontSize: 12, color: "#94a3b8", marginBottom: 4 }}>
                Device Category
              </label>
              <select
                className="input-field"
                value={category}
                onChange={(e) => setCategory(e.target.value as DeviceCategory)}
              >
                <option value="smartphone">Smartphone</option>
                <option value="tablet">Tablet</option>
                <option value="laptop">Laptop</option>
              </select>
            </div>

            {errorMsg && (
              <div style={{ fontSize: 12.5, color: "#fda4af" }}>{errorMsg}</div>
            )}

            <button type="submit" className="btn btn-primary" disabled={status === "connecting"}>
              <Link2 size={15} />
              {status === "connecting" ? "Authenticating..." : "Pair & Connect"}
            </button>
          </form>
        ) : (
          <div style={{ fontSize: 13.5, color: "#cbd5e1", lineHeight: 1.55 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 6, color: "#6ee7b7", fontWeight: 600, marginBottom: 6 }}>
              <ShieldCheck size={16} />
              Connected to {hostName}
            </div>
            This device now appears in the 3D Spatial Space on your PC. Select it with your hand and open your palm to beam screenshots right here.
          </div>
        )}
      </div>

      {/* Received screenshots */}
      <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        {received.map((item) => (
          <div key={item.transferId} className="glass-panel" style={{ padding: 14 }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 13, fontWeight: 600 }}>
                <CheckCircle2 size={15} color="#34d399" />
                {item.filename}
              </div>
              <span className="mono" style={{ fontSize: 11, color: "#94a3b8" }}>
                {(item.sizeBytes / 1024).toFixed(1)} KB
              </span>
            </div>
            <img
              src={item.dataUrl}
              alt={item.filename}
              style={{ width: "100%", borderRadius: 10, border: "1px solid rgba(120,165,255,0.2)", marginBottom: 10 }}
            />
            <div style={{ display: "flex", gap: 8 }}>
              <a
                className="btn btn-primary"
                href={item.dataUrl}
                download={item.filename}
                style={{ flex: 1, textDecoration: "none", fontSize: 13 }}
              >
                <Download size={14} />
                Save Screenshot
              </a>
              <a
                className="btn"
                href={item.dataUrl}
                target="_blank"
                rel="noreferrer"
                style={{ textDecoration: "none", fontSize: 13 }}
              >
                Open
              </a>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
