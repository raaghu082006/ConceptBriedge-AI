import * as THREE from 'three';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';

export function isWebGLAvailable(): boolean {
  if (typeof window === 'undefined' || typeof document === 'undefined') return false;
  try {
    const canvas = document.createElement('canvas');
    return Boolean(
      window.WebGLRenderingContext &&
        (canvas.getContext('webgl2') || canvas.getContext('webgl'))
    );
  } catch {
    return false;
  }
}

export function detectSoftwareWebGL(gl: WebGLRenderingContext | WebGL2RenderingContext): boolean {
  try {
    const ext = gl.getExtension('WEBGL_debug_renderer_info');
    if (!ext) return false;
    const renderer = String(gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) || '');
    return /SwiftShader|llvmpipe|softpipe|Software|Basic Render/i.test(renderer);
  } catch {
    return false;
  }
}

export interface StudioRendererHandle {
  renderer: THREE.WebGLRenderer;
  gl: WebGLRenderingContext | WebGL2RenderingContext;
  isSoftwareGl: boolean;
  pmremGenerator: THREE.PMREMGenerator;
  envRT: THREE.WebGLRenderTarget;
  afterDraw: (fn: () => void) => () => void;
  dispose: () => void;
}

export function createStudioRenderer(
  container: HTMLElement,
  scene: THREE.Scene,
  options?: { alpha?: boolean }
): StudioRendererHandle {
  // Probe context first to decide MSAA & pixel ratio before constructing renderer
  const probeCanvas = document.createElement('canvas');
  const probeGl =
    (probeCanvas.getContext('webgl2') as WebGL2RenderingContext | null) ||
    (probeCanvas.getContext('webgl') as WebGLRenderingContext | null);
  const isSoftwareGl = probeGl ? detectSoftwareWebGL(probeGl) : false;

  const renderer = new THREE.WebGLRenderer({
    antialias: !isSoftwareGl,
    powerPreference: 'high-performance',
    alpha: options?.alpha ?? true,
  });

  const width = Math.max(1, container.clientWidth);
  const height = Math.max(1, container.clientHeight);
  const dpr = isSoftwareGl ? 1 : Math.min(window.devicePixelRatio || 1, 2);

  renderer.setPixelRatio(dpr);
  renderer.setSize(width, height, false);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.12;
  renderer.shadowMap.enabled = !isSoftwareGl;
  if (!isSoftwareGl) {
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  }

  renderer.domElement.style.width = '100%';
  renderer.domElement.style.height = '100%';
  renderer.domElement.style.display = 'block';
  container.appendChild(renderer.domElement);

  const pmremGenerator = new THREE.PMREMGenerator(renderer);
  const envScene = new RoomEnvironment();
  const envRT = pmremGenerator.fromScene(envScene, 0.04);
  scene.environment = envRT.texture;
  scene.environmentIntensity = isSoftwareGl ? 0.75 : 0.95;

  const gl = renderer.getContext();

  // Paced frame scheduler that waits for WebGL2 GPU fence completion on SwiftShader
  // so main-thread timers and browser interactions stay responsive without busy-spinning.
  function afterDraw(fn: () => void): () => void {
    let cancelled = false;
    let rafId = 0;
    let timerId = 0;

    const scheduleNext = () => {
      if (cancelled) return;
      if (!isSoftwareGl) {
        rafId = window.requestAnimationFrame(() => {
          if (!cancelled) fn();
        });
        return;
      }

      if ('fenceSync' in gl && typeof (gl as WebGL2RenderingContext).fenceSync === 'function') {
        const gl2 = gl as WebGL2RenderingContext;
        const sync = gl2.fenceSync(gl2.SYNC_GPU_COMMANDS_COMPLETE, 0);
        if (sync) {
          gl2.flush();
          const poll = () => {
            if (cancelled) {
              gl2.deleteSync(sync);
              return;
            }
            const status = gl2.clientWaitSync(sync, 0, 0);
            if (status === gl2.TIMEOUT_EXPIRED) {
              timerId = window.setTimeout(poll, 16);
            } else {
              gl2.deleteSync(sync);
              timerId = window.setTimeout(() => {
                if (!cancelled) fn();
              }, 85);
            }
          };
          timerId = window.setTimeout(poll, 0);
          return;
        }
      }

      timerId = window.setTimeout(() => {
        if (!cancelled) fn();
      }, 95);
    };

    scheduleNext();

    return () => {
      cancelled = true;
      if (rafId) window.cancelAnimationFrame(rafId);
      if (timerId) window.clearTimeout(timerId);
    };
  }

  function dispose() {
    scene.traverse((obj) => {
      if (obj instanceof THREE.Mesh || obj instanceof THREE.Line || obj instanceof THREE.Points) {
        obj.geometry?.dispose();
        const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
        for (const m of mats) {
          if (m && typeof m.dispose === 'function') {
            m.dispose();
          }
        }
      }
    });
    envRT.dispose();
    pmremGenerator.dispose();
    renderer.dispose();
    if (renderer.domElement.parentNode === container) {
      container.removeChild(renderer.domElement);
    }
  }

  return {
    renderer,
    gl,
    isSoftwareGl,
    pmremGenerator,
    envRT,
    afterDraw,
    dispose,
  };
}
