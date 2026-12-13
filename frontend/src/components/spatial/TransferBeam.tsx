import { useMemo, useRef } from "react";
import { useFrame } from "@react-three/fiber";
import * as THREE from "three";

interface TransferBeamProps {
  from: [number, number, number];
  to: [number, number, number];
  progressPct: number;
}

export function TransferBeam({ from, to, progressPct }: TransferBeamProps) {
  const pulseRef = useRef<THREE.Mesh>(null);

  const curve = useMemo(() => {
    const start = new THREE.Vector3(from[0], from[1] + 0.58, from[2]);
    const end = new THREE.Vector3(to[0], to[1] + 0.52, to[2]);
    const mid = start.clone().add(end).multiplyScalar(0.5);
    mid.y += 1.35;
    return new THREE.QuadraticBezierCurve3(start, mid, end);
  }, [from, to]);

  const tubeGeometry = useMemo(() => new THREE.TubeGeometry(curve, 36, 0.018, 8, false), [curve]);

  useFrame(({ clock }) => {
    if (!pulseRef.current) return;
    const t = (clock.getElapsedTime() * 0.9) % 1;
    const pos = curve.getPointAt(t);
    pulseRef.current.position.copy(pos);
  });

  return (
    <group>
      <mesh geometry={tubeGeometry}>
        <meshStandardMaterial
          color="#38bdf8"
          emissive="#38bdf8"
          emissiveIntensity={0.85}
          transparent
          opacity={0.48 + (progressPct / 100) * 0.36}
        />
      </mesh>
      <mesh ref={pulseRef}>
        <sphereGeometry args={[0.072, 16, 16]} />
        <meshStandardMaterial color="#6ee7b7" emissive="#10b981" emissiveIntensity={1.35} />
      </mesh>
    </group>
  );
}
