import { LocateFixed, Pause, Play, ZoomIn, ZoomOut } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import type { ConceptGap, ConceptNode } from '../../types/learning';
import { computeGraphLayout } from '../../utils/learningEngine';
import { createStudioRenderer, isWebGLAvailable } from '../../utils/threeUtils';
import { getKnowledgeNodePalette, type ThemeMode } from '../../utils/uiPreferences';

interface KnowledgeGraph3DProps {
  subjectName: string;
  concepts: ConceptNode[];
  gaps: ConceptGap[];
  selectedConceptId: string;
  theme: ThemeMode;
  reducedMotion: boolean;
  onSelectConcept: (conceptId: string) => void;
}

export default function KnowledgeGraph3D({
  subjectName,
  concepts,
  gaps,
  selectedConceptId,
  theme,
  reducedMotion,
  onSelectConcept,
}: KnowledgeGraph3DProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [webglOk, setWebglOk] = useState<boolean>(() => isWebGLAvailable());
  const [hoveredId, setHoveredId] = useState<string | null>(null);
  const [autoSpin, setAutoSpin] = useState<boolean>(false);

  const onSelectRef = useRef(onSelectConcept);
  onSelectRef.current = onSelectConcept;

  const selectedRef = useRef(selectedConceptId);
  selectedRef.current = selectedConceptId;

  const controlsRef = useRef<OrbitControls | null>(null);
  const cameraRef = useRef<THREE.PerspectiveCamera | null>(null);
  const requestRenderRef = useRef<() => void>(() => {});

  const gapSet = useMemo(() => {
    const map = new Map<string, ConceptGap>();
    for (const g of gaps) {
      map.set(g.prerequisiteConcept.id, g);
    }
    return map;
  }, [gaps]);

  const layout3D = useMemo(() => {
    const twoD = computeGraphLayout(concepts);
    const halfW = Math.max(1, twoD.width / 2);
    const halfH = Math.max(1, twoD.height / 2);

    const positions = new Map<string, THREE.Vector3>();
    twoD.nodes.forEach((n, idx) => {
      const x = ((n.x - halfW) / halfW) * 4.4;
      const y = -((n.y - halfH) / halfH) * 2.2 + Math.sin(idx * 1.1) * 0.2;
      const z = Math.cos(n.layer * 1.2 + idx * 0.85) * 1.5;
      positions.set(n.concept.id, new THREE.Vector3(x, y, z));
    });
    return { positions, nodes: twoD.nodes };
  }, [concepts]);

  const hoveredConcept = useMemo(
    () => concepts.find((c) => c.id === hoveredId) ?? null,
    [concepts, hoveredId]
  );

  useEffect(() => {
    const container = containerRef.current;
    if (!container || !isWebGLAvailable() || concepts.length === 0) {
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
        45,
        Math.max(1, container.clientWidth) / Math.max(1, container.clientHeight),
        0.1,
        100
      );
      camera.position.set(0, 1.8, 10.6);
      cameraRef.current = camera;

      studio = createStudioRenderer(container, scene, { alpha: true });
      const { renderer, isSoftwareGl, afterDraw } = studio;

      const controls = new OrbitControls(camera, renderer.domElement);
      controls.enableDamping = !isSoftwareGl;
      controls.dampingFactor = 0.08;
      controls.minDistance = 4.5;
      controls.maxDistance = 18;
      controls.enablePan = true;
      controlsRef.current = controls;

      // Ambient & Directional Studio Lights
      scene.add(new THREE.AmbientLight(0xdbeafe, theme === 'dark' ? 0.72 : 1.0));
      const key = new THREE.DirectionalLight(0xffffff, 1.75);
      key.position.set(5, 8, 6);
      scene.add(key);
      const cyan = new THREE.DirectionalLight(0x22d3ee, 1.3);
      cyan.position.set(-6, -3, 5);
      scene.add(cyan);

      const graphGroup = new THREE.Group();
      scene.add(graphGroup);

      // Subtle reference spatial floor grid
      const gridHelper = new THREE.GridHelper(
        14,
        14,
        theme === 'dark' ? 0x536273 : 0xcbd5e1,
        theme === 'dark' ? 0x252d37 : 0xe2e8f0
      );
      gridHelper.position.y = -3.1;
      gridHelper.material.transparent = true;
      gridHelper.material.opacity = theme === 'dark' ? 0.38 : 0.45;
      scene.add(gridHelper);

      const nodeMeshMap = new Map<
        string,
        { sphere: THREE.Mesh; halo: THREE.Mesh; concept: ConceptNode }
      >();
      const clickableMeshes: THREE.Mesh[] = [];

      // Create glowing concept nodes
      for (const concept of concepts) {
        const pos = layout3D.positions.get(concept.id) ?? new THREE.Vector3();
        const gapEntry = gapSet.get(concept.id);
        const isPrereqGap = gapEntry?.gapType === 'prerequisite_gap';
        const palette = getKnowledgeNodePalette(concept.status, isPrereqGap, concept.mastery);

        const radius = 0.34 + (concept.mastery / 100) * 0.14;
        const mat = new THREE.MeshStandardMaterial({
          color: new THREE.Color(palette.hex),
          emissive: new THREE.Color(palette.emissiveHex),
          emissiveIntensity: isPrereqGap ? 0.85 : 0.52,
          roughness: 0.22,
          metalness: 0.32,
          transparent: true,
          opacity: 1,
        });

        const sphere = new THREE.Mesh(new THREE.SphereGeometry(radius, 22, 22), mat);
        sphere.position.copy(pos);
        sphere.userData = { conceptId: concept.id };
        graphGroup.add(sphere);
        clickableMeshes.push(sphere);

        const halo = new THREE.Mesh(
          new THREE.TorusGeometry(radius + 0.14, 0.028, 10, 36),
          new THREE.MeshBasicMaterial({
            color: new THREE.Color(palette.ringHex),
            transparent: true,
            opacity: concept.id === selectedConceptId ? 0.95 : 0.28,
          })
        );
        halo.position.copy(pos);
        halo.rotation.x = Math.PI / 2.5;
        graphGroup.add(halo);

        nodeMeshMap.set(concept.id, { sphere, halo, concept });
      }

      // Prerequisite directed tubes & arrowheads
      for (const concept of concepts) {
        const endPos = layout3D.positions.get(concept.id);
        if (!endPos) continue;
        for (const prereqId of concept.prerequisites) {
          const startPos = layout3D.positions.get(prereqId);
          if (!startPos) continue;
          const isGapEdge = gapSet.get(prereqId)?.gapType === 'prerequisite_gap';
          const mid = startPos.clone().lerp(endPos, 0.5);
          mid.y += 0.35;
          const curve = new THREE.QuadraticBezierCurve3(startPos, mid, endPos);
          const tube = new THREE.Mesh(
            new THREE.TubeGeometry(curve, 18, isGapEdge ? 0.038 : 0.024, 6, false),
            new THREE.MeshStandardMaterial({
              color: isGapEdge ? 0xef4444 : 0x6366f1,
              emissive: isGapEdge ? 0xb91c1c : 0x312e81,
              emissiveIntensity: isGapEdge ? 0.8 : 0.35,
              transparent: true,
              opacity: 0.85,
            })
          );
          graphGroup.add(tube);

          // Direction cone partway along curve
          const conePos = curve.getPoint(0.72);
          const tangent = curve.getTangent(0.72).normalize();
          const cone = new THREE.Mesh(
            new THREE.ConeGeometry(0.085, 0.22, 8),
            new THREE.MeshBasicMaterial({ color: isGapEdge ? 0xf87171 : 0x38bdf8 })
          );
          cone.position.copy(conePos);
          cone.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), tangent);
          graphGroup.add(cone);
        }
      }

      // Related concept dashed links
      const relPositions: number[] = [];
      for (const concept of concepts) {
        const p1 = layout3D.positions.get(concept.id);
        if (!p1) continue;
        for (const relId of concept.relatedConcepts) {
          if (concept.id >= relId) continue;
          const p2 = layout3D.positions.get(relId);
          if (!p2) continue;
          relPositions.push(p1.x, p1.y, p1.z, p2.x, p2.y, p2.z);
        }
      }
      if (relPositions.length > 0) {
        const relGeo = new THREE.BufferGeometry();
        relGeo.setAttribute('position', new THREE.Float32BufferAttribute(relPositions, 3));
        const relLine = new THREE.LineSegments(
          relGeo,
          new THREE.LineBasicMaterial({
            color: theme === 'dark' ? 0x64748b : 0x94a3b8,
            transparent: true,
            opacity: 0.42,
          })
        );
        graphGroup.add(relLine);
      }

      const updateHighlightState = (activeId: string) => {
        const activeConcept = concepts.find((c) => c.id === activeId);
        const neighborIds = new Set<string>([activeId]);
        if (activeConcept) {
          activeConcept.prerequisites.forEach((id) => neighborIds.add(id));
          activeConcept.relatedConcepts.forEach((id) => neighborIds.add(id));
          concepts.forEach((c) => {
            if (c.prerequisites.includes(activeId)) neighborIds.add(c.id);
          });
        }

        nodeMeshMap.forEach(({ sphere, halo }, cid) => {
          const isSel = cid === activeId;
          const isNeighbor = neighborIds.has(cid);
          const sMat = sphere.material as THREE.MeshStandardMaterial;
          const hMat = halo.material as THREE.MeshBasicMaterial;
          sMat.opacity = isNeighbor ? 1 : 0.45;
          hMat.opacity = isSel ? 0.98 : isNeighbor ? 0.45 : 0.15;
          sphere.scale.setScalar(isSel ? 1.24 : 1);
          halo.scale.setScalar(isSel ? 1.28 : 1);
        });
      };

      updateHighlightState(selectedRef.current);

      let needsRender = true;
      let spinning = autoSpin && !reducedMotion;

      const scheduleDraw = () => {
        if (disposed) return;
        needsRender = true;
        cancelFrameLoop?.();
        cancelFrameLoop = afterDraw(() => {
          if (disposed) return;
          if (spinning) {
            graphGroup.rotation.y += 0.012;
            needsRender = true;
          }
          controls.update();
          if (needsRender) {
            needsRender = false;
            updateHighlightState(selectedRef.current);
            renderer.render(scene, camera);
          }
          if (spinning) {
            scheduleDraw();
          }
        });
      };

      requestRenderRef.current = () => {
        needsRender = true;
        updateHighlightState(selectedRef.current);
        renderer.render(scene, camera);
      };

      controls.addEventListener('change', () => {
        needsRender = true;
        renderer.render(scene, camera);
      });

      const raycaster = new THREE.Raycaster();
      const pointer = new THREE.Vector2();
      let downPos = { x: 0, y: 0 };

      const onPointerDown = (e: PointerEvent) => {
        downPos = { x: e.clientX, y: e.clientY };
      };

      const onPointerMove = (e: PointerEvent) => {
        const rect = renderer.domElement.getBoundingClientRect();
        if (!rect.width || !rect.height) return;
        pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
        pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
        raycaster.setFromCamera(pointer, camera);
        const hits = raycaster.intersectObjects(clickableMeshes, false);
        if (hits.length > 0) {
          const cid = String(hits[0].object.userData.conceptId || '');
          renderer.domElement.style.cursor = 'pointer';
          setHoveredId((prev) => (prev === cid ? prev : cid));
        } else {
          renderer.domElement.style.cursor = 'grab';
          setHoveredId((prev) => (prev === null ? prev : null));
        }
      };

      const onPointerUp = (e: PointerEvent) => {
        const dist = Math.hypot(e.clientX - downPos.x, e.clientY - downPos.y);
        if (dist > 6) return; // user orbited/dragged
        const rect = renderer.domElement.getBoundingClientRect();
        if (!rect.width || !rect.height) return;
        pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
        pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
        raycaster.setFromCamera(pointer, camera);
        const hits = raycaster.intersectObjects(clickableMeshes, false);
        if (hits.length > 0) {
          const cid = hits[0].object.userData.conceptId;
          if (typeof cid === 'string') {
            selectedRef.current = cid;
            onSelectRef.current(cid);
            requestRenderRef.current();
          }
        }
      };

      renderer.domElement.addEventListener('pointerdown', onPointerDown);
      renderer.domElement.addEventListener('pointermove', onPointerMove);
      renderer.domElement.addEventListener('pointerup', onPointerUp);

      resizeObserver = new ResizeObserver(() => {
        const w = Math.max(1, container.clientWidth);
        const h = Math.max(1, container.clientHeight);
        camera.aspect = w / h;
        camera.updateProjectionMatrix();
        renderer.setSize(w, h, false);
        renderer.render(scene, camera);
      });
      resizeObserver.observe(container);

      // Initial render
      renderer.render(scene, camera);
      if (spinning) scheduleDraw();

      return () => {
        disposed = true;
        spinning = false;
        renderer.domElement.removeEventListener('pointerdown', onPointerDown);
        renderer.domElement.removeEventListener('pointermove', onPointerMove);
        renderer.domElement.removeEventListener('pointerup', onPointerUp);
        cancelFrameLoop?.();
        resizeObserver?.disconnect();
        controls.dispose();
        studio?.dispose();
      };
    } catch {
      setWebglOk(false);
    }
  }, [concepts, gapSet, layout3D, theme, autoSpin, reducedMotion]);

  // Trigger visual refresh when parent changes selectedConceptId
  useEffect(() => {
    requestRenderRef.current();
  }, [selectedConceptId]);

  if (!webglOk) {
    return null; // Parent KnowledgeGraphView seamlessly displays 2D blueprint graph
  }

  function handleZoom(factor: number) {
    const cam = cameraRef.current;
    const ctrl = controlsRef.current;
    if (!cam || !ctrl) return;
    const dir = cam.position.clone().sub(ctrl.target).multiplyScalar(factor);
    if (dir.length() >= 4.5 && dir.length() <= 18) {
      cam.position.copy(ctrl.target).add(dir);
      ctrl.update();
      requestRenderRef.current();
    }
  }

  function handleResetCamera() {
    const cam = cameraRef.current;
    const ctrl = controlsRef.current;
    if (!cam || !ctrl) return;
    cam.position.set(0, 1.8, 10.6);
    ctrl.target.set(0, 0, 0);
    ctrl.update();
    requestRenderRef.current();
  }

  return (
    <div className="relative w-full h-[460px] sm:h-[520px] rounded-xl overflow-hidden bg-slate-900 dark:bg-[#171B21]">
      <div
        ref={containerRef}
        data-testid="knowledge-graph-3d-canvas"
        className="w-full h-full"
        aria-label={`Interactive 3D knowledge graph for ${subjectName}`}
      />

      {/* Hovered node floating label */}
      {hoveredConcept && (
        <div className="pointer-events-none absolute top-3 left-3 px-3 py-1.5 rounded-lg bg-[#20262E]/95 border border-[#536273] text-xs text-[#F0F3F6] shadow-lg">
          <span className="font-semibold">{hoveredConcept.name}</span>
          <span className="mx-1.5 text-[#A3ADBA]">·</span>
          <span className="font-mono text-[#A8B5C4] tabular-nums">{hoveredConcept.mastery}%</span>
        </div>
      )}

      {/* Compact bottom controls */}
      <div className="absolute bottom-3 left-3 right-3 flex flex-wrap items-center justify-between gap-2 pointer-events-none">
        <div className="pointer-events-auto inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-[#20262E]/92 border border-[#394553] text-[11px] text-[#A3ADBA]">
          Drag to rotate · Scroll to zoom · Click node to inspect
        </div>

        <div className="pointer-events-auto inline-flex items-center gap-1 p-1 rounded-lg bg-[#20262E]/92 border border-[#394553]">
          <button
            type="button"
            onClick={() => handleZoom(0.84)}
            aria-label="Zoom in 3D graph"
            className="p-1.5 text-[#F0F3F6] hover:bg-[#394553] rounded"
          >
            <ZoomIn className="w-3.5 h-3.5" aria-hidden="true" />
          </button>
          <button
            type="button"
            onClick={() => handleZoom(1.18)}
            aria-label="Zoom out 3D graph"
            className="p-1.5 text-[#F0F3F6] hover:bg-[#394553] rounded"
          >
            <ZoomOut className="w-3.5 h-3.5" aria-hidden="true" />
          </button>
          <button
            type="button"
            onClick={handleResetCamera}
            aria-label="Reset 3D camera view"
            className="p-1.5 text-[#F0F3F6] hover:bg-[#394553] rounded"
          >
            <LocateFixed className="w-3.5 h-3.5" aria-hidden="true" />
          </button>
          {!reducedMotion && (
            <button
              type="button"
              onClick={() => setAutoSpin((s) => !s)}
              aria-label={autoSpin ? 'Pause orbit spin' : 'Start orbit spin'}
              className="p-1.5 text-[#F0F3F6] hover:bg-[#394553] rounded"
            >
              {autoSpin ? (
                <Pause className="w-3.5 h-3.5" aria-hidden="true" />
              ) : (
                <Play className="w-3.5 h-3.5" aria-hidden="true" />
              )}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
