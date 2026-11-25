// الكتب والملخصات: رفوف من كتب نيون (صناديق instanced بحواف مضيئة) تطفو وتتمايل مع المؤشر (بنفسجي)
import { AdditiveBlending, BoxGeometry, InstancedBufferAttribute, InstancedBufferGeometry, Mesh, NormalBlending, ShaderMaterial } from 'three';
import type { SceneFactory } from '../engine';
import { PALETTE, rand } from '../utils/particles';

const VERT = /* glsl */ `
  attribute vec3 aOffset; attribute vec3 aScale; attribute float aSeed;
  uniform float uTime; uniform vec2 uPointer;
  varying vec2 vUv; varying float vSeed; varying vec3 vN;
  void main() {
    vUv = uv; vSeed = aSeed; vN = normal;
    vec3 p = position * aScale;
    float tilt = sin(uTime * 0.5 + aSeed * 8.0) * 0.06 + uPointer.x * 0.08 * (aSeed - 0.5);
    float c = cos(tilt), s = sin(tilt);
    p = vec3(c * p.x - s * p.y, s * p.x + c * p.y, p.z);
    vec3 o = aOffset;
    o.y += sin(uTime * 0.6 + aSeed * 12.0) * 0.12;
    o.z += uPointer.x * (aSeed - 0.5) * 0.8;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(p + o, 1.0);
  }`;
const FRAG = /* glsl */ `
  uniform vec3 uColor; uniform float uDark;
  varying vec2 vUv; varying float vSeed; varying vec3 vN;
  void main() {
    float e = min(min(vUv.x, 1.0 - vUv.x), min(vUv.y, 1.0 - vUv.y));
    float edge = 1.0 - smoothstep(0.0, 0.07, e);
    float spine = step(abs(vN.z), 0.5) * 0.0;
    vec3 tint = mix(uColor, vec3(0.78, 0.7, 1.0), vSeed * 0.5);
    float a = 0.1 + edge * 0.85 + spine;
    gl_FragColor = vec4(mix(tint * 0.6, tint * 1.1, uDark), a * (0.55 + 0.45 * uDark));
  }`;

const factory: SceneFactory = ({ scene, camera, state }) => {
  const rows = 3, perRow = state.quality === 'high' ? 11 : 7;
  const n = rows * perRow;
  const base = new BoxGeometry(1, 1, 1);
  const geo = new InstancedBufferGeometry();
  geo.index = base.index;
  geo.attributes.position = base.attributes.position; geo.attributes.uv = base.attributes.uv; geo.attributes.normal = base.attributes.normal;
  const off = new Float32Array(n * 3), sc = new Float32Array(n * 3), seed = new Float32Array(n);
  let k = 0;
  for (let r = 0; r < rows; r++) {
    let x = -15 + r * 0.8;
    for (let i = 0; i < perRow; i++) {
      const w = rand(0.35, 0.7), h = rand(1.5, 2.6), d = rand(1.0, 1.5);
      off.set([x + w / 2, -3.6 + r * 3.2 + h / 2 - 1, -5 - r * 1.2], k * 3);
      sc.set([w, h, d], k * 3);
      seed[k] = Math.random();
      x += w + 0.12; k++;
    }
  }
  geo.setAttribute('aOffset', new InstancedBufferAttribute(off, 3));
  geo.setAttribute('aScale', new InstancedBufferAttribute(sc, 3));
  geo.setAttribute('aSeed', new InstancedBufferAttribute(seed, 1));
  geo.instanceCount = n;

  const mat = new ShaderMaterial({
    uniforms: { uTime: { value: 0 }, uPointer: { value: { x: 0, y: 0 } }, uColor: { value: PALETTE.books.clone() }, uDark: { value: 1 } },
    vertexShader: VERT, fragmentShader: FRAG, transparent: true, depthWrite: false, blending: AdditiveBlending,
  });
  const mesh = new Mesh(geo, mat);
  mesh.frustumCulled = false;
  scene.add(mesh);

  return {
    update(s) {
      mat.uniforms.uTime.value = s.time;
      (mat.uniforms.uPointer.value as { x: number; y: number }).x = s.pointer.x;
      mat.uniforms.uDark.value += ((s.dark ? 1 : 0) - mat.uniforms.uDark.value) * 0.12;
      const b = s.dark ? AdditiveBlending : NormalBlending;
      if (mat.blending !== b) { mat.blending = b; mat.needsUpdate = true; }
      camera.position.x = s.pointer.x * 0.6;
      camera.position.y = -s.scroll * 3 + s.pointer.y * 0.3;
    },
    dispose() { geo.dispose(); base.dispose(); mat.dispose(); },
  };
};

export default factory;
