// المقالات: أوراق طافية تنثني في الـ vertex shader وتحمل أسطر نص مضيئة (أخضر)
import { AdditiveBlending, DoubleSide, InstancedBufferAttribute, InstancedBufferGeometry, Mesh, NormalBlending, PlaneGeometry, ShaderMaterial } from 'three';
import type { SceneFactory } from '../engine';
import { PALETTE, count, rand } from '../utils/particles';

const VERT = /* glsl */ `
  attribute vec3 aOffset; attribute float aSeed;
  uniform float uTime;
  varying vec2 vUv; varying float vSeed; varying float vDepth;
  mat3 rotY(float a) { float c = cos(a), s = sin(a); return mat3(c, 0., -s, 0., 1., 0., s, 0., c); }
  mat3 rotZ(float a) { float c = cos(a), s = sin(a); return mat3(c, s, 0., -s, c, 0., 0., 0., 1.); }
  void main() {
    vUv = uv; vSeed = aSeed;
    vec3 p = position;
    p.z += sin(p.x * 2.2 + uTime * 0.9 + aSeed * 9.0) * 0.12 * (1.0 - uv.y * 0.4);   // انثناء الورقة
    p = rotZ(sin(uTime * 0.2 + aSeed * 7.0) * 0.5) * rotY(uTime * (0.15 + aSeed * 0.25) + aSeed * 6.28) * p;
    vec3 o = aOffset;
    o.y += sin(uTime * 0.35 + aSeed * 11.0) * 0.6;
    vec4 mv = modelViewMatrix * vec4(p + o, 1.0);
    vDepth = -mv.z;
    gl_Position = projectionMatrix * mv;
  }`;
const FRAG = /* glsl */ `
  uniform vec3 uColor; uniform float uDark;
  varying vec2 vUv; varying float vSeed; varying float vDepth;
  void main() {
    float lines = step(0.5, fract(vUv.y * 16.0)) * step(0.12, vUv.x) * step(vUv.x, 0.88 - vSeed * 0.25) * step(0.1, vUv.y) * step(vUv.y, 0.9);
    float edge = 1.0 - smoothstep(0.0, 0.035, min(min(vUv.x, 1.0 - vUv.x), min(vUv.y, 1.0 - vUv.y)));
    float a = (0.1 + lines * 0.35 + edge * 0.7) * smoothstep(40.0, 8.0, vDepth);
    gl_FragColor = vec4(mix(uColor * 0.6, uColor * 1.1, uDark), a * (0.55 + 0.45 * uDark));
  }`;

const factory: SceneFactory = ({ scene, camera, state }) => {
  const n = count(state.quality, 46);
  const base = new PlaneGeometry(1.4, 1.9, 8, 10);
  const geo = new InstancedBufferGeometry();
  geo.index = base.index; geo.attributes.position = base.attributes.position; geo.attributes.uv = base.attributes.uv;
  const off = new Float32Array(n * 3), seed = new Float32Array(n);
  for (let i = 0; i < n; i++) { off.set([rand(-14, 12), rand(-6, 6), rand(-9, 2)], i * 3); seed[i] = Math.random(); }
  geo.setAttribute('aOffset', new InstancedBufferAttribute(off, 3));
  geo.setAttribute('aSeed', new InstancedBufferAttribute(seed, 1));
  geo.instanceCount = n;

  const mat = new ShaderMaterial({
    uniforms: { uTime: { value: 0 }, uColor: { value: PALETTE.articles.clone() }, uDark: { value: 1 } },
    vertexShader: VERT, fragmentShader: FRAG, transparent: true, depthWrite: false, side: DoubleSide, blending: AdditiveBlending,
  });
  const mesh = new Mesh(geo, mat);
  mesh.frustumCulled = false;
  scene.add(mesh);

  return {
    update(s) {
      mat.uniforms.uTime.value = s.time;
      mat.uniforms.uDark.value += ((s.dark ? 1 : 0) - mat.uniforms.uDark.value) * 0.12;
      const b = s.dark ? AdditiveBlending : NormalBlending;
      if (mat.blending !== b) { mat.blending = b; mat.needsUpdate = true; }
      mesh.rotation.y += (s.pointer.x * 0.15 - mesh.rotation.y) * Math.min(1, s.dt * 1.5);
      mesh.rotation.x += (-s.pointer.y * 0.08 - mesh.rotation.x) * Math.min(1, s.dt * 1.5);
      camera.position.y = -s.scroll * 3;
    },
    dispose() { geo.dispose(); base.dispose(); mat.dispose(); },
  };
};

export default factory;
