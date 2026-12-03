import { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { createStudioRenderer, isWebGLAvailable } from '../../utils/threeUtils';

interface AuthTransition3DProps {
  reducedMotion?: boolean;
  variant?: 'welcome' | 'goodbye';
}

export default function AuthTransition3D({
  reducedMotion = false,
  variant = 'welcome',
}: AuthTransition3DProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [webglOk, setWebglOk] = useState<boolean>(() => isWebGLAvailable());

  useEffect(() => {
    const container = containerRef.current;
    if (!container || !isWebGLAvailable()) {
      setWebglOk(false);
      return;
    }

    let cancelLoop: (() => void) | null = null;
    let studio: ReturnType<typeof createStudioRenderer> | null = null;
    let resizeObs: ResizeObserver | null = null;
    let disposed = false;

    try {
      const scene = new THREE.Scene();
      const camera = new THREE.PerspectiveCamera(
        42,
        Math.max(1, container.clientWidth) / Math.max(1, container.clientHeight),
        0.1,
        50
      );
      camera.position.set(0, 0.2, 5.2);

      studio = createStudioRenderer(container, scene, { alpha: true });
      const { renderer, afterDraw } = studio;

      scene.add(new THREE.AmbientLight(0xdbeafe, 0.9));
      const key = new THREE.DirectionalLight(0x35bfa0, 1.5);
      key.position.set(3, 4, 5);
      scene.add(key);

      const group = new THREE.Group();
      scene.add(group);

      // Subtle silver & teal orbital rings
      const ring1 = new THREE.Mesh(
        new THREE.TorusGeometry(1.75, 0.015, 10, 72),
        new THREE.MeshBasicMaterial({ color: 0x55c7b0, transparent: true, opacity: 0.45 })
      );
      ring1.rotation.set(Math.PI / 3, 0.4, 0);
      group.add(ring1);

      const ring2 = new THREE.Mesh(
        new THREE.TorusGeometry(2.2, 0.012, 10, 72),
        new THREE.MeshBasicMaterial({ color: 0xa8b5c4, transparent: true, opacity: 0.35 })
      );
      ring2.rotation.set(-Math.PI / 3.5, -0.5, 0.2);
      group.add(ring2);

      // Subtle floating knowledge nodes
      const nodeGeo = new THREE.SphereGeometry(0.065, 12, 12);
      const count = 18;
      const nodes: THREE.Mesh[] = [];
      for (let i = 0; i < count; i += 1) {
        const theta = (i / count) * Math.PI * 2;
        const r = i % 2 === 0 ? 1.75 : 2.2;
        const mat = new THREE.MeshStandardMaterial({
          color: i % 3 === 0 ? 0x55c7b0 : 0xa8b5c4,
          emissive: i % 3 === 0 ? 0x1e6b5c : 0x394553,
          emissiveIntensity: 0.65,
          roughness: 0.25,
        });
        const m = new THREE.Mesh(nodeGeo, mat);
        m.position.set(
          Math.cos(theta) * r,
          Math.sin(theta * 2) * 0.55,
          Math.sin(theta) * r * 0.7
        );
        group.add(m);
        nodes.push(m);
      }

      // Soft particle cloud
      const pCount = 70;
      const positions = new Float32Array(pCount * 3);
      for (let i = 0; i < pCount; i += 1) {
        positions[i * 3] = (Math.sin(i * 1.7) * 2.8);
        positions[i * 3 + 1] = (Math.cos(i * 2.3) * 1.6);
        positions[i * 3 + 2] = (Math.sin(i * 3.1) * 1.8);
      }
      const pGeo = new THREE.BufferGeometry();
      pGeo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
      const pMat = new THREE.PointsMaterial({
        color: variant === 'welcome' ? 0x55c7b0 : 0xa8b5c4,
        size: 0.045,
        transparent: true,
        opacity: 0.65,
      });
      const points = new THREE.Points(pGeo, pMat);
      group.add(points);

      const clock = new THREE.Clock();
      const renderLoop = () => {
        if (disposed) return;
        const t = clock.getElapsedTime();
        if (!reducedMotion) {
          group.rotation.y = t * (variant === 'welcome' ? 0.25 : 0.16);
          ring1.rotation.z = t * 0.18;
          ring2.rotation.z = -t * 0.14;
          nodes.forEach((n, idx) => {
            n.position.y += Math.sin(t * 1.5 + idx) * 0.0012;
          });
        }
        renderer.render(scene, camera);
        if (!reducedMotion) {
          cancelLoop = afterDraw(renderLoop);
        }
      };
      renderLoop();

      resizeObs = new ResizeObserver(() => {
        if (!container || disposed) return;
        const cw = Math.max(1, container.clientWidth);
        const ch = Math.max(1, container.clientHeight);
        camera.aspect = cw / ch;
        camera.updateProjectionMatrix();
        renderer.setSize(cw, ch, false);
      });
      resizeObs.observe(container);

      return () => {
        disposed = true;
        cancelLoop?.();
        resizeObs?.disconnect();
        pGeo.dispose();
        nodeGeo.dispose();
        studio?.dispose();
      };
    } catch {
      setWebglOk(false);
    }
  }, [reducedMotion, variant]);

  if (!webglOk) {
    return (
      <div
        aria-hidden="true"
        className="absolute inset-0 pointer-events-none bg-[radial-gradient(circle_at_50%_45%,rgba(85,199,176,0.14),transparent_58%)]"
      />
    );
  }

  return (
    <div
      ref={containerRef}
      aria-hidden="true"
      className="absolute inset-0 pointer-events-none opacity-85"
    />
  );
}
