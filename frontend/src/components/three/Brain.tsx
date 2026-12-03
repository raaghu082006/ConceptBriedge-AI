import { Canvas, useFrame } from '@react-three/fiber';
import { useEffect, useMemo, useRef, useState } from 'react';
import * as THREE from 'three';
import { detectSoftwareWebGL, isWebGLAvailable } from '../../utils/threeUtils';
import type { ThemeMode } from '../../utils/uiPreferences';

export interface BrainProps {
  theme: ThemeMode;
  reducedMotion: boolean;
}

function createHemisphereGeometry(side: -1 | 1, detail = 3): THREE.BufferGeometry {
  const geo = new THREE.IcosahedronGeometry(1.04, detail);
  const pos = geo.attributes.position;

  for (let i = 0; i < pos.count; i += 1) {
    let x = pos.getX(i);
    let y = pos.getY(i);
    let z = pos.getZ(i);

    const medial = x * side;
    if (medial < -0.18) {
      x = -side * 0.18 + (x + side * 0.18) * 0.14;
    }

    z *= 1.34;
    y *= 0.92;
    x *= 0.72;

    const fold =
      Math.sin(x * 7.8 + z * 5.2) * 0.048 +
      Math.cos(y * 6.9 - z * 4.6) * 0.036;
    const len = Math.sqrt(x * x + y * y + z * z) || 1;
    x += (x / len) * fold + side * 0.34;
    y += (y / len) * fold + 0.06;
    z += (z / len) * fold;

    pos.setXYZ(i, x, y, z);
  }

  geo.computeVertexNormals();
  return geo;
}

function NeuralEmittedParticles({
  count,
  reducedMotion,
}: {
  count: number;
  reducedMotion: boolean;
}) {
  const pointsRef = useRef<THREE.Points>(null);

  const { geometry, velocities, phases } = useMemo(() => {
    const positions = new Float32Array(count * 3);
    const vels = new Float32Array(count * 3);
    const ph = new Float32Array(count);

    for (let i = 0; i < count; i += 1) {
      const theta = ((i * 2.39996) % (Math.PI * 2));
      const phi = Math.acos(1 - (2 * ((i + 0.5) / count)));
      const r = 0.65 + (i % 7) * 0.24;

      positions[i * 3] = Math.sin(phi) * Math.cos(theta) * r;
      positions[i * 3 + 1] = Math.cos(phi) * r * 0.85;
      positions[i * 3 + 2] = Math.sin(phi) * Math.sin(theta) * r;

      const speed = 0.22 + (i % 5) * 0.06;
      vels[i * 3] = Math.sin(phi) * Math.cos(theta) * speed;
      vels[i * 3 + 1] = Math.cos(phi) * speed * 0.75 + 0.14;
      vels[i * 3 + 2] = Math.sin(phi) * Math.sin(theta) * speed;
      ph[i] = (i / count) * 3.0;
    }

    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    return { geometry: geo, velocities: vels, phases: ph };
  }, [count]);

  useEffect(() => {
    return () => {
      geometry.dispose();
    };
  }, [geometry]);

  useFrame((_, delta) => {
    if (reducedMotion || !pointsRef.current) return;
    const dt = Math.min(delta, 0.05);
    const posAttr = geometry.attributes.position as THREE.BufferAttribute;
    const arr = posAttr.array as Float32Array;

    for (let i = 0; i < count; i += 1) {
      phases[i] += dt * 0.55;
      const ix = i * 3;
      arr[ix] += velocities[ix] * dt;
      arr[ix + 1] += velocities[ix + 1] * dt;
      arr[ix + 2] += velocities[ix + 2] * dt;

      const distSq = arr[ix] * arr[ix] + arr[ix + 1] * arr[ix + 1] + arr[ix + 2] * arr[ix + 2];
      if (distSq > 9.6 || phases[i] > 3.2) {
        phases[i] = 0;
        const theta = ((i * 2.39996 + performance.now() * 0.0004) % (Math.PI * 2));
        const phi = Math.acos(1 - (2 * ((i + 0.5) / count)));
        const r = 0.45 + (i % 4) * 0.12;
        arr[ix] = Math.sin(phi) * Math.cos(theta) * r;
        arr[ix + 1] = Math.cos(phi) * r * 0.85;
        arr[ix + 2] = Math.sin(phi) * Math.sin(theta) * r;
      }
    }
    posAttr.needsUpdate = true;
  });

  return (
    <points ref={pointsRef} geometry={geometry}>
      <pointsMaterial
        color="#67e8f9"
        size={0.055}
        transparent
        opacity={0.78}
        depthWrite={false}
        blending={THREE.AdditiveBlending}
      />
    </points>
  );
}

function BrainMeshGroup({
  theme,
  reducedMotion,
  isSoftwareGl,
  pointerRef,
}: {
  theme: ThemeMode;
  reducedMotion: boolean;
  isSoftwareGl: boolean;
  pointerRef: { current: { x: number; y: number } };
}) {
  const brainGroupRef = useRef<THREE.Group>(null);
  const coreRef = useRef<THREE.Mesh>(null);
  const orbitGroupRef = useRef<THREE.Group>(null);
  const ring1Ref = useRef<THREE.Mesh>(null);
  const ring2Ref = useRef<THREE.Mesh>(null);
  const ring3Ref = useRef<THREE.Mesh>(null);
  const prismRef = useRef<THREE.Mesh>(null);
  const icoRef = useRef<THREE.Mesh>(null);
  const nodeRefs = useRef<Array<THREE.Mesh | null>>([]);

  const { leftGeo, rightGeo, nodeGeo, nodeData, networkGeo } = useMemo(() => {
    const detail = isSoftwareGl ? 2 : 3;
    const lGeo = createHemisphereGeometry(-1, detail);
    const rGeo = createHemisphereGeometry(1, detail);
    const nGeo = new THREE.SphereGeometry(0.068, 12, 12);

    const positions: THREE.Vector3[] = [];
    const data: Array<{ pos: [number, number, number]; color: string; emissive: string }> = [];
    const hubCount = 26;
    const palette = [
      { color: '#A8B5C4', emissive: '#536273' },
      { color: '#F0F3F6', emissive: '#536273' },
      { color: '#7D8D9E', emissive: '#394553' },
    ];

    for (let i = 0; i < hubCount; i += 1) {
      const phi = Math.acos(1 - (2 * (i + 0.5)) / hubCount);
      const theta = Math.PI * (1 + Math.sqrt(5)) * i;
      const radius = i < 15 ? 1.16 : 1.76 + (i % 3) * 0.22;
      const v = new THREE.Vector3(
        Math.sin(phi) * Math.cos(theta) * radius * 0.92,
        Math.cos(phi) * radius * 0.78 + 0.06,
        Math.sin(phi) * Math.sin(theta) * radius * 1.12
      );
      positions.push(v);
      const c = palette[i % palette.length];
      data.push({ pos: [v.x, v.y, v.z], color: c.color, emissive: c.emissive });
    }

    const lineCoords: number[] = [];
    for (let i = 0; i < positions.length; i += 1) {
      for (let j = i + 1; j < positions.length; j += 1) {
        if (positions[i].distanceTo(positions[j]) < 1.58) {
          lineCoords.push(
            positions[i].x,
            positions[i].y,
            positions[i].z,
            positions[j].x,
            positions[j].y,
            positions[j].z
          );
        }
      }
    }

    const netGeo = new THREE.BufferGeometry();
    netGeo.setAttribute('position', new THREE.Float32BufferAttribute(lineCoords, 3));

    return { leftGeo: lGeo, rightGeo: rGeo, nodeGeo: nGeo, nodeData: data, networkGeo: netGeo };
  }, [isSoftwareGl]);

  useEffect(() => {
    return () => {
      leftGeo.dispose();
      rightGeo.dispose();
      nodeGeo.dispose();
      networkGeo.dispose();
    };
  }, [leftGeo, rightGeo, nodeGeo, networkGeo]);

  useFrame((state) => {
    const t = state.clock.getElapsedTime();
    if (!brainGroupRef.current) return;

    if (!reducedMotion) {
      brainGroupRef.current.rotation.y = t * 0.24 + pointerRef.current.x * 0.28;
      brainGroupRef.current.rotation.x =
        Math.sin(t * 0.55) * 0.08 - pointerRef.current.y * 0.16;
      brainGroupRef.current.position.y = Math.sin(t * 0.9) * 0.12;

      if (coreRef.current) {
        coreRef.current.rotation.y = -t * 0.65;
        coreRef.current.rotation.x = t * 0.42;
        const pulse = 1 + Math.sin(t * 2.4) * 0.1;
        coreRef.current.scale.setScalar(pulse);
      }

      if (orbitGroupRef.current) orbitGroupRef.current.rotation.y = -t * 0.15;
      if (ring1Ref.current) ring1Ref.current.rotation.z = t * 0.18;
      if (ring2Ref.current) ring2Ref.current.rotation.z = -t * 0.14;
      if (ring3Ref.current) ring3Ref.current.rotation.x = Math.PI / 2.2 + Math.sin(t * 0.4) * 0.12;
      if (prismRef.current) {
        prismRef.current.rotation.x = t * 0.8;
        prismRef.current.rotation.y = t * 0.6;
      }
      if (icoRef.current) icoRef.current.rotation.y = -t * 0.7;

      for (let i = 0; i < nodeRefs.current.length; i += 1) {
        const mesh = nodeRefs.current[i];
        if (!mesh) continue;
        const s = 0.84 + 0.3 * Math.sin(t * 2.2 + i * 0.68);
        mesh.scale.setScalar(s);
      }
    } else {
      brainGroupRef.current.rotation.y = 0.42;
      brainGroupRef.current.rotation.x = 0.06;
    }
  });

  const isDark = theme === 'dark';

  return (
    <>
      <ambientLight intensity={0.9} color="#CBD5E1" />
      <directionalLight position={[4, 5, 6]} intensity={2.2} color="#F0F3F6" />
      <directionalLight position={[-5, -2, 4]} intensity={1.6} color="#A8B5C4" />
      <pointLight position={[0, 1.4, 2.6]} intensity={2.0} distance={16} color="#A8B5C4" />
      <pointLight position={[0, 0, 0]} intensity={1.4} distance={6} color="#F0F3F6" />

      <group ref={brainGroupRef}>
        {/* Precision Charcoal & Cool Steel Brain Hemispheres */}
        <mesh geometry={leftGeo}>
          <meshPhysicalMaterial
            color={isDark ? '#536273' : '#64748B'}
            emissive="#252D37"
            emissiveIntensity={0.48}
            roughness={0.18}
            metalness={0.22}
            clearcoat={0.9}
            clearcoatRoughness={0.14}
            transparent
            transmission={isSoftwareGl ? 0 : 0.55}
            thickness={0.85}
            ior={1.45}
            opacity={isSoftwareGl ? 0.38 : 0.86}
          />
        </mesh>
        <mesh geometry={rightGeo}>
          <meshPhysicalMaterial
            color={isDark ? '#536273' : '#64748B'}
            emissive="#252D37"
            emissiveIntensity={0.48}
            roughness={0.18}
            metalness={0.22}
            clearcoat={0.9}
            clearcoatRoughness={0.14}
            transparent
            transmission={isSoftwareGl ? 0 : 0.55}
            thickness={0.85}
            ior={1.45}
            opacity={isSoftwareGl ? 0.38 : 0.86}
          />
        </mesh>

        {/* Fine Silver Cortical Wireframe Mesh */}
        <mesh geometry={leftGeo} scale={1.016}>
          <meshBasicMaterial
            color="#A8B5C4"
            wireframe
            transparent
            opacity={isDark ? 0.32 : 0.25}
          />
        </mesh>
        <mesh geometry={rightGeo} scale={1.016}>
          <meshBasicMaterial
            color="#A8B5C4"
            wireframe
            transparent
            opacity={isDark ? 0.32 : 0.25}
          />
        </mesh>

        {/* Inner Core */}
        <mesh ref={coreRef} position={[0, 0.05, 0]}>
          <octahedronGeometry args={[0.46, 1]} />
          <meshStandardMaterial
            color="#F0F3F6"
            emissive="#A8B5C4"
            emissiveIntensity={0.95}
            roughness={0.22}
            metalness={0.55}
          />
        </mesh>

        {/* Knowledge Hub Nodes */}
        {nodeData.map((node, idx) => (
          <mesh
            key={idx}
            ref={(el) => {
              nodeRefs.current[idx] = el;
            }}
            geometry={nodeGeo}
            position={node.pos}
          >
            <meshStandardMaterial
              color={node.color}
              emissive={node.emissive}
              emissiveIntensity={0.9}
              roughness={0.25}
              metalness={0.4}
            />
          </mesh>
        ))}

        {/* Synaptic Neural Network Connections */}
        <lineSegments geometry={networkGeo}>
          <lineBasicMaterial color="#A8B5C4" transparent opacity={0.42} />
        </lineSegments>

        {/* Continuous Subtle Particle Emission */}
        <NeuralEmittedParticles
          count={isSoftwareGl ? 90 : 150}
          reducedMotion={reducedMotion}
        />
      </group>

      {/* Outer Orbital Knowledge Rings & Floating Geometric Solids */}
      <group ref={orbitGroupRef}>
        <mesh ref={ring1Ref} rotation={[Math.PI / 3, 0.35, 0]}>
          <torusGeometry args={[2.38, 0.016, 10, 72]} />
          <meshBasicMaterial color="#536273" transparent opacity={0.55} />
        </mesh>
        <mesh ref={ring2Ref} rotation={[-Math.PI / 3.4, -0.5, 0.25]}>
          <torusGeometry args={[2.76, 0.013, 10, 84]} />
          <meshBasicMaterial color="#A8B5C4" transparent opacity={0.38} />
        </mesh>
        <mesh ref={ring3Ref} rotation={[Math.PI / 2.2, 0.2, -0.4]}>
          <torusGeometry args={[3.05, 0.008, 8, 72]} />
          <meshBasicMaterial color="#394553" transparent opacity={0.42} />
        </mesh>

        <mesh ref={prismRef} position={[2.35, 0.62, -0.4]}>
          <octahedronGeometry args={[0.17, 0]} />
          <meshStandardMaterial
            color="#F0F3F6"
            emissive="#536273"
            emissiveIntensity={0.65}
            roughness={0.22}
            metalness={0.6}
          />
        </mesh>

        <mesh ref={icoRef} position={[-2.32, -0.55, 0.5]}>
          <icosahedronGeometry args={[0.19, 0]} />
          <meshStandardMaterial
            color="#A8B5C4"
            emissive="#394553"
            emissiveIntensity={0.6}
            wireframe
          />
        </mesh>
      </group>
    </>
  );
}

export function Brain({ theme, reducedMotion }: BrainProps) {
  const [webglOk, setWebglOk] = useState<boolean>(() => isWebGLAvailable());
  const pointerRef = useRef({ x: 0, y: 0 });
  const containerRef = useRef<HTMLDivElement>(null);

  const isSoftwareGl = useMemo(() => {
    if (typeof document === 'undefined' || !webglOk) return false;
    try {
      const c = document.createElement('canvas');
      const gl =
        (c.getContext('webgl2') as WebGL2RenderingContext | null) ||
        (c.getContext('webgl') as WebGLRenderingContext | null);
      return gl ? detectSoftwareWebGL(gl) : false;
    } catch {
      return false;
    }
  }, [webglOk]);

  if (!webglOk) {
    return (
      <div className="w-full h-full flex items-center justify-center p-8">
        <svg
          viewBox="0 0 360 300"
          className="w-full max-w-sm h-auto"
          aria-label="3D neural intelligence illustration"
        >
          <defs>
            <radialGradient id="brain-fallback-glow" cx="50%" cy="50%" r="50%">
              <stop offset="0%" stopColor="#A8B5C4" stopOpacity="0.32" />
              <stop offset="60%" stopColor="#536273" stopOpacity="0.18" />
              <stop offset="100%" stopColor="#171B21" stopOpacity="0" />
            </radialGradient>
          </defs>
          <circle cx="180" cy="150" r="128" fill="url(#brain-fallback-glow)" />
          <ellipse
            cx="180"
            cy="150"
            rx="112"
            ry="44"
            transform="rotate(-18 180 150)"
            fill="none"
            stroke="#536273"
            strokeOpacity="0.55"
            strokeWidth="1.5"
          />
          <ellipse
            cx="180"
            cy="150"
            rx="126"
            ry="52"
            transform="rotate(24 180 150)"
            fill="none"
            stroke="#A8B5C4"
            strokeOpacity="0.4"
            strokeWidth="1.5"
          />
          <path
            d="M174 88C136 82 104 108 102 146C100 176 116 196 138 206C136 220 148 232 168 230C174 229 178 224 178 216Z"
            fill="#252D37"
            fillOpacity="0.55"
            stroke="#A8B5C4"
            strokeWidth="1.8"
          />
          <path
            d="M186 88C224 82 256 108 258 146C260 176 244 196 222 206C224 220 212 232 192 230C186 229 182 224 182 216Z"
            fill="#394553"
            fillOpacity="0.55"
            stroke="#F0F3F6"
            strokeWidth="1.8"
          />
          <line x1="130" y1="132" x2="180" y2="152" stroke="#A8B5C4" strokeWidth="1.5" />
          <line x1="230" y1="132" x2="180" y2="152" stroke="#A8B5C4" strokeWidth="1.5" />
          <line x1="145" y1="184" x2="180" y2="152" stroke="#536273" strokeWidth="1.5" />
          <line x1="215" y1="184" x2="180" y2="152" stroke="#536273" strokeWidth="1.5" />
          <circle cx="180" cy="152" r="8" fill="#F0F3F6" />
          <circle cx="130" cy="132" r="5" fill="#A8B5C4" />
          <circle cx="230" cy="132" r="5" fill="#A8B5C4" />
          <circle cx="145" cy="184" r="5" fill="#536273" />
          <circle cx="215" cy="184" r="5" fill="#536273" />
        </svg>
      </div>
    );
  }

  return (
    <div
      ref={containerRef}
      data-testid="login-3d-brain"
      className="w-full h-full min-h-[340px] relative select-none"
      aria-label="Interactive 3D neural intelligence brain"
      onPointerMove={(e) => {
        const el = containerRef.current;
        if (!el) return;
        const rect = el.getBoundingClientRect();
        if (!rect.width || !rect.height) return;
        pointerRef.current.x = ((e.clientX - rect.left) / rect.width - 0.5) * 2;
        pointerRef.current.y = ((e.clientY - rect.top) / rect.height - 0.5) * 2;
      }}
    >
      <Canvas
        dpr={isSoftwareGl ? 1 : [1, 2]}
        camera={{ position: [0, 0.32, 6.1], fov: 42 }}
        gl={{
          antialias: !isSoftwareGl,
          alpha: true,
          powerPreference: 'high-performance',
          toneMapping: THREE.ACESFilmicToneMapping,
          toneMappingExposure: 1.16,
        }}
        onCreated={({ gl }) => {
          gl.outputColorSpace = THREE.SRGBColorSpace;
        }}
        onError={() => setWebglOk(false)}
      >
        <BrainMeshGroup
          theme={theme}
          reducedMotion={reducedMotion}
          isSoftwareGl={isSoftwareGl}
          pointerRef={pointerRef}
        />
      </Canvas>
    </div>
  );
}

export default Brain;
