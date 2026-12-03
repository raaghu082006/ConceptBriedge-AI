import { useEffect, useMemo, useRef, useState } from 'react';
import * as THREE from 'three';
import type { Subject } from '../../types/learning';
import { computeSubjectMetrics, detectConceptGaps } from '../../utils/learningEngine';
import { createStudioRenderer, isWebGLAvailable } from '../../utils/threeUtils';
import type { ThemeMode } from '../../utils/uiPreferences';

interface DashboardProgress3DProps {
  subjects: Subject[];
  overallMastery: number;
  totalGaps: number;
  theme: ThemeMode;
  reducedMotion: boolean;
  onSelectSubject: (subjectId: string) => void;
}

export default function DashboardProgress3D({
  subjects,
  overallMastery,
  totalGaps,
  theme,
  reducedMotion,
  onSelectSubject,
}: DashboardProgress3DProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [webglOk, setWebglOk] = useState<boolean>(() => isWebGLAvailable());
  const [hoveredSubjectName, setHoveredSubjectName] = useState<string | null>(null);
  const onSelectRef = useRef(onSelectSubject);
  onSelectRef.current = onSelectSubject;

  const subjectNodesData = useMemo(() => {
    return subjects.slice(0, 8).map((s) => {
      const m = computeSubjectMetrics(s);
      const gaps = detectConceptGaps(s.concepts, s.assessments);
      const nodeHex =
        m.progressPercent >= 75
          ? '#34D399'
          : gaps.length > 0
            ? '#D99B26'
            : '#60A5FA';
      return {
        id: s.id,
        name: s.name,
        progress: m.progressPercent,
        hasGap: gaps.length > 0,
        colorHex: nodeHex,
      };
    });
  }, [subjects]);

  useEffect(() => {
    const container = containerRef.current;
    if (!container || !isWebGLAvailable()) {
      setWebglOk(false);
      return;
    }

    let cancelFrameLoop: (() => void) | null = null;
    let resizeObserver: ResizeObserver | null = null;
    let studio: ReturnType<typeof createStudioRenderer> | null = null;

    try {
      const scene = new THREE.Scene();
      const camera = new THREE.PerspectiveCamera(
        38,
        Math.max(1, container.clientWidth) / Math.max(1, container.clientHeight),
        0.1,
        50
      );
      camera.position.set(0, 1.3, 5.2);
      camera.lookAt(0, 0, 0);

      studio = createStudioRenderer(container, scene, { alpha: true });
      const { renderer, afterDraw } = studio;

      scene.add(new THREE.AmbientLight(0xd8e1ea, theme === 'dark' ? 0.72 : 0.95));
      const keyLight = new THREE.DirectionalLight(0xa8b5c4, 1.85);
      keyLight.position.set(3.5, 5, 4);
      scene.add(keyLight);
      const rimLight = new THREE.DirectionalLight(0x536273, 1.4);
      rimLight.position.set(-4, -1.5, 3);
      scene.add(rimLight);

      const coreGroup = new THREE.Group();
      scene.add(coreGroup);

      // Central Charcoal Steel Mastery Polyhedron
      const coreMesh = new THREE.Mesh(
        new THREE.IcosahedronGeometry(0.64, 1),
        new THREE.MeshStandardMaterial({
          color: overallMastery >= 70 ? 0x2e8b57 : 0x536273,
          emissive: overallMastery >= 70 ? 0x164e34 : 0x252d37,
          emissiveIntensity: 0.55,
          roughness: 0.28,
          metalness: 0.65,
        })
      );
      coreGroup.add(coreMesh);

      const coreWire = new THREE.Mesh(
        new THREE.IcosahedronGeometry(0.84, 1),
        new THREE.MeshBasicMaterial({
          color: theme === 'dark' ? 0xa8b5c4 : 0x536273,
          wireframe: true,
          transparent: true,
          opacity: 0.34,
        })
      );
      coreGroup.add(coreWire);

      // Subtle Floating Geometric Educational Polyhedra (Octahedron + Tetrahedron satellites)
      const eduSat1 = new THREE.Mesh(
        new THREE.OctahedronGeometry(0.18, 0),
        new THREE.MeshStandardMaterial({
          color: 0xa8b5c4,
          roughness: 0.25,
          metalness: 0.72,
        })
      );
      eduSat1.position.set(-1.35, 0.75, 0.35);
      coreGroup.add(eduSat1);

      const eduSat2 = new THREE.Mesh(
        new THREE.BoxGeometry(0.22, 0.22, 0.22),
        new THREE.MeshStandardMaterial({
          color: 0x60a5fa,
          emissive: 0x1e3a5f,
          emissiveIntensity: 0.45,
          roughness: 0.3,
          metalness: 0.6,
        })
      );
      eduSat2.position.set(1.38, -0.58, -0.35);
      coreGroup.add(eduSat2);

      // Progress Arc Ring (Cool Silver)
      const arcAngle = Math.max(0.25, (overallMastery / 100) * Math.PI * 2);
      const masteryRing = new THREE.Mesh(
        new THREE.TorusGeometry(1.22, 0.045, 12, 64, arcAngle),
        new THREE.MeshStandardMaterial({
          color: 0xa8b5c4,
          emissive: 0x536273,
          emissiveIntensity: 0.55,
          roughness: 0.22,
          metalness: 0.7,
        })
      );
      masteryRing.rotation.x = Math.PI / 2.25;
      coreGroup.add(masteryRing);

      const trackRing = new THREE.Mesh(
        new THREE.TorusGeometry(1.22, 0.014, 8, 64),
        new THREE.MeshBasicMaterial({
          color: theme === 'dark' ? 0x394553 : 0xcbd5e1,
          transparent: true,
          opacity: 0.6,
        })
      );
      trackRing.rotation.x = Math.PI / 2.25;
      coreGroup.add(trackRing);

      const orbitRing = new THREE.Mesh(
        new THREE.TorusGeometry(1.88, 0.015, 8, 72),
        new THREE.MeshBasicMaterial({
          color: totalGaps > 0 ? 0xd99b26 : 0x536273,
          transparent: true,
          opacity: 0.48,
        })
      );
      orbitRing.rotation.x = Math.PI / 2.6;
      coreGroup.add(orbitRing);

      const interactiveSpheres: THREE.Mesh[] = [];
      const beamCoords: number[] = [];
      const count = Math.max(1, subjectNodesData.length);
      subjectNodesData.forEach((subj, idx) => {
        const angle = (idx / count) * Math.PI * 2;
        const radius = 1.88;
        const px = Math.cos(angle) * radius;
        const pz = Math.sin(angle) * radius * 0.72;
        const py = Math.sin(angle * 2) * 0.26;

        const size = 0.14 + (subj.progress / 100) * 0.07;
        const sphere = new THREE.Mesh(
          new THREE.SphereGeometry(size, 18, 18),
          new THREE.MeshStandardMaterial({
            color: new THREE.Color(subj.colorHex),
            emissive: new THREE.Color(subj.colorHex),
            emissiveIntensity: 0.35,
            roughness: 0.25,
            metalness: 0.55,
          })
        );
        sphere.position.set(px, py, pz);
        sphere.userData = { subjectId: subj.id, subjectName: subj.name };
        coreGroup.add(sphere);
        interactiveSpheres.push(sphere);
        beamCoords.push(0, 0, 0, px, py, pz);
      });

      if (beamCoords.length > 0) {
        const beamGeo = new THREE.BufferGeometry();
        beamGeo.setAttribute('position', new THREE.Float32BufferAttribute(beamCoords, 3));
        const beamLines = new THREE.LineSegments(
          beamGeo,
          new THREE.LineBasicMaterial({
            color: theme === 'dark' ? 0x536273 : 0x94a3b8,
            transparent: true,
            opacity: 0.45,
          })
        );
        coreGroup.add(beamLines);
      }

      // Subtle Steel-Silver Dust Field
      const particleCount = 48;
      const pPos = new Float32Array(particleCount * 3);
      for (let i = 0; i < particleCount; i += 1) {
        pPos[i * 3] = Math.sin(i * 19.3) * 2.4;
        pPos[i * 3 + 1] = Math.cos(i * 41.7) * 1.3;
        pPos[i * 3 + 2] = Math.sin(i * 73.1) * 2.1;
      }
      const pGeo = new THREE.BufferGeometry();
      pGeo.setAttribute('position', new THREE.BufferAttribute(pPos, 3));
      const starCloud = new THREE.Points(
        pGeo,
        new THREE.PointsMaterial({
          color: theme === 'dark' ? 0xa8b5c4 : 0x536273,
          size: 0.036,
          transparent: true,
          opacity: 0.45,
        })
      );
      scene.add(starCloud);

      const raycaster = new THREE.Raycaster();
      const pointer = new THREE.Vector2();
      let targetTiltX = 0;
      let targetTiltY = 0;

      const onPointerMove = (e: PointerEvent) => {
        const rect = renderer.domElement.getBoundingClientRect();
        if (!rect.width || !rect.height) return;
        pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
        pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
        targetTiltX = pointer.y * 0.14;
        targetTiltY = pointer.x * 0.22;

        raycaster.setFromCamera(pointer, camera);
        const hits = raycaster.intersectObjects(interactiveSpheres, false);
        if (hits.length > 0) {
          renderer.domElement.style.cursor = 'pointer';
          setHoveredSubjectName(String(hits[0].object.userData.subjectName || ''));
        } else {
          renderer.domElement.style.cursor = 'default';
          setHoveredSubjectName(null);
        }
      };

      const onClick = (e: MouseEvent) => {
        const rect = renderer.domElement.getBoundingClientRect();
        if (!rect.width || !rect.height) return;
        pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
        pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
        raycaster.setFromCamera(pointer, camera);
        const hits = raycaster.intersectObjects(interactiveSpheres, false);
        if (hits.length > 0) {
          const sid = hits[0].object.userData.subjectId;
          if (typeof sid === 'string') onSelectRef.current(sid);
        }
      };

      renderer.domElement.addEventListener('pointermove', onPointerMove);
      renderer.domElement.addEventListener('click', onClick);

      resizeObserver = new ResizeObserver(() => {
        const w = Math.max(1, container.clientWidth);
        const h = Math.max(1, container.clientHeight);
        camera.aspect = w / h;
        camera.updateProjectionMatrix();
        renderer.setSize(w, h, false);
        renderer.render(scene, camera);
      });
      resizeObserver.observe(container);

      const start = performance.now();
      let disposed = false;

      const tick = () => {
        if (disposed) return;
        const elapsed = (performance.now() - start) * 0.001;
        if (!reducedMotion) {
          coreGroup.rotation.y = elapsed * 0.18 + targetTiltY * 0.35;
          coreGroup.rotation.x += (targetTiltX - coreGroup.rotation.x) * 0.08;
          coreMesh.rotation.x = elapsed * 0.24;
          coreWire.rotation.z = -elapsed * 0.16;
          eduSat1.rotation.y = elapsed * 0.45;
          eduSat2.rotation.x = elapsed * 0.38;
          starCloud.rotation.y = -elapsed * 0.04;
        } else {
          coreGroup.rotation.y = 0.42;
        }
        renderer.render(scene, camera);
        if (!reducedMotion) {
          cancelFrameLoop = afterDraw(tick);
        }
      };

      tick();

      return () => {
        disposed = true;
        renderer.domElement.removeEventListener('pointermove', onPointerMove);
        renderer.domElement.removeEventListener('click', onClick);
        cancelFrameLoop?.();
        resizeObserver?.disconnect();
        studio?.dispose();
      };
    } catch {
      setWebglOk(false);
    }
  }, [subjectNodesData, overallMastery, totalGaps, theme, reducedMotion]);

  if (!webglOk) {
    return (
      <div className="w-full h-52 flex items-center justify-center">
        <svg viewBox="0 0 180 180" className="w-36 h-36" aria-label={`Overall mastery ${overallMastery}%`}>
          <circle cx="90" cy="90" r="64" fill="none" stroke="currentColor" className="text-slate-300 dark:text-[#394553]" strokeWidth="10" />
          <circle
            cx="90"
            cy="90"
            r="64"
            fill="none"
            stroke="#A8B5C4"
            strokeWidth="10"
            strokeLinecap="round"
            strokeDasharray={`${(overallMastery / 100) * 402} 402`}
            transform="rotate(-90 90 90)"
          />
          <text x="90" y="96" textAnchor="middle" className="fill-slate-900 dark:fill-[#F0F3F6] font-display text-2xl font-bold">
            {overallMastery}%
          </text>
        </svg>
      </div>
    );
  }

  return (
    <div className="relative w-full h-56 sm:h-64">
      <div
        ref={containerRef}
        data-testid="dashboard-3d-core"
        className="w-full h-full"
        aria-label="Interactive 3D learning mastery core"
      />
      {hoveredSubjectName && (
        <div className="pointer-events-none absolute bottom-2 left-1/2 -translate-x-1/2 px-3 py-1 rounded-md text-xs font-semibold bg-[#171B21]/95 text-[#F0F3F6] border border-[#536273] whitespace-nowrap shadow-md">
          {hoveredSubjectName} · Click to inspect
        </div>
      )}
    </div>
  );
}
