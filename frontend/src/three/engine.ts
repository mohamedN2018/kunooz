// محرك المسرح ثلاثي الأبعاد: canvas واحد ثابت خلف المحتوى، والصفحة تعلن مشهدها عبر <body data-scene="…">.
// المسؤوليات: الـ renderer وDPR وحلقة الرسم، الإيقاف عند إخفاء التبويب/إيقاف الحركة، مراقب الأداء (FPS governor)،
// التنظيف عند pagehide (متوافق مع bfcache). المشاهد تُحمَّل كسولاً (code-splitting) فقط للصفحة التي تحتاجها.
import { PerspectiveCamera, Scene, WebGLRenderer } from 'three';
import { motionEnabled, onMotionChange } from '@/motion/prefs';

export type Quality = 'high' | 'medium' | 'low';

export interface StageState {
  dt: number;            // ثوانٍ منذ الإطار السابق
  time: number;          // ثوانٍ منذ بدء المشهد
  scrollY: number;       // px
  vh: number;            // ارتفاع الشاشة px
  scroll: number;        // 0..1 على طول الصفحة
  pointer: { x: number; y: number };   // -1..1 مُنعَّم
  dark: boolean;
  quality: Quality;
  width: number;
  height: number;
  aspect: number;
}

export interface SceneContext {
  scene: Scene;
  camera: PerspectiveCamera;
  renderer: WebGLRenderer;
  state: StageState;
  host: HTMLElement;
}

export interface SceneInstance {
  update(state: StageState): void;
  resize?(state: StageState): void;
  /** 0..1 شفافية المسرح (يُخفى تدريجياً عند التمرير بعيداً عن الهيرو) */
  opacity?: number;
  dispose(): void;
}

export type SceneFactory = (ctx: SceneContext) => SceneInstance | Promise<SceneInstance>;

const SCENES: Record<string, () => Promise<{ default: SceneFactory }>> = {
  home: () => import('./scenes/home'),
  courses: () => import('./scenes/courses'),
  articles: () => import('./scenes/articles'),
  grants: () => import('./scenes/grants'),
  books: () => import('./scenes/books'),
  ambient: () => import('./scenes/ambient'),
  article: () => import('./scenes/ambient'),
  search: () => import('./scenes/ambient'),
  auth: () => import('./scenes/ambient'),
  notfound: () => import('./scenes/notfound'),
};

export function detectQuality(): Quality {
  const nav = navigator as Navigator & { deviceMemory?: number; connection?: { saveData?: boolean } };
  if (nav.connection?.saveData) return 'low';
  const mem = nav.deviceMemory ?? 8;
  const cores = navigator.hardwareConcurrency ?? 8;
  const coarse = window.matchMedia('(pointer: coarse)').matches || window.innerWidth < 768;
  if (mem <= 2 || cores <= 2) return 'low';
  if (coarse || mem <= 4 || cores <= 4) return 'medium';
  return 'high';
}

let active: { stop: () => void } | null = null;

export async function startStage(name: string): Promise<void> {
  const host = document.getElementById('kz-stage');
  const loader = SCENES[name] ?? SCENES.ambient;
  if (!host || active || !motionEnabled()) return;
  const quality = detectQuality();
  if (quality === 'low') return;                 // يبقى الـ poster (CSS) فقط

  let renderer: WebGLRenderer;
  try {
    renderer = new WebGLRenderer({ alpha: true, antialias: quality === 'high', powerPreference: 'high-performance', stencil: false });
  } catch { return; }                            // لا WebGL: يبقى الـ poster
  if (!renderer.capabilities.isWebGL2 && quality !== 'high') { renderer.dispose(); return; }

  const canvas = renderer.domElement;
  canvas.setAttribute('aria-hidden', 'true');
  renderer.setClearColor(0x000000, 0);
  host.appendChild(canvas);

  const scene = new Scene();
  const camera = new PerspectiveCamera(50, 1, 0.1, 200);
  camera.position.set(0, 0, 12);

  const state: StageState = {
    dt: 0, time: 0, scrollY: window.scrollY, vh: window.innerHeight, scroll: 0,
    pointer: { x: 0, y: 0 }, dark: document.documentElement.classList.contains('dark'),
    quality, width: 1, height: 1, aspect: 1,
  };
  let dprScale = 1;
  const maxDpr = quality === 'high' ? 2 : 1.5;
  const target = { x: 0, y: 0 };

  const resize = () => {
    const w = host.clientWidth || window.innerWidth;
    const h = host.clientHeight || window.innerHeight;
    state.width = w; state.height = h; state.aspect = w / h; state.vh = window.innerHeight;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, maxDpr) * dprScale);
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    instance?.resize?.(state);
  };

  const onPointer = (e: PointerEvent) => {
    target.x = (e.clientX / window.innerWidth) * 2 - 1;
    target.y = -((e.clientY / window.innerHeight) * 2 - 1);
  };
  const onScroll = () => {
    state.scrollY = window.scrollY;
    const max = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
    state.scroll = Math.min(1, Math.max(0, window.scrollY / max));
  };
  const onTheme = (e: Event) => { state.dark = (e as CustomEvent<string>).detail === 'dark'; };

  let instance: SceneInstance | null = null;
  let raf = 0;
  let last = performance.now();
  let stopped = false;
  let frames = 0, slow = 0, prev = performance.now();

  const frame = (now: number) => {
    if (stopped) return;
    raf = requestAnimationFrame(frame);
    const dt = Math.min(0.1, (now - last) / 1000);
    last = now;
    state.dt = dt; state.time += dt;
    state.pointer.x += (target.x - state.pointer.x) * Math.min(1, dt * 4);
    state.pointer.y += (target.y - state.pointer.y) * Math.min(1, dt * 4);
    const o = instance?.opacity ?? 1;
    host.style.setProperty('--stage-o', o.toFixed(3));
    if (o < 0.02) return;                         // غير مرئي: لا نرسم
    instance?.update(state);
    renderer.render(scene, camera);

    // مراقب الأداء: يخفض الدقة عند البطء ويرفعها عند التحسن. لا يوقف المشهد نهائياً أبداً
    // (كان أي تقطيع مؤقت — تحميل صفحة/تبديل تبويب/تمرير ثقيل — يُخفي المشهد بلا رجعة).
    const raw = (now - prev) / 1000; prev = now;
    if (raw < 0.25) { frames++; if (raw > 0.034) slow++; }   // القفزات الكبيرة (تبويب مخفي/توقف) لا تُحسب
    if (frames >= 90) {
      if (slow > 45 && dprScale > 0.5) { dprScale = Math.max(0.5, dprScale - 0.25); resize(); }
      else if (slow < 10 && dprScale < 1) { dprScale = Math.min(1, dprScale + 0.25); resize(); }
      frames = 0; slow = 0;
    }
  };

  const stop = () => {
    if (stopped) return;
    stopped = true;
    cancelAnimationFrame(raf);
    window.removeEventListener('pointermove', onPointer);
    window.removeEventListener('scroll', onScroll);
    window.removeEventListener('resize', resize);
    window.removeEventListener('kz:theme', onTheme);
    document.removeEventListener('visibilitychange', onVisibility);
    canvas.removeEventListener('webglcontextlost', onLost);
    canvas.removeEventListener('webglcontextrestored', onRestored);
    unsubMotion();
    instance?.dispose();
    scene.traverse((o) => {
      const mesh = o as unknown as { geometry?: { dispose(): void }; material?: { dispose(): void } | { dispose(): void }[] };
      mesh.geometry?.dispose();
      if (Array.isArray(mesh.material)) mesh.material.forEach((m) => m.dispose()); else mesh.material?.dispose();
    });
    renderer.dispose();
    renderer.forceContextLoss();
    canvas.remove();
    host.style.removeProperty('--stage-o');
    active = null;
  };

  const onVisibility = () => {
    if (document.hidden) { cancelAnimationFrame(raf); }
    else if (!stopped) { last = prev = performance.now(); frames = slow = 0; cancelAnimationFrame(raf); raf = requestAnimationFrame(frame); }
  };
  // فقدان سياق WebGL (إعادة ضبط GPU، الموبايل في الخلفية): نوقف وننتظر الاستعادة ثم نعيد البناء
  const onLost = (e: Event) => { e.preventDefault(); cancelAnimationFrame(raf); };
  const onRestored = () => { stop(); void startStage(name); };
  canvas.addEventListener('webglcontextlost', onLost);
  canvas.addEventListener('webglcontextrestored', onRestored);
  const unsubMotion = onMotionChange((enabled) => { if (!enabled) stop(); });

  active = { stop };
  try {
    const mod = await loader();
    if (stopped) return;
    instance = await mod.default({ scene, camera, renderer, state, host });
  } catch (err) {
    console.warn('kz-stage: تعذّر تحميل المشهد', err);
    stop();
    return;
  }
  if (stopped) { instance?.dispose(); return; }

  resize(); onScroll();
  window.addEventListener('pointermove', onPointer, { passive: true });
  window.addEventListener('scroll', onScroll, { passive: true });
  window.addEventListener('resize', resize);
  window.addEventListener('kz:theme', onTheme);
  document.addEventListener('visibilitychange', onVisibility);
  canvas.classList.add('is-live');
  raf = requestAnimationFrame(frame);

  // bfcache: التنظيف عند المغادرة وإعادة البدء عند الرجوع
  window.addEventListener('pagehide', () => stop(), { once: true });
  window.addEventListener('pageshow', (e) => { if ((e as PageTransitionEvent).persisted) void startStage(name); }, { once: true });
}

/** يعيد تشغيل المسرح عند إعادة تفعيل الحركة (زر «تشغيل الحركة») — كان الإيقاف نهائياً حتى إعادة التحميل. */
let watching = false;
export function watchStage(name: string): void {
  if (watching) return;
  watching = true;
  onMotionChange((enabled) => { if (enabled && !active) void startStage(name); });
}
