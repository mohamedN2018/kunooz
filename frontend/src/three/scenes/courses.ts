// الكورسات: عُقد دروس متصلة بمسار، تدور حول كل عقدة حلقة «تشغيل»، ونبضات تسري بين العقد (أزرق)
import { AdditiveBlending, BufferAttribute, BufferGeometry, Color, Group, Line, LineBasicMaterial, LineLoop, NormalBlending, Points } from 'three';
import type { SceneFactory } from '../engine';
import { PALETTE, count, createParticleMaterial, rand, tickParticles } from '../utils/particles';

function circle(radius: number, segs = 64): BufferGeometry {
  const a = new Float32Array(segs * 3);
  for (let i = 0; i < segs; i++) { const t = (i / segs) * Math.PI * 2; a.set([Math.cos(t) * radius, Math.sin(t) * radius, 0], i * 3); }
  const g = new BufferGeometry();
  g.setAttribute('position', new BufferAttribute(a, 3));
  return g;
}

const factory: SceneFactory = ({ scene, camera, renderer, state }) => {
  const root = new Group();
  root.position.set(-3.2, 0, 0);
  scene.add(root);

  const nodes: { x: number; y: number; z: number; r: number }[] = [];
  const total = 8;
  for (let i = 0; i < total; i++) {
    const t = i / (total - 1);
    nodes.push({ x: (t - 0.5) * 11, y: Math.sin(t * Math.PI * 1.6) * 2.4, z: Math.cos(t * 4) * 1.5, r: 0.55 + (i % 3) * 0.18 });
  }

  const lineMat = new LineBasicMaterial({ color: PALETTE.courses, transparent: true, opacity: 0.7, blending: AdditiveBlending, depthWrite: false });
  const rings: LineLoop[] = [];
  nodes.forEach((n, i) => {
    const ring = new LineLoop(circle(n.r), lineMat);
    ring.position.set(n.x, n.y, n.z);
    ring.rotation.set(rand(0, 1.2), rand(0, 1.2), 0);
    root.add(ring); rings.push(ring);
    if (i % 2 === 0) { const outer = new LineLoop(circle(n.r * 1.5), lineMat); outer.position.copy(ring.position); outer.rotation.set(rand(0.6, 1.6), rand(0, 1), 0); root.add(outer); rings.push(outer); }
  });

  // مسار يصل العقد
  const path = new Float32Array(nodes.length * 3);
  nodes.forEach((n, i) => path.set([n.x, n.y, n.z], i * 3));
  const pg = new BufferGeometry();
  pg.setAttribute('position', new BufferAttribute(path, 3));
  root.add(new Line(pg, lineMat));

  // العقد + النبضات + غبار
  const nGeo = new BufferGeometry();
  const nPos = new Float32Array((nodes.length + 14) * 3), nCol = new Float32Array((nodes.length + 14) * 3), nSeed = new Float32Array(nodes.length + 14);
  const c = new Color();
  nodes.forEach((n, i) => { nPos.set([n.x, n.y, n.z], i * 3); c.set('#bfdbfe'); nCol.set([c.r, c.g, c.b], i * 3); nSeed[i] = 1; });
  const pulses = Array.from({ length: 14 }, () => ({ t: Math.random() * (nodes.length - 1), s: rand(0.4, 1.1) }));
  pulses.forEach((_, k) => { const i = nodes.length + k; c.copy(PALETTE.courses); nCol.set([c.r, c.g, c.b], i * 3); nSeed[i] = 0.6; });
  nGeo.setAttribute('position', new BufferAttribute(nPos, 3));
  nGeo.setAttribute('color', new BufferAttribute(nCol, 3));
  nGeo.setAttribute('aSeed', new BufferAttribute(nSeed, 1));
  const nMat = createParticleMaterial(5.5, 1, 0);
  const nPts = new Points(nGeo, nMat); nPts.frustumCulled = false; root.add(nPts);

  const n2 = count(state.quality, 900);
  const dPos = new Float32Array(n2 * 3), dCol = new Float32Array(n2 * 3), dSeed = new Float32Array(n2);
  for (let i = 0; i < n2; i++) { dPos.set([rand(-17, 15), rand(-9, 9), rand(-10, 4)], i * 3); c.copy(PALETTE.blue).lerp(PALETTE.green, Math.random() * 0.4); dCol.set([c.r, c.g, c.b], i * 3); dSeed[i] = Math.random(); }
  const dGeo = new BufferGeometry();
  dGeo.setAttribute('position', new BufferAttribute(dPos, 3)); dGeo.setAttribute('color', new BufferAttribute(dCol, 3)); dGeo.setAttribute('aSeed', new BufferAttribute(dSeed, 1));
  const dMat = createParticleMaterial(1.3, 0.7, 0.3);
  const dust = new Points(dGeo, dMat); dust.frustumCulled = false; scene.add(dust);

  return {
    opacity: 1,
    update(s) {
      const pr = renderer.getPixelRatio();
      tickParticles(nMat, s.time, s.dark, pr); tickParticles(dMat, s.time, s.dark, pr);
      lineMat.blending = s.dark ? AdditiveBlending : NormalBlending; lineMat.opacity = s.dark ? 0.7 : 0.9;
      rings.forEach((r, i) => { r.rotation.z += s.dt * (0.25 + (i % 4) * 0.1); r.rotation.x += s.dt * 0.12; });
      const arr = nGeo.attributes.position.array as Float32Array;
      pulses.forEach((p, k) => {
        p.t = (p.t + s.dt * p.s) % (nodes.length - 1);
        const a = Math.floor(p.t), b = a + 1, f = p.t - a, i = (nodes.length + k) * 3;
        arr[i] = nodes[a].x + (nodes[b].x - nodes[a].x) * f; arr[i + 1] = nodes[a].y + (nodes[b].y - nodes[a].y) * f; arr[i + 2] = nodes[a].z + (nodes[b].z - nodes[a].z) * f;
      });
      nGeo.attributes.position.needsUpdate = true;
      root.rotation.y += (s.pointer.x * 0.25 - root.rotation.y) * Math.min(1, s.dt * 2);
      root.rotation.x += (-s.pointer.y * 0.12 - root.rotation.x) * Math.min(1, s.dt * 2);
      camera.position.y = -s.scroll * 3;
    },
    dispose() { lineMat.dispose(); nGeo.dispose(); nMat.dispose(); dGeo.dispose(); dMat.dispose(); pg.dispose(); rings.forEach((r) => r.geometry.dispose()); },
  };
};

export default factory;
