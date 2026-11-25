// أدوات الجزيئات المشتركة: خامة نقاط ناعمة (glow بدون post-processing)، ألوان البراند، توزيعات هندسية
import { AdditiveBlending, Color, NormalBlending, ShaderMaterial, type IUniform } from 'three';

export const PALETTE = {
  blue: new Color('#3b82f6'),
  green: new Color('#10b981'),
  courses: new Color('#3b82f6'),
  articles: new Color('#10b981'),
  grants: new Color('#f59e0b'),
  books: new Color('#8b5cf6'),
};
export type SectionKey = 'courses' | 'articles' | 'grants' | 'books';
export const SECTION_ORDER: SectionKey[] = ['courses', 'articles', 'grants', 'books'];

export function count(quality: 'high' | 'medium' | 'low', high: number): number {
  return quality === 'high' ? high : Math.round(high * 0.42);
}

export function rand(a: number, b: number): number { return a + Math.random() * (b - a); }
export function smoothstep(e0: number, e1: number, x: number): number {
  const t = Math.min(1, Math.max(0, (x - e0) / (e1 - e0)));
  return t * t * (3 - 2 * t);
}
export function lerp(a: number, b: number, t: number): number { return a + (b - a) * t; }

/** نقاط موزعة بانتظام على سطح كرة (Fibonacci) */
export function fibonacciSphere(n: number, radius: number): Float32Array {
  const out = new Float32Array(n * 3);
  const golden = Math.PI * (3 - Math.sqrt(5));
  for (let i = 0; i < n; i++) {
    const y = 1 - (i / Math.max(1, n - 1)) * 2;
    const r = Math.sqrt(1 - y * y);
    const th = golden * i;
    out[i * 3] = Math.cos(th) * r * radius;
    out[i * 3 + 1] = y * radius;
    out[i * 3 + 2] = Math.sin(th) * r * radius;
  }
  return out;
}

export const PARTICLE_VERT = /* glsl */ `
  attribute float aSeed;
  attribute vec3 color;
  uniform float uTime;
  uniform float uSize;
  uniform float uPR;
  uniform float uDrift;
  varying vec3 vColor;
  varying float vTw;
  void main() {
    vec3 p = position;
    float s = aSeed * 6.2831;
    p += uDrift * vec3(sin(uTime * 0.25 + s * 3.0), cos(uTime * 0.21 + s * 2.0), sin(uTime * 0.17 + s)) ;
    vec4 mv = modelViewMatrix * vec4(p, 1.0);
    gl_Position = projectionMatrix * mv;
    vTw = 0.65 + 0.35 * sin(uTime * (0.8 + aSeed * 1.4) + s * 5.0);
    gl_PointSize = uSize * uPR * (0.5 + aSeed) * (10.0 / -mv.z);
    vColor = color;
  }`;

export const PARTICLE_FRAG = /* glsl */ `
  uniform float uAlpha;
  uniform float uDark;
  varying vec3 vColor;
  varying float vTw;
  void main() {
    float d = length(gl_PointCoord - 0.5);
    if (d > 0.5) discard;
    float core = smoothstep(0.5, 0.0, d);
    float a = core * core * uAlpha * vTw;
    vec3 c = mix(vColor * 0.55, vColor * 1.15, uDark);
    gl_FragColor = vec4(c, a);
  }`;

export type ParticleUniforms = {
  uTime: IUniform<number>; uSize: IUniform<number>; uPR: IUniform<number>; uDrift: IUniform<number>;
  uAlpha: IUniform<number>; uDark: IUniform<number>;
};

export function createParticleMaterial(size = 1, alpha = 0.9, drift = 0.25): ShaderMaterial {
  const uniforms: ParticleUniforms = {
    uTime: { value: 0 }, uSize: { value: size }, uPR: { value: Math.min(window.devicePixelRatio || 1, 2) },
    uDrift: { value: drift }, uAlpha: { value: alpha }, uDark: { value: 1 },
  };
  return new ShaderMaterial({
    uniforms: uniforms as unknown as Record<string, IUniform>,
    vertexShader: PARTICLE_VERT, fragmentShader: PARTICLE_FRAG,
    transparent: true, depthWrite: false, blending: AdditiveBlending,
  });
}

/** يحدّث وقت/ثيم خامة الجزيئات: الإضافي (additive) يلمع على الداكن، والعادي أوضح على الفاتح */
export function tickParticles(mat: ShaderMaterial, time: number, dark: boolean, pr?: number): void {
  const u = mat.uniforms;
  u.uTime.value = time;
  u.uDark.value += ((dark ? 1 : 0) - u.uDark.value) * 0.12;
  if (pr) u.uPR.value = pr;
  const blending = dark ? AdditiveBlending : NormalBlending;
  if (mat.blending !== blending) { mat.blending = blending; mat.needsUpdate = true; }
}
