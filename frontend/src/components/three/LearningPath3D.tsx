import { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import type { LearningPathStep } from '../../types/learning';
import { createStudioRenderer, isWebGLAvailable } from '../../utils/threeUtils';
import type { ThemeMode } from '../../utils/uiPreferences';

interface LearningPath3DProps {
  steps: LearningPathStep[];
  theme: ThemeMode;
  reducedMotion: boolean;
  onSelectStep: (conceptId: string) => void;
}

export default function LearningPath3D({
  steps,
  theme,
  reducedMotion,
  onSelectStep,
}: LearningPath3DProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [webglOk, setWebglOk] = useState<boolean>(() => isWebGLAvailable());
  const [hoveredStepLabel, setHoveredStepLabel] = useState<string | null>(null);
  const onSelectRef = useRef(onSelectStep);
  onSelectRef.current = onSelectStep;

  useEffect(() => {
    const container = containerRef.current;
    if (!container || !isWebGLAvailable() || steps.length === 0) {
      if (!isWebGLAvailable()) setWebglOk(false);
      return;
    }

    let cancelFrameLoop: (() => void) | null = null;
    let resizeObserver: ResizeObserver | null = null;
    let studio: ReturnType<typeof createStudioRenderer> | null = null;
    let disposed = false;

    try {
      const scene = new THREE.Scene();
      const camera = new THREE.PerspectiveCamera(
        40,
        Math.max(1, container.clientWidth) / Math.max(1, container.clientHeight),
        0.1,
        80
      );
      camera.position.set(0, 1.8, 5.8);
      camera.lookAt(0, -0.05, 0);

      studio = createStudioRenderer(container, scene, { alpha: true });
      const { renderer, afterDraw } = studio;

      scene.add(new THREE.AmbientLight(0xdbeafe, theme === 'dark' ? 0.78 : 1.0));
      const key = new THREE.DirectionalLight(0xf0f3f6, 1.85);
      key.position.set(4, 7, 5);
      scene.add(key);
      const steelRim = new THREE.DirectionalLight(0xa8b5c4, 1.25);
      steelRim.position.set(-5, 2, 4);
      scene.add(steelRim);

      const pathGroup = new THREE.Group();
      scene.add(pathGroup);

      // Compute progressive 3D S-curve milestone positions
      const total = steps.length;
      const pts: THREE.Vector3[] = steps.map((_, idx) => {
        const t = total === 1 ? 0.5 : idx / (total - 1);
        const x = (t - 0.5) * Math.min(8.4, Math.max(4.5, total * 1.45));
        const y = Math.sin(t * Math.PI) * 0.7 - 0.15;
        const z = Math.sin(t * Math.PI * 1.8) * 1.1;
        return new THREE.Vector3(x, y, z);
      });

      if (pts.length >= 2) {
        const curve = new THREE.CatmullRomCurve3(pts);
        const tube = new THREE.Mesh(
          new THREE.TubeGeometry(curve, 48, 0.055, 8, false),
          new THREE.MeshStandardMaterial({
            color: 0xa8b5c4,
            emissive: 0x394553,
            emissiveIntensity: 0.45,
            roughness: 0.3,
            metalness: 0.4,
          })
        );
        pathGroup.add(tube);
      }

      const clickableMeshes: THREE.Mesh[] = [];
      steps.forEach((step, idx) => {
        const pos = pts[idx];
        const colorHex =
          step.stepType === 'fix_gap'
            ? 0xef4444
            : step.concept.status === 'mastered'
              ? 0x10b981
              : step.stepType === 'revise'
                ? 0xf59e0b
                : 0x38bdf8;

        const pedestal = new THREE.Mesh(
          new THREE.CylinderGeometry(0.36, 0.44, 0.16, 18),
          new THREE.MeshStandardMaterial({
            color: theme === 'dark' ? 0x1e293b : 0xe2e8f0,
            roughness: 0.4,
            metalness: 0.5,
          })
        );
        pedestal.position.set(pos.x, pos.y - 0.36, pos.z);
        pathGroup.add(pedestal);

        const milestoneSphere = new THREE.Mesh(
          new THREE.SphereGeometry(0.32, 22, 22),
          new THREE.MeshStandardMaterial({
            color: colorHex,
            emissive: colorHex,
            emissiveIntensity: 0.65,
            roughness: 0.2,
            metalness: 0.35,
          })
        );
        milestoneSphere.position.copy(pos);
        milestoneSphere.userData = {
          conceptId: step.concept.id,
          label: `Step ${step.order}: ${step.concept.name} (${step.concept.mastery}%)`,
        };
        pathGroup.add(milestoneSphere);
        clickableMeshes.push(milestoneSphere);

        const ring = new THREE.Mesh(
          new THREE.TorusGeometry(0.46, 0.025, 8, 32),
          new THREE.MeshBasicMaterial({
            color: colorHex,
            transparent: true,
            opacity: step.concept.status === 'mastered' ? 0.85 : 0.45,
          })
        );
        ring.position.copy(pos);
        ring.rotation.x = Math.PI / 2;
        pathGroup.add(ring);
      });

      const raycaster = new THREE.Raycaster();
      const pointer = new THREE.Vector2();

      const onPointerMove = (e: PointerEvent) => {
        const rect = renderer.domElement.getBoundingClientRect();
        if (!rect.width || !rect.height) return;
        pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
        pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
        raycaster.setFromCamera(pointer, camera);
        const hits = raycaster.intersectObjects(clickableMeshes, false);
        if (hits.length > 0) {
          renderer.domElement.style.cursor = 'pointer';
          setHoveredStepLabel(String(hits[0].object.userData.label || ''));
        } else {
          renderer.domElement.style.cursor = 'default';
          setHoveredStepLabel(null);
        }
      };

      const onClick = (e: MouseEvent) => {
        const rect = renderer.domElement.getBoundingClientRect();
        if (!rect.width || !rect.height) return;
        pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
        pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
        raycaster.setFromCamera(pointer, camera);
        const hits = raycaster.intersectObjects(clickableMeshes, false);
        if (hits.length > 0) {
          const cid = hits[0].object.userData.conceptId;
          if (typeof cid === 'string') onSelectRef.current(cid);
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
      const tick = () => {
        if (disposed) return;
        const elapsed = (performance.now() - start) * 0.001;
        if (!reducedMotion) {
          pathGroup.rotation.y = Math.sin(elapsed * 0.35) * 0.14;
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
  }, [steps, theme, reducedMotion]);

  if (!webglOk || steps.length === 0) {
    return null;
  }

  return (
    <div className="relative w-full h-56 rounded-xl overflow-hidden bg-slate-900 dark:bg-[#171B21] border border-slate-200 dark:border-[#394553]">
      <div
        ref={containerRef}
        data-testid="learning-path-3d-canvas"
        className="w-full h-full"
        aria-label="Interactive 3D milestone learning bridge"
      />
      {hoveredStepLabel && (
        <div className="pointer-events-none absolute top-3 left-3 px-3 py-1.5 rounded-lg bg-[#20262E]/95 border border-[#536273] text-xs font-medium text-[#F0F3F6] shadow-md">
          {hoveredStepLabel} · Click to launch in Tutor
        </div>
      )}
      <div className="pointer-events-none absolute bottom-2.5 right-3 px-2.5 py-1 rounded-md bg-[#20262E]/90 border border-[#394553] text-[11px] text-[#A3ADBA]">
        3D Milestone Bridge · Click any glowing node to study
      </div>
    </div>
  );
}
