import { useRef } from "react";
import { useFrame } from "@react-three/fiber";
import { Html, RoundedBox } from "@react-three/drei";
import * as THREE from "three";
import type { DeviceCategory, DeviceInfo } from "../../types/airbridge";

interface SpatialDeviceNodeProps {
  device: DeviceInfo;
  targetPosition: [number, number, number];
  isHovered: boolean;
  isSelected: boolean;
  holdProgress: number;
  onPointerHover: (deviceId: string | null) => void;
  onSelectClick: (device: DeviceInfo) => void;
}

const CATEGORY_LABELS: Record<DeviceCategory, string> = {
  desktop_pc: "Desktop PC",
  laptop: "Laptop",
  smartphone: "Smartphone",
  tablet: "Tablet",
};

function DesktopPcMesh({
  accent,
  screenColor,
  isSelf,
}: {
  accent: string;
  screenColor: string;
  isSelf: boolean;
}) {
  return (
    <group scale={isSelf ? 1.14 : 1.0}>
      {/* Desk Mat */}
      <RoundedBox args={[1.5, 0.014, 0.78]} radius={0.006} position={[0, 0.008, 0.14]} receiveShadow>
        <meshStandardMaterial color="#0b1222" roughness={0.85} metalness={0.1} />
      </RoundedBox>
      {/* Wireless Keyboard */}
      <RoundedBox args={[0.66, 0.018, 0.22]} radius={0.006} position={[-0.08, 0.024, 0.28]} castShadow>
        <meshStandardMaterial color="#1e293b" metalness={0.6} roughness={0.35} />
      </RoundedBox>
      {/* Precision Mouse */}
      <RoundedBox args={[0.1, 0.024, 0.16]} radius={0.012} position={[0.38, 0.026, 0.28]} castShadow>
        <meshStandardMaterial color="#1e293b" metalness={0.55} roughness={0.3} />
      </RoundedBox>
      {/* Machined Aluminum Stand Base */}
      <RoundedBox args={[0.52, 0.026, 0.3]} radius={0.01} position={[0, 0.028, -0.04]} castShadow receiveShadow>
        <meshStandardMaterial color="#334155" metalness={0.85} roughness={0.22} />
      </RoundedBox>
      {/* Angled Stand Arm */}
      <mesh position={[0, 0.3, -0.1]} rotation={[0.1, 0, 0]} castShadow>
        <boxGeometry args={[0.075, 0.5, 0.045]} />
        <meshStandardMaterial color="#475569" metalness={0.88} roughness={0.2} />
      </mesh>
      {/* Ultra-Wide Display Chassis */}
      <RoundedBox args={[1.48, 0.84, 0.042]} radius={0.018} position={[0, 0.65, -0.04]} castShadow>
        <meshStandardMaterial color="#0f172a" metalness={0.72} roughness={0.26} />
      </RoundedBox>
      {/* OLED Screen Panel */}
      <mesh position={[0, 0.655, -0.017]}>
        <planeGeometry args={[1.41, 0.77]} />
        <meshStandardMaterial
          color={screenColor}
          emissive={accent}
          emissiveIntensity={isSelf ? 0.34 : 0.26}
          roughness={0.14}
          metalness={0.12}
        />
      </mesh>
      {/* Subtle Screen Top Status Bar */}
      <mesh position={[0, 1.0, -0.015]}>
        <planeGeometry args={[0.38, 0.018]} />
        <meshStandardMaterial color={accent} emissive={accent} emissiveIntensity={0.8} />
      </mesh>
      {/* Workstation Tower */}
      <RoundedBox args={[0.3, 0.74, 0.6]} radius={0.02} position={[0.98, 0.38, -0.06]} castShadow>
        <meshStandardMaterial color="#111827" metalness={0.78} roughness={0.28} />
      </RoundedBox>
      {/* Tower Front LED Accent */}
      <mesh position={[0.98, 0.38, 0.244]}>
        <boxGeometry args={[0.016, 0.56, 0.008]} />
        <meshStandardMaterial color={accent} emissive={accent} emissiveIntensity={0.95} />
      </mesh>
      {/* Central Hub Calibration Ring */}
      {isSelf && (
        <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.004, 0]}>
          <ringGeometry args={[1.05, 1.09, 64]} />
          <meshStandardMaterial color="#38bdf8" emissive="#38bdf8" emissiveIntensity={0.65} transparent opacity={0.45} side={THREE.DoubleSide} />
        </mesh>
      )}
    </group>
  );
}

function LaptopMesh({ accent, screenColor }: { accent: string; screenColor: string }) {
  return (
    <group>
      {/* Aluminum Unibody Base */}
      <RoundedBox args={[1.08, 0.034, 0.74]} radius={0.014} position={[0, 0.02, 0.08]} castShadow receiveShadow>
        <meshStandardMaterial color="#475569" metalness={0.86} roughness={0.22} />
      </RoundedBox>
      {/* Recessed Keyboard Well */}
      <mesh position={[0, 0.039, 0.0]}>
        <planeGeometry args={[0.88, 0.34]} />
        <meshStandardMaterial color="#0b1120" roughness={0.75} metalness={0.2} />
      </mesh>
      {/* Glass Trackpad */}
      <mesh position={[0, 0.039, 0.28]}>
        <planeGeometry args={[0.34, 0.17]} />
        <meshStandardMaterial color="#1e293b" metalness={0.45} roughness={0.25} />
      </mesh>
      {/* Hinged Display Assembly */}
      <group position={[0, 0.036, -0.27]} rotation={[-0.26, 0, 0]}>
        <RoundedBox args={[1.08, 0.69, 0.022]} radius={0.01} position={[0, 0.345, 0]} castShadow>
          <meshStandardMaterial color="#334155" metalness={0.86} roughness={0.22} />
        </RoundedBox>
        <mesh position={[0, 0.345, 0.013]}>
          <planeGeometry args={[1.01, 0.62]} />
          <meshStandardMaterial
            color={screenColor}
            emissive={accent}
            emissiveIntensity={0.28}
            roughness={0.14}
            metalness={0.1}
          />
        </mesh>
        {/* Webcam Notch */}
        <mesh position={[0, 0.64, 0.015]}>
          <boxGeometry args={[0.08, 0.018, 0.002]} />
          <meshStandardMaterial color="#020617" />
        </mesh>
      </group>
    </group>
  );
}

function SmartphoneMesh({ accent, screenColor }: { accent: string; screenColor: string }) {
  return (
    <group position={[0, 0.44, 0]} rotation={[-0.14, 0, 0]}>
      {/* Titanium Edge Frame */}
      <RoundedBox args={[0.38, 0.78, 0.042]} radius={0.032} castShadow receiveShadow>
        <meshStandardMaterial color="#475569" metalness={0.9} roughness={0.18} />
      </RoundedBox>
      {/* Edge-to-Edge OLED */}
      <mesh position={[0, 0, 0.023]}>
        <planeGeometry args={[0.34, 0.73]} />
        <meshStandardMaterial
          color={screenColor}
          emissive={accent}
          emissiveIntensity={0.32}
          roughness={0.1}
          metalness={0.1}
        />
      </mesh>
      {/* Dynamic Island */}
      <mesh position={[0, 0.32, 0.025]}>
        <boxGeometry args={[0.095, 0.022, 0.002]} />
        <meshStandardMaterial color="#020617" />
      </mesh>
      {/* Rear Camera Housing */}
      <RoundedBox args={[0.13, 0.14, 0.014]} radius={0.018} position={[-0.09, 0.26, -0.025]}>
        <meshStandardMaterial color="#1e293b" metalness={0.8} roughness={0.2} />
      </RoundedBox>
    </group>
  );
}

function TabletMesh({ accent, screenColor }: { accent: string; screenColor: string }) {
  return (
    <group position={[0, 0.45, 0]} rotation={[-0.2, 0, 0]}>
      {/* Aluminum Pro Slate */}
      <RoundedBox args={[0.92, 0.66, 0.032]} radius={0.024} castShadow receiveShadow>
        <meshStandardMaterial color="#475569" metalness={0.86} roughness={0.2} />
      </RoundedBox>
      {/* Pro Display */}
      <mesh position={[0, 0, 0.018]}>
        <planeGeometry args={[0.85, 0.59]} />
        <meshStandardMaterial
          color={screenColor}
          emissive={accent}
          emissiveIntensity={0.3}
          roughness={0.12}
          metalness={0.1}
        />
      </mesh>
      {/* Subtle Dock Bar */}
      <mesh position={[0, -0.26, 0.02]}>
        <planeGeometry args={[0.24, 0.014]} />
        <meshStandardMaterial color={accent} emissive={accent} emissiveIntensity={0.7} />
      </mesh>
    </group>
  );
}

export function SpatialDeviceNode({
  device,
  targetPosition,
  isHovered,
  isSelected,
  holdProgress,
  onPointerHover,
  onSelectClick,
}: SpatialDeviceNodeProps) {
  const groupRef = useRef<THREE.Group>(null);
  const ringRef = useRef<THREE.Mesh>(null);

  const active = isHovered || isSelected;
  const accent = !device.online
    ? "#475569"
    : device.is_self
      ? "#38bdf8"
      : active
        ? "#10b981"
        : "#60a5fa";
  const screenColor = device.online ? "#0b1b36" : "#0b1120";

  useFrame((_, delta) => {
    const g = groupRef.current;
    if (!g) return;
    const speed = Math.min(1, delta * 7.0);
    const targetY = targetPosition[1] + (active ? 0.2 : 0);
    g.position.x = THREE.MathUtils.lerp(g.position.x, targetPosition[0], speed);
    g.position.y = THREE.MathUtils.lerp(g.position.y, targetY, speed);
    g.position.z = THREE.MathUtils.lerp(g.position.z, targetPosition[2], speed);

    const targetScale = active ? 1.08 : 1.0;
    const s = THREE.MathUtils.lerp(g.scale.x, targetScale, speed);
    g.scale.setScalar(s);

    // Orient peripheral devices smoothly toward center [0, 0, 0]
    if (!device.is_self) {
      const angle = Math.atan2(-targetPosition[0], -targetPosition[2]);
      g.rotation.y = THREE.MathUtils.lerp(g.rotation.y, angle, speed);
    }

    if (ringRef.current) {
      ringRef.current.rotation.z += delta * (active ? 1.1 : 0.25);
    }
  });

  return (
    <group
      ref={groupRef}
      position={targetPosition}
      name={`device-${device.device_id}`}
      onPointerOver={(e) => {
        e.stopPropagation();
        if (!device.is_self && device.online) onPointerHover(device.device_id);
      }}
      onPointerOut={(e) => {
        e.stopPropagation();
        if (!device.is_self) onPointerHover(null);
      }}
      onClick={(e) => {
        e.stopPropagation();
        if (!device.is_self && device.online) onSelectClick(device);
      }}
    >
      {/* Subtle floor halo ring */}
      <mesh ref={ringRef} rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.006, 0]}>
        <ringGeometry args={[0.74, active ? 0.84 : 0.78, 56]} />
        <meshStandardMaterial
          color={accent}
          emissive={accent}
          emissiveIntensity={active ? 1.0 : 0.35}
          transparent
          opacity={device.online ? (active ? 0.88 : 0.42) : 0.16}
          side={THREE.DoubleSide}
        />
      </mesh>

      {device.device_category === "desktop_pc" && (
        <DesktopPcMesh accent={accent} screenColor={screenColor} isSelf={device.is_self} />
      )}
      {device.device_category === "laptop" && (
        <LaptopMesh accent={accent} screenColor={screenColor} />
      )}
      {device.device_category === "smartphone" && (
        <SmartphoneMesh accent={accent} screenColor={screenColor} />
      )}
      {device.device_category === "tablet" && (
        <TabletMesh accent={accent} screenColor={screenColor} />
      )}

      {/* Clean Floating Spatial Badge */}
      <Html position={[0, device.is_self ? 1.52 : 1.32, 0]} center distanceFactor={8} style={{ pointerEvents: "none" }}>
        <div
          style={{
            minWidth: 158,
            padding: "7px 12px",
            borderRadius: 10,
            background: active ? "rgba(7, 17, 36, 0.94)" : "rgba(5, 11, 24, 0.84)",
            border: `1px solid ${active ? "rgba(16, 185, 129, 0.68)" : "rgba(148, 163, 184, 0.24)"}`,
            boxShadow: active ? "0 8px 28px rgba(16, 185, 129, 0.22)" : "0 8px 22px rgba(2, 6, 16, 0.55)",
            color: "#f1f5f9",
            textAlign: "center",
            backdropFilter: "blur(12px)",
          }}
        >
          <div style={{ fontSize: 12.5, fontWeight: 600, whiteSpace: "nowrap" }}>
            {device.device_name} {device.is_self ? "(This PC)" : ""}
          </div>
          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              gap: 6,
              marginTop: 3,
              fontSize: 10.5,
              color: "#94a3b8",
            }}
          >
            <span
              style={{
                width: 6.5,
                height: 6.5,
                borderRadius: "50%",
                background: device.online ? "#10b981" : "#64748b",
              }}
            />
            <span>{CATEGORY_LABELS[device.device_category]}</span>
            <span>• {device.online ? "Online" : "Offline"}</span>
          </div>
          {active && !device.is_self && (
            <div style={{ marginTop: 5, fontSize: 10.5, color: "#6ee7b7", fontWeight: 600 }}>
              {holdProgress > 0
                ? `Confirming ${Math.round(holdProgress * 100)}%`
                : "Open palm to transfer"}
            </div>
          )}
        </div>
      </Html>
    </group>
  );
}
