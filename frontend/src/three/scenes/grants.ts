// المنح والتدريبات: كرة أرضية من نقاط، وأقواس ضوء تصل بين الدول وتجري عليها شرارات (كهرماني)
import { AdditiveBlending, BufferAttribute, BufferGeometry, Color, Group, Line, LineBasicMaterial, NormalBlending, Points, QuadraticBezierCurve3, Vector3 } from 'three';
import type { SceneFactory } from '../engine';
import { PALETTE, count, createParticleMaterial, fibonacciSphere, rand, tickParticles } from '../utils/particles';

const factory: SceneFactory = ({ scene, camera, renderer, state }) => {
  const R = 3.6;
  const globe = new Group();
  globe.position.set(-4.2, 0, -1);
  globe.rotation.z = 0.35;
  scene.add(globe);

  const n = count(state.quality, 2600);
  const pos = fibonacciSphere(n, R), col = new Float32Array(n * 3), seed = new Float32Array(n);
  const c = new Color();
  for (let i = 0; i < n; i++) { c.copy(PALETTE.grants).lerp(new Color('#fff7e0'), Math.random() * 0.5); col.set([c.r, c.g, c.b], i * 3); seed[i] = Math.random(); }
  const geo = new BufferGeometry();
  geo.setAttribute('position', new BufferAttribute(pos, 3)); geo.setAttribute('color', new BufferAttribute(col, 3)); geo.setAttribute('aSeed', new BufferAttribute(seed, 1));
  const mat = createParticleMaterial(1.5, 0.9, 0.04);
  const pts = new Points(geo, mat); pts.frustumCulled = false; globe.add(pts);

  // أقواس بين نقاط عشوائية على الكرة
  const arcN = state.quality === 'high' ? 14 : 8;
  const lineMat = new LineBasicMaterial({ color: PALETTE.grants, transparent: true, opacity: 0.55, blending: AdditiveBlending, depthWrite: false });
  const curves: QuadraticBezierCurve3[] = [];
  const rp = () => new Vector3(rand(-1, 1), rand(-1, 1), rand(-1, 1)).normalize().multiplyScalar(R);
  for (let i = 0; i < arcN; i++) {
    const a = rp(), b = rp();
    const mid = a.clone().add(b).multiplyScalar(0.5).normalize().multiplyScalar(R * (1.3 + a.distanceTo(b) * 0.06));
    const curve = new QuadraticBezierCurve3(a, mid, b);
    curves.push(curve);
    const g = new BufferGeometry().setFromPoints(curve.getPoints(48));
    globe.add(new Line(g, lineMat));
  }
  // شرارات
  const sGeo = new BufferGeometry();
  const sPos = new Float32Array(arcN * 3), sCol = new Float32Array(arcN * 3), sSeed = new Float32Array(arcN);
  for (let i = 0; i < arcN; i++) { sCol.set([1, 0.9, 0.6], i * 3); sSeed[i] = 1; }
  sGeo.setAttribute('position', new BufferAttribute(sPos, 3)); sGeo.setAttribute('color', new BufferAttribute(sCol, 3)); sGeo.setAttribute('aSeed', new BufferAttribute(sSeed, 1));
  const sMat = createParticleMaterial(6, 1, 0);
  const sparks = new Points(sGeo, sMat); sparks.frustumCulled = false; globe.add(sparks);
  const ts = Array.from({ length: arcN }, () => Math.random());
  const tmp = new Vector3();

  return {
    update(s) {
      const pr = renderer.getPixelRatio();
      tickParticles(mat, s.time, s.dark, pr); tickParticles(sMat, s.time, s.dark, pr);
      lineMat.blending = s.dark ? AdditiveBlending : NormalBlending;
      globe.rotation.y += s.dt * 0.12;
      globe.rotation.x += (-s.pointer.y * 0.25 - globe.rotation.x) * Math.min(1, s.dt * 2);
      const arr = sGeo.attributes.position.array as Float32Array;
      curves.forEach((cv, i) => { ts[i] = (ts[i] + s.dt * 0.22) % 1; cv.getPoint(ts[i], tmp); arr.set([tmp.x, tmp.y, tmp.z], i * 3); });
      sGeo.attributes.position.needsUpdate = true;
      camera.position.y = -s.scroll * 3;
    },
    dispose() { geo.dispose(); mat.dispose(); lineMat.dispose(); sGeo.dispose(); sMat.dispose(); },
  };
};

export default factory;
