import { useEffect, useMemo, useRef, useState } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { ContactShadows, Grid, Line, OrbitControls } from "@react-three/drei";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import * as THREE from "three";
import { ArrowLeft, Box, CheckCircle2, Hand, Link2, RotateCcw, Send } from "lucide-react";
import { SpatialDeviceNode } from "./DeviceModels";
import { TransferBeam } from "./TransferBeam";
import { api } from "../../services/api";
import type {
  DeviceInfo,
  PendingScreenshotMeta,
  TransferProgressEvent,
  VisionFrameState,
} from "../../types/airbridge";

interface SpatialSceneProps {
  devices: DeviceInfo[];
  localPending: PendingScreenshotMeta[];
  activeTransferId: string | null;
  onSelectTransferId: (id: string) => void;
  selectedDeviceId: string | null;
  onHoverDevice: (deviceId: string | null) => void;
  vision: VisionFrameState;
  outgoingBanner: TransferProgressEvent | null;
  onExit3D: () => void;
  onGoToPairing: () => void;
  onToast: (kind: "info" | "success" | "warning" | "error", text: string) => void;
}

function computeDevicePositions(devices: DeviceInfo[]): Map<string, [number, number, number]> {
  const map = new Map<string, [number, number, number]>();
  const selfDev = devices.find((d) => d.is_self);
  if (selfDev) {
    map.set(selfDev.device_id, [0, 0, 0]);
  }
  const remotes = devices.filter((d) => !d.is_self);
  const count = remotes.length;
  if (count === 0) return map;

  const radius = count <= 2 ? 3.2 : count <= 4 ? 3.65 : 4.25;
  remotes.forEach((dev, idx) => {
    const angle =
      count === 1
        ? 0
        : -Math.PI * 0.7 + (idx / Math.max(1, count - 1)) * (Math.PI * 1.4);
    const x = Math.sin(angle) * radius;
    const z = -Math.cos(angle) * radius * 0.84 + 0.35;
    map.set(dev.device_id, [x, 0, z]);
  });
  return map;
}

function SmoothCameraRig({
  selectedPos,
  resetSignal,
  controlsRef,
}: {
  selectedPos: [number, number, number] | null;
  resetSignal: number;
  controlsRef: React.RefObject<OrbitControlsImpl | null>;
}) {
  const { camera } = useThree();
  const desiredTarget = useMemo(() => new THREE.Vector3(0, 0.35, 0), []);
  const desiredCam = useMemo(() => new THREE.Vector3(0, 3.25, 6.6), []);

  useEffect(() => {
    if (resetSignal > 0) {
      desiredTarget.set(0, 0.35, 0);
      desiredCam.set(0, 3.25, 6.6);
    }
  }, [resetSignal, desiredTarget, desiredCam]);

  useFrame((_, delta) => {
    const ctrl = controlsRef.current;
    if (!ctrl) return;
    if (selectedPos) {
      desiredTarget.set(selectedPos[0] * 0.25, 0.38, selectedPos[2] * 0.2);
    } else {
      desiredTarget.set(0, 0.35, 0);
    }
    ctrl.target.lerp(desiredTarget, Math.min(1, delta * 3.5));
    if (resetSignal > 0) {
      camera.position.lerp(desiredCam, Math.min(1, delta * 3.5));
    }
    ctrl.update();
  });

  return null;
}

interface HandRaycasterProps {
  vision: VisionFrameState;
  devices: DeviceInfo[];
  positions: Map<string, [number, number, number]>;
  selectedDeviceId: string | null;
  onHoverDevice: (deviceId: string | null) => void;
}

function HandSpatialRaycaster({
  vision,
  devices,
  positions,
  selectedDeviceId,
  onHoverDevice,
}: HandRaycasterProps) {
  const { camera, scene } = useThree();
  const raycaster = useMemo(() => new THREE.Raycaster(), []);
  const ndc = useMemo(() => new THREE.Vector2(), []);
  const projVec = useMemo(() => new THREE.Vector3(), []);
  const lastReportedRef = useRef<string | null>(selectedDeviceId);

  useEffect(() => {
    lastReportedRef.current = selectedDeviceId;
  }, [selectedDeviceId]);

  useFrame(() => {
    if (!vision.hand_detected) return;

    const ndcX = vision.cursor_x * 2 - 1;
    const ndcY = -(vision.cursor_y * 2 - 1);
    ndc.set(ndcX, ndcY);

    let hitDeviceId: string | null = null;

    raycaster.setFromCamera(ndc, camera);
    const remoteGroups: THREE.Object3D[] = [];
    for (const dev of devices) {
      if (dev.is_self || !dev.online) continue;
      const obj = scene.getObjectByName(`device-${dev.device_id}`);
      if (obj) remoteGroups.push(obj);
    }

    if (remoteGroups.length > 0) {
      const hits = raycaster.intersectObjects(remoteGroups, true);
      if (hits.length > 0) {
        let cur: THREE.Object3D | null = hits[0].object;
        while (cur) {
          if (cur.name && cur.name.startsWith("device-")) {
            hitDeviceId = cur.name.slice("device-".length);
            break;
          }
          cur = cur.parent;
        }
      }
    }

    // Generous screen-space proximity snap for effortless imperfect hand tracking
    if (!hitDeviceId) {
      let bestDist = 0.25;
      for (const dev of devices) {
        if (dev.is_self || !dev.online) continue;
        const pos = positions.get(dev.device_id);
        if (!pos) continue;
        projVec.set(pos[0], pos[1] + 0.48, pos[2]).project(camera);
        if (projVec.z > 1) continue;
        const d = Math.hypot(projVec.x - ndcX, projVec.y - ndcY);
        if (d < bestDist) {
          bestDist = d;
          hitDeviceId = dev.device_id;
        }
      }
    }

    if (hitDeviceId !== lastReportedRef.current) {
      lastReportedRef.current = hitDeviceId;
      onHoverDevice(hitDeviceId);
    }
  });

  return null;
}

export function SpatialScene({
  devices,
  localPending,
  activeTransferId,
  onSelectTransferId,
  selectedDeviceId,
  onHoverDevice,
  vision,
  outgoingBanner,
  onExit3D,
  onGoToPairing,
  onToast,
}: SpatialSceneProps) {
  const [sending, setSending] = useState(false);
  const [resetSignal, setResetSignal] = useState(0);
  const controlsRef = useRef<OrbitControlsImpl | null>(null);

  const positions = useMemo(() => computeDevicePositions(devices), [devices]);
  const remoteDevices = useMemo(() => devices.filter((d) => !d.is_self), [devices]);

  const effectiveTransfer = useMemo(() => {
    if (activeTransferId) {
      const found = localPending.find((m) => m.transfer_id === activeTransferId);
      if (found) return found;
    }
    return localPending[localPending.length - 1] || null;
  }, [activeTransferId, localPending]);

  useEffect(() => {
    if (effectiveTransfer && effectiveTransfer.transfer_id !== activeTransferId) {
      onSelectTransferId(effectiveTransfer.transfer_id);
    }
  }, [effectiveTransfer, activeTransferId, onSelectTransferId]);

  const selectedDevice = useMemo(
    () => devices.find((d) => d.device_id === selectedDeviceId) || null,
    [devices, selectedDeviceId]
  );

  const selectedPos = useMemo(
    () => (selectedDeviceId ? positions.get(selectedDeviceId) || null : null),
    [positions, selectedDeviceId]
  );

  const triggerManualTransfer = async (targetDev: DeviceInfo) => {
    if (!effectiveTransfer) {
      onToast("warning", "No pending screenshot to send. Capture one first.");
      return;
    }
    if (!targetDev.online) {
      onToast("warning", `${targetDev.device_name} is offline.`);
      return;
    }
    setSending(true);
    try {
      await api.triggerWorkflowA(effectiveTransfer.transfer_id, targetDev.device_id);
    } catch (err) {
      onToast("error", err instanceof Error ? err.message : "Transfer failed");
    } finally {
      setSending(false);
    }
  };

  const activeBeamTargetPos = useMemo(() => {
    if (
      outgoingBanner &&
      (outgoingBanner.status === "transferring" || outgoingBanner.status === "delivered") &&
      Date.now() / 1000 - outgoingBanner.timestamp < 5.0
    ) {
      return positions.get(outgoingBanner.target_device_id) || null;
    }
    return null;
  }, [outgoingBanner, positions]);

  return (
    <div className="spatial-wrapper">
      <Canvas
        shadows
        dpr={[1, 1.75]}
        camera={{ position: [0, 3.25, 6.6], fov: 44, near: 0.1, far: 100 }}
      >
        <color attach="background" args={["#040814"]} />
        <fog attach="fog" args={["#040814", 9, 24]} />

        {/* Studio key + rim lighting */}
        <ambientLight intensity={0.46} color="#cbd5e1" />
        <directionalLight
          position={[4.5, 7.5, 5.5]}
          intensity={1.3}
          color="#e0f2fe"
          castShadow
          shadow-mapSize={[1024, 1024]}
        />
        <pointLight position={[-4.5, 3.2, -3.5]} intensity={0.85} color="#3b82f6" />
        <pointLight position={[3.5, 2.5, 3.2]} intensity={0.7} color="#38bdf8" />

        {/* Floor & Orbital Guides */}
        <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.01, 0]} receiveShadow>
          <circleGeometry args={[12.5, 64]} />
          <meshStandardMaterial color="#050b18" roughness={0.68} metalness={0.32} />
        </mesh>
        <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.002, 0]}>
          <ringGeometry args={[3.25, 3.28, 96]} />
          <meshBasicMaterial color="#38bdf8" transparent opacity={0.14} side={THREE.DoubleSide} />
        </mesh>
        <Grid
          args={[18, 18]}
          position={[0, 0.001, 0]}
          cellSize={0.8}
          cellThickness={0.45}
          cellColor="#0f2347"
          sectionSize={3.2}
          sectionThickness={0.9}
          sectionColor="#1e3a6e"
          fadeDistance={14}
          infiniteGrid
        />
        <ContactShadows position={[0, 0.004, 0]} opacity={0.46} scale={14} blur={2.4} far={4} />

        {/* Subtle floor connection links to online paired devices */}
        {remoteDevices.map((dev) => {
          const pos = positions.get(dev.device_id);
          if (!pos) return null;
          const isSel = selectedDeviceId === dev.device_id;
          return (
            <Line
              key={`link-${dev.device_id}`}
              points={[
                [0, 0.015, 0],
                [pos[0], 0.015, pos[2]],
              ]}
              color={isSel ? "#10b981" : dev.online ? "#38bdf8" : "#334155"}
              lineWidth={isSel ? 2 : 1}
              transparent
              opacity={isSel ? 0.65 : dev.online ? 0.22 : 0.1}
              dashed={!isSel}
              dashSize={0.22}
              gapSize={0.14}
            />
          );
        })}

        <HandSpatialRaycaster
          vision={vision}
          devices={devices}
          positions={positions}
          selectedDeviceId={selectedDeviceId}
          onHoverDevice={onHoverDevice}
        />

        <SmoothCameraRig
          selectedPos={selectedPos}
          resetSignal={resetSignal}
          controlsRef={controlsRef}
        />

        {devices.map((dev) => {
          const pos = positions.get(dev.device_id) || [0, 0, 0];
          const isHovered = !dev.is_self && selectedDeviceId === dev.device_id;
          return (
            <SpatialDeviceNode
              key={dev.device_id}
              device={dev}
              targetPosition={pos}
              isHovered={isHovered}
              isSelected={isHovered}
              holdProgress={isHovered ? vision.hold_progress : 0}
              onPointerHover={(id) => {
                if (!vision.hand_detected) onHoverDevice(id);
              }}
              onSelectClick={(d) => triggerManualTransfer(d)}
            />
          );
        })}

        {activeBeamTargetPos && outgoingBanner && (
          <TransferBeam
            from={[0, 0, 0]}
            to={activeBeamTargetPos}
            progressPct={outgoingBanner.progress_pct}
          />
        )}

        <OrbitControls
          ref={controlsRef}
          enablePan={false}
          enableDamping
          dampingFactor={0.07}
          minDistance={3.6}
          maxDistance={10.5}
          minPolarAngle={0.35}
          maxPolarAngle={Math.PI / 2.25}
        />
      </Canvas>

      {/* Top-left HUD: Active pending screenshot & queue picker */}
      <div
        className="glass-panel"
        style={{
          position: "absolute",
          top: 16,
          left: 16,
          width: 316,
          padding: 13,
          zIndex: 20,
        }}
      >
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 9 }}>
          <span style={{ fontSize: 12.5, fontWeight: 600, display: "flex", alignItems: "center", gap: 6 }}>
            <Box size={15} color="#38bdf8" />
            Spatial Device Space
          </span>
          <div style={{ display: "flex", gap: 6 }}>
            <button
              type="button"
              className="btn"
              onClick={() => setResetSignal((n) => n + 1)}
              title="Reset camera view"
              style={{ minHeight: 28, padding: "4px 8px", fontSize: 11.5 }}
            >
              <RotateCcw size={12} />
            </button>
            <button
              type="button"
              className="btn"
              onClick={onExit3D}
              style={{ minHeight: 28, padding: "4px 10px", fontSize: 11.5 }}
            >
              <ArrowLeft size={13} />
              Exit
            </button>
          </div>
        </div>

        {effectiveTransfer ? (
          <div>
            <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
              <img
                src={effectiveTransfer.thumbnail_b64}
                alt={effectiveTransfer.filename}
                style={{
                  width: 78,
                  height: 50,
                  borderRadius: 8,
                  objectFit: "cover",
                  border: "1px solid rgba(56, 189, 248, 0.3)",
                }}
              />
              <div style={{ minWidth: 0, flex: 1 }}>
                <div style={{ fontSize: 12.5, fontWeight: 600 }}>
                  Capture #{String(effectiveTransfer.capture_index).padStart(3, "0")}
                </div>
                <div className="mono" style={{ fontSize: 11, color: "#94a3b8" }}>
                  {(effectiveTransfer.size_bytes / 1024).toFixed(1)} KB • {effectiveTransfer.width}×{effectiveTransfer.height}
                </div>
              </div>
            </div>

            {localPending.length > 1 && (
              <div style={{ display: "flex", gap: 5, marginTop: 9, flexWrap: "wrap" }}>
                {localPending.map((item) => {
                  const active = item.transfer_id === effectiveTransfer.transfer_id;
                  return (
                    <button
                      key={item.transfer_id}
                      type="button"
                      onClick={() => onSelectTransferId(item.transfer_id)}
                      className={`btn ${active ? "btn-primary" : ""}`}
                      style={{ minHeight: 26, padding: "3px 8px", fontSize: 11 }}
                    >
                      #{String(item.capture_index).padStart(3, "0")}
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        ) : (
          <div style={{ fontSize: 12, color: "#94a3b8", lineHeight: 1.45 }}>
            No pending screenshots queued. Close your palm into a fist or capture from Dashboard.
          </div>
        )}
      </div>

      {/* Empty remote devices prompt */}
      {remoteDevices.length === 0 && (
        <div
          className="glass-panel-glow"
          style={{
            position: "absolute",
            top: "50%",
            left: "50%",
            transform: "translate(-50%, -50%)",
            padding: 24,
            maxWidth: 380,
            textAlign: "center",
            zIndex: 22,
          }}
        >
          <div style={{ fontSize: 16, fontWeight: 600, marginBottom: 6 }}>
            No Remote Devices Paired
          </div>
          <p style={{ margin: "0 0 14px", fontSize: 13, color: "#94a3b8" }}>
            Pair another PC, laptop, smartphone, or tablet to arrange it around this workstation and transfer screenshots.
          </p>
          <button type="button" className="btn btn-primary" onClick={onGoToPairing}>
            <Link2 size={15} />
            Pair a Device
          </button>
        </div>
      )}

      {/* Bottom interaction & transfer status bar */}
      <div
        className="glass-panel"
        style={{
          position: "absolute",
          bottom: 18,
          left: "50%",
          transform: "translateX(-50%)",
          width: "min(690px, calc(100vw - 32px))",
          padding: "12px 16px",
          zIndex: 20,
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 12,
          flexWrap: "wrap",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <Hand size={18} color={vision.hand_detected ? "#10b981" : "#38bdf8"} />
          <div>
            <div style={{ fontSize: 12.5, fontWeight: 600 }}>
              {selectedDevice
                ? `Selected: ${selectedDevice.device_name}`
                : "Aim air cursor (or click) to select a destination device"}
            </div>
            <div style={{ fontSize: 11.5, color: "#94a3b8" }}>
              {selectedDevice
                ? vision.hold_progress > 0
                  ? `Confirming transfer (${Math.round(vision.hold_progress * 100)}%)`
                  : "Open your palm steadily to beam the screenshot"
                : `${remoteDevices.filter((d) => d.online).length} online destination device(s) available`}
            </div>
          </div>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          {outgoingBanner && Date.now() / 1000 - outgoingBanner.timestamp < 8 && (
            <span className="badge badge-cyan mono">
              {outgoingBanner.status === "delivered" ? (
                <>
                  <CheckCircle2 size={13} color="#10b981" /> Delivered
                </>
              ) : (
                `${Math.round(outgoingBanner.progress_pct)}%`
              )}
            </span>
          )}
          {selectedDevice && effectiveTransfer && (
            <button
              type="button"
              className="btn btn-primary"
              disabled={sending || !selectedDevice.online}
              onClick={() => triggerManualTransfer(selectedDevice)}
              style={{ minHeight: 36, padding: "7px 14px", fontSize: 12.5 }}
            >
              <Send size={14} />
              {sending ? "Sending..." : `Send to ${selectedDevice.device_name}`}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
