// 404: صندوق كنز سلكي يتبع المؤشر ويفتح غطاءه كلما اقتربت منه، تتطاير منه شرارات
import { AdditiveBlending, BoxGeometry, BufferAttribute, BufferGeometry, Color, EdgesGeometry, Group, LineBasicMaterial, LineSegments, NormalBlending, Points } from 'three';
import type { SceneFactory } from '../engine';
import { PALETTE, createParticleMaterial, tickParticles } from '../utils/particles';

const factory: SceneFactory = ({ scene, camera, renderer, state }) => {
  const chest = new Group();
  chest.position.set(0, -1.7, 0);
  chest.scale.setScalar(0.5);
  scene.add(chest);
  const lineMat = new LineBasicMaterial({ color: PALETTE.grants, transparent: true, opacity: 0.95, blending: AdditiveBlending, depthWrite: false });
  const bodyG = new EdgesGeometry(new BoxGeometry(3, 1.7, 2));
  const body = new LineSegments(bodyG, lineMat); body.position.y = -0.85; chest.add(body);
  const lidPivot = new Group(); lidPivot.position.set(0, 0, -1); chest.add(lidPivot);
  const lidG = new EdgesGeometry(new BoxGeometry(3, 0.8, 2));
  const lid = new LineSegments(lidG, lineMat); lid.position.set(0, 0.4, 1); lidPivot.add(lid);
  const bandG = new EdgesGeometry(new BoxGeometry(0.4, 1.72, 2.05));
  const band = new LineSegments(bandG, new LineBasicMaterial({ color: PALETTE.articles, transparent: true, opacity: 0.9, blending: AdditiveBlending, depthWrite: false }));
  band.position.y = -0.85; chest.add(band);

  // شرارات صاعدة من الصندوق (دورة كاملة داخل الـ CPU: عددها صغير)
  const n = state.quality === 'high' ? 160 : 80;
  const pos = new Float32Array(n * 3), col = new Float32Array(n * 3), seed = new Float32Array(n);
  const life = new Float32Array(n);
  const c = new Color();
  for (let i = 0; i < n; i++) { c.copy(Math.random() < 0.5 ? PALETTE.grants : PALETTE.green); col.set([c.r, c.g, c.b], i * 3); seed[i] = Math.random(); life[i] = Math.random(); }
  const g = new BufferGeometry();
  g.setAttribute('position', new BufferAttribute(pos, 3)); g.setAttribute('color', new BufferAttribute(col, 3)); g.setAttribute('aSeed', new BufferAttribute(seed, 1));
  const mat = createParticleMaterial(5, 1, 0);
  const sparks = new Points(g, mat); sparks.frustumCulled = false; scene.add(sparks);

  camera.position.set(0, 1.5, 9);
  let open = 0;
  return {
    update(s) {
      tickParticles(mat, s.time, s.dark, renderer.getPixelRatio());
      lineMat.blending = s.dark ? AdditiveBlending : NormalBlending;
      const near = 1 - Math.min(1, Math.hypot(s.pointer.x, s.pointer.y) * 0.9);
      open += (near - open) * Math.min(1, s.dt * 3);
      lidPivot.rotation.x = -open * 0.95;
      chest.rotation.y += (s.pointer.x * 0.8 - chest.rotation.y) * Math.min(1, s.dt * 2);
      chest.rotation.x += (-s.pointer.y * 0.25 - chest.rotation.x) * Math.min(1, s.dt * 2);
      const arr = g.attributes.position.array as Float32Array;
      for (let i = 0; i < n; i++) {
        life[i] += s.dt * (0.25 + seed[i] * 0.4) * (0.3 + open);
        if (life[i] > 1) life[i] = 0;
        const t = life[i];
        arr[i * 3] = (seed[i] - 0.5) * 2.4 * (0.4 + t) + Math.sin(t * 9 + seed[i] * 20) * 0.3;
        arr[i * 3 + 1] = 0.2 + t * 5.5;
        arr[i * 3 + 2] = (seed[(i * 7) % n] - 0.5) * 1.6;
      }
      g.attributes.position.needsUpdate = true;
    },
    dispose() { bodyG.dispose(); lidG.dispose(); bandG.dispose(); lineMat.dispose(); g.dispose(); mat.dispose(); },
  };
};

export default factory;
