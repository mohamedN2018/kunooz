// مشهد الرئيسية — قصة بالـ scroll:
//  1) جزيئات تتجمع وتكوّن كلمة «كنوز»  →  2) عند النزول تتفرق إلى 4 تجمعات بألوان الأقسام (كورسات/مقالات/منح/كتب)
//  3) تخفت لتبقى القراءة مريحة.  خلفها لوحة دوائر إلكترونية بنبضات ضوء (تطوير لخلفية الهيرو القديمة).
import {
  AdditiveBlending, BufferAttribute, BufferGeometry, Color, Group, LineBasicMaterial, LineSegments,
  NormalBlending, Points, ShaderMaterial, Vector3, type IUniform,
} from 'three';
import type { SceneFactory } from '../engine';
import { PALETTE, SECTION_ORDER, count, createParticleMaterial, fibonacciSphere, rand, smoothstep, tickParticles } from '../utils/particles';
import { textPoints } from '../utils/textToPoints';

const VERT = /* glsl */ `
  attribute vec3 aText; attribute vec3 aSect; attribute vec3 aAmb; attribute vec3 aSectColor;
  attribute float aSeed; attribute float aIdx; attribute vec3 color;
  uniform float uTime; uniform float uIntro; uniform float uMix; uniform float uSize; uniform float uPR;
  uniform vec3 uTextOffset; uniform float uTextScale; uniform vec3 uCenters[4]; uniform float uSectScale;
  varying vec3 vColor; varying float vTw; varying float vIn;
  vec3 rotY(vec3 v, float a) { float c = cos(a), s = sin(a); return vec3(c * v.x + s * v.z, v.y, -s * v.x + c * v.z); }
  void main() {
    float s = aSeed * 6.2831;
    float it = clamp((uIntro - aSeed * 0.5) / 0.5, 0.0, 1.0); it = it * it * (3.0 - 2.0 * it);
    vec3 textP = aText * uTextScale + uTextOffset;
    vec3 p = mix(aAmb, textP, it);
    float m = clamp((uMix - aSeed * 0.3) / 0.7, 0.0, 1.0); m = m * m * (3.0 - 2.0 * m);
    int idx = int(aIdx + 0.5);
    vec3 center = uCenters[idx];
    vec3 sectP = center + rotY(aSect * uSectScale, uTime * 0.35 + aIdx);
    p = mix(p, sectP, m);
    float amp = mix(0.05, 0.1, m) + (1.0 - it) * 0.5;
    p += amp * vec3(sin(uTime * 0.9 + s * 3.0), cos(uTime * 0.7 + s * 2.0), sin(uTime * 0.6 + s));
    vec4 mv = modelViewMatrix * vec4(p, 1.0);
    gl_Position = projectionMatrix * mv;
    vTw = 0.7 + 0.3 * sin(uTime * (1.0 + aSeed * 1.5) + s * 5.0);
    vIn = it;
    gl_PointSize = uSize * uPR * (0.55 + aSeed * 0.9) * (10.0 / -mv.z);
    vColor = mix(color, aSectColor, m);
  }`;

const FRAG = /* glsl */ `
  uniform float uDark; uniform float uAlpha;
  varying vec3 vColor; varying float vTw; varying float vIn;
  void main() {
    float d = length(gl_PointCoord - 0.5);
    if (d > 0.5) discard;
    float core = smoothstep(0.5, 0.0, d);
    float a = pow(core, 1.3) * uAlpha * vTw * (0.3 + 0.7 * vIn);
    vec3 c = mix(vColor * 0.55, vColor * 1.2, uDark);
    gl_FragColor = vec4(c, a);
  }`;

/** نقاط على سطح تكوين لكل قسم (إحداثيات محلية حول المركز، نصف قطر ~1.6) */
function formation(key: (typeof SECTION_ORDER)[number], n: number): Float32Array {
  const out = new Float32Array(n * 3);
  const set = (i: number, x: number, y: number, z: number) => { out[i * 3] = x; out[i * 3 + 1] = y; out[i * 3 + 2] = z; };
  if (key === 'grants') {                         // كرة (منح دولية)
    out.set(fibonacciSphere(n, 1.55));
  } else if (key === 'courses') {                 // حلقات «تشغيل» متقاطعة
    for (let i = 0; i < n; i++) {
      const ring = i % 3, a = Math.random() * Math.PI * 2, r = 1.2 + ring * 0.28;
      const x = Math.cos(a) * r, y = Math.sin(a) * r;
      if (ring === 0) set(i, x, y, 0); else if (ring === 1) set(i, x, 0, y); else set(i, 0, x, y);
    }
  } else if (key === 'articles') {                // أوراق مكدسة بزوايا مختلفة
    for (let i = 0; i < n; i++) {
      const page = i % 5, tilt = (page - 2) * 0.28;
      const x = rand(-1, 1), y = rand(-1.4, 1.4);
      set(i, x * Math.cos(tilt) + page * 0.0, y, x * Math.sin(tilt) + (page - 2) * 0.3);
    }
  } else {                                        // كتب: صندوقان/ثلاثة مكدسة
    const boxes = [[0, -1.0, 0, 1.7, 0.5, 1.2], [0.15, -0.35, 0, 1.5, 0.45, 1.1], [-0.1, 0.25, 0, 1.6, 0.5, 1.15], [0.1, 0.85, 0, 1.3, 0.4, 1.0]];
    for (let i = 0; i < n; i++) {
      const b = boxes[i % boxes.length];
      const face = Math.floor(Math.random() * 3), sign = Math.random() < 0.5 ? -1 : 1;
      let x = rand(-b[3], b[3]) / 2, y = rand(-b[4], b[4]) / 2, z = rand(-b[5], b[5]) / 2;
      if (face === 0) x = sign * b[3] / 2; else if (face === 1) y = sign * b[4] / 2; else z = sign * b[5] / 2;
      set(i, b[0] + x, b[1] + y, b[2] + z);
    }
  }
  return out;
}

const factory: SceneFactory = async ({ scene, camera, renderer, state }) => {
  const N = count(state.quality, 5200);
  const group = new Group();
  scene.add(group);

  // ---- الجزيئات ----
  const geo = new BufferGeometry();
  const amb = new Float32Array(N * 3), text = await textPoints('كنوز', N), sect = new Float32Array(N * 3);
  const colors = new Float32Array(N * 3), sectColors = new Float32Array(N * 3);
  const seeds = new Float32Array(N), idxs = new Float32Array(N);
  const per = Math.ceil(N / 4);
  const forms = SECTION_ORDER.map((k) => formation(k, per));
  const tmp = new Color();
  for (let i = 0; i < N; i++) {
    const g = Math.min(3, Math.floor(i / per));
    idxs[i] = g; seeds[i] = Math.random();
    amb.set([rand(-16, 16), rand(-9, 9), rand(-10, 4)], i * 3);
    sect.set(forms[g].subarray((i - g * per) * 3, (i - g * per) * 3 + 3), i * 3);
    tmp.copy(PALETTE.blue).lerp(PALETTE.green, smoothstep(-1, 1, text[i * 3]));   // تدرج الهوية على الكلمة
    colors.set([tmp.r, tmp.g, tmp.b], i * 3);
    const sc = PALETTE[SECTION_ORDER[g]];
    sectColors.set([sc.r, sc.g, sc.b], i * 3);
  }
  geo.setAttribute('position', new BufferAttribute(amb.slice(), 3));
  geo.setAttribute('aAmb', new BufferAttribute(amb, 3));
  geo.setAttribute('aText', new BufferAttribute(text, 3));
  geo.setAttribute('aSect', new BufferAttribute(sect, 3));
  geo.setAttribute('color', new BufferAttribute(colors, 3));
  geo.setAttribute('aSectColor', new BufferAttribute(sectColors, 3));
  geo.setAttribute('aSeed', new BufferAttribute(seeds, 1));
  geo.setAttribute('aIdx', new BufferAttribute(idxs, 1));

  const centers = [new Vector3(), new Vector3(), new Vector3(), new Vector3()];
  const uniforms: Record<string, IUniform> = {
    uTime: { value: 0 }, uIntro: { value: 0 }, uMix: { value: 0 }, uSize: { value: 2.6 },
    uPR: { value: Math.min(window.devicePixelRatio || 1, 2) }, uDark: { value: 1 }, uAlpha: { value: 0.95 },
    uTextOffset: { value: new Vector3(-3.2, 0.2, 0) }, uTextScale: { value: 4.4 },
    uCenters: { value: centers }, uSectScale: { value: 1 },
  };
  const mat = new ShaderMaterial({ uniforms, vertexShader: VERT, fragmentShader: FRAG, transparent: true, depthWrite: false, blending: AdditiveBlending });
  const points = new Points(geo, mat);
  points.frustumCulled = false;
  group.add(points);

  // ---- لوحة الدوائر الإلكترونية + نبضات ----
  const circuit = new Group();
  circuit.position.set(0, -5.2, -4);
  group.add(circuit);
  const paths: Vector3[][] = [];
  const segs: number[] = [], segCols: number[] = [];
  const dirs = [[1, 0], [-1, 0], [0, 1], [0, -1], [1, 1], [-1, 1], [1, -1], [-1, -1]];
  const step = 0.9;
  const pathCount = state.quality === 'high' ? 46 : 26;
  for (let k = 0; k < pathCount; k++) {
    let x = Math.round(rand(-20, 20) / step) * step, z = Math.round(rand(-22, 6) / step) * step;
    let d = dirs[Math.floor(Math.random() * 4)];
    const pts = [new Vector3(x, 0, z)];
    const len = 5 + Math.floor(Math.random() * 7);
    const c = Math.random() < 0.5 ? PALETTE.blue : PALETTE.green;
    for (let s = 0; s < len; s++) {
      if (Math.random() < 0.35) d = dirs[Math.floor(Math.random() * dirs.length)];
      const nx = x + d[0] * step * (1 + Math.floor(Math.random() * 2)), nz = z + d[1] * step * (1 + Math.floor(Math.random() * 2));
      segs.push(x, 0, z, nx, 0, nz); segCols.push(c.r, c.g, c.b, c.r, c.g, c.b);
      x = nx; z = nz; pts.push(new Vector3(x, 0, z));
    }
    paths.push(pts);
  }
  const lg = new BufferGeometry();
  lg.setAttribute('position', new BufferAttribute(new Float32Array(segs), 3));
  lg.setAttribute('color', new BufferAttribute(new Float32Array(segCols), 3));
  const lmat = new LineBasicMaterial({ vertexColors: true, transparent: true, opacity: 0.32, blending: AdditiveBlending, depthWrite: false });
  circuit.add(new LineSegments(lg, lmat));

  const pulseN = state.quality === 'high' ? 60 : 30;
  const pg = new BufferGeometry();
  const pPos = new Float32Array(pulseN * 3), pCol = new Float32Array(pulseN * 3), pSeed = new Float32Array(pulseN);
  const pulses = Array.from({ length: pulseN }, (_, i) => ({ path: paths[i % paths.length], t: Math.random() * 5, speed: rand(0.6, 1.6) }));
  pulses.forEach((_, i) => { const c = i % 2 ? PALETTE.green : PALETTE.blue; pCol.set([c.r, c.g, c.b], i * 3); pSeed[i] = Math.random(); });
  pg.setAttribute('position', new BufferAttribute(pPos, 3));
  pg.setAttribute('color', new BufferAttribute(pCol, 3));
  pg.setAttribute('aSeed', new BufferAttribute(pSeed, 1));
  const pmat = createParticleMaterial(3.2, 1, 0);
  const pulsePts = new Points(pg, pmat);
  pulsePts.frustumCulled = false;
  circuit.add(pulsePts);

  let intro = 0;
  const layout = (aspect: number) => {
    const portrait = aspect < 1;
    uniforms.uTextOffset.value.set(portrait ? 0 : -3.4, portrait ? 3.2 : 0.2, 0);
    uniforms.uTextScale.value = portrait ? 2.6 : 4.4;
    // مواقع التجمعات: صف من 4 (يمين←يسار في RTL: كورسات أولاً) أو 2×2 على الموبايل
    const halfW = Math.tan((camera.fov * Math.PI) / 360) * camera.position.z * aspect;
    const sc = portrait ? 0.55 : Math.min(1, halfW / 8);
    uniforms.uSectScale.value = sc;
    SECTION_ORDER.forEach((_, i) => {
      if (portrait) centers[i].set(i % 2 === 0 ? halfW * 0.5 : -halfW * 0.5, i < 2 ? 1.2 : -2.0, 0);
      else centers[i].set((1.5 - i) * (halfW * 0.5), -0.4, 0);
    });
  };
  layout(state.aspect);

  const inst = {
    opacity: 1,
    resize(s: typeof state) { layout(s.aspect); },
    update(s: typeof state) {
      intro = Math.min(1, intro + s.dt / 2.8);
      const sv = s.scrollY / Math.max(1, s.vh);
      uniforms.uTime.value = s.time;
      uniforms.uPR.value = renderer.getPixelRatio();
      uniforms.uIntro.value = intro;
      uniforms.uMix.value = smoothstep(0.35, 1.0, sv);
      uniforms.uDark.value += ((s.dark ? 1 : 0) - uniforms.uDark.value) * 0.12;
      const blending = s.dark ? AdditiveBlending : NormalBlending;
      if (mat.blending !== blending) { mat.blending = blending; lmat.blending = blending; mat.needsUpdate = true; lmat.needsUpdate = true; }
      tickParticles(pmat, s.time, s.dark, renderer.getPixelRatio());
      // نبضات الدوائر
      const arr = pg.attributes.position.array as Float32Array;
      pulses.forEach((p, i) => {
        p.t += s.dt * p.speed;
        const segCount = p.path.length - 1;
        const f = p.t % segCount, a = Math.floor(f), b = Math.min(segCount, a + 1), k = f - a;
        arr[i * 3] = p.path[a].x + (p.path[b].x - p.path[a].x) * k;
        arr[i * 3 + 1] = 0.05;
        arr[i * 3 + 2] = p.path[a].z + (p.path[b].z - p.path[a].z) * k;
      });
      pg.attributes.position.needsUpdate = true;
      // كاميرا: parallax خفيف + حركة مع التمرير
      group.rotation.y += (s.pointer.x * 0.12 - group.rotation.y) * Math.min(1, s.dt * 2);
      group.rotation.x += (-s.pointer.y * 0.06 - group.rotation.x) * Math.min(1, s.dt * 2);
      camera.position.y = -Math.min(sv, 2) * 0.35;
      inst.opacity = 1 - 0.45 * smoothstep(0.9, 1.4, sv) - 0.4 * smoothstep(1.6, 2.6, sv);
    },
    dispose() { geo.dispose(); mat.dispose(); lg.dispose(); lmat.dispose(); pg.dispose(); pmat.dispose(); },
  };
  return inst;
};

export default factory;
