// مشهد هادئ عام (دخول/بحث/مقال/افتراضي): حقل جزيئات يتحرك ببطء مع parallax للمؤشر.
// عند التركيز على أي حقل بحث تتجمع الجزيئات وتشتد إضاءتها قليلاً. لون المشهد من <body data-scene-tone="courses|articles|grants|books">.
import { BufferAttribute, BufferGeometry, Color, Points } from 'three';
import type { SceneFactory } from '../engine';
import { PALETTE, count, createParticleMaterial, rand, tickParticles, type SectionKey } from '../utils/particles';

const factory: SceneFactory = ({ scene, camera, renderer, state }) => {
  const n = count(state.quality, 1700);
  const tone = (document.body.dataset.sceneTone || '') as SectionKey;
  const accent = PALETTE[tone] ?? null;

  const pos = new Float32Array(n * 3), col = new Float32Array(n * 3), seed = new Float32Array(n);
  const c = new Color();
  for (let i = 0; i < n; i++) {
    pos.set([rand(-18, 18), rand(-11, 11), rand(-12, 5)], i * 3);
    seed[i] = Math.random();
    if (accent && Math.random() < 0.55) c.copy(accent);
    else c.copy(PALETTE.blue).lerp(PALETTE.green, Math.random());
    col.set([c.r, c.g, c.b], i * 3);
  }
  const geo = new BufferGeometry();
  geo.setAttribute('position', new BufferAttribute(pos, 3));
  geo.setAttribute('color', new BufferAttribute(col, 3));
  geo.setAttribute('aSeed', new BufferAttribute(seed, 1));
  const mat = createParticleMaterial(1.5, 0.85, 0.35);
  const points = new Points(geo, mat);
  points.frustumCulled = false;
  scene.add(points);

  let focus = 0, focusTarget = 0;
  const isSearch = (t: EventTarget | null) => t instanceof HTMLElement && (t.matches('[data-search-input], #kz-search-input'));
  const onIn = (e: Event) => { if (isSearch(e.target)) focusTarget = 1; };
  const onOut = (e: Event) => { if (isSearch(e.target)) focusTarget = 0; };
  window.addEventListener('focusin', onIn);
  window.addEventListener('focusout', onOut);

  return {
    update(s) {
      focus += (focusTarget - focus) * Math.min(1, s.dt * 3);
      tickParticles(mat, s.time * (1 + focus * 1.5), s.dark, renderer.getPixelRatio());
      mat.uniforms.uAlpha.value = 0.85 + focus * 0.15;
      mat.uniforms.uDrift.value = 0.35 - focus * 0.2;
      points.rotation.y += (s.pointer.x * 0.2 - points.rotation.y) * Math.min(1, s.dt * 1.5);
      points.rotation.x += (-s.pointer.y * 0.1 - points.rotation.x) * Math.min(1, s.dt * 1.5);
      camera.position.z = 12 - focus * 2.5;
      camera.position.y = -s.scroll * 3;
    },
    dispose() {
      window.removeEventListener('focusin', onIn);
      window.removeEventListener('focusout', onOut);
      geo.dispose(); mat.dispose();
    },
  };
};

export default factory;
