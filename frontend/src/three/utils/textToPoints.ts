// نقاط من نص عربي: نرسم الكلمة على canvas 2D مخفي (المتصفح يشكّل الحروف ويصل بينها صح بخط Cairo)
// ثم نسحب إحداثيات البكسلات المعبأة كأهداف للجزيئات. النص الحقيقي يبقى في DOM (SEO وقارئ الشاشة).
export async function textPoints(text: string, n: number): Promise<Float32Array> {
  const font = '800 300px "Cairo Variable", Cairo, Tahoma, sans-serif';
  try { await document.fonts.load(font, text); await document.fonts.ready; } catch { /* نكمل بخط بديل */ }

  const w = 1100, h = 460;
  const c = document.createElement('canvas');
  c.width = w; c.height = h;
  const ctx = c.getContext('2d', { willReadFrequently: true });
  const out = new Float32Array(n * 3);
  if (!ctx) return out;
  ctx.fillStyle = '#fff';
  ctx.font = font;
  ctx.direction = 'rtl';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(text, w / 2, h / 2 + 18);

  const data = ctx.getImageData(0, 0, w, h).data;
  const pts: number[] = [];
  for (let y = 0; y < h; y += 3) {
    for (let x = 0; x < w; x += 3) {
      if (data[(y * w + x) * 4 + 3] > 140) pts.push(x, y);
    }
  }
  const m = pts.length / 2;
  for (let i = 0; i < n; i++) {
    // عيّنة عشوائية مع اهتزاز بسيط حتى لا تظهر شبكة منتظمة
    const k = m ? Math.floor(Math.random() * m) : 0;
    const px = (pts[k * 2] ?? w / 2) + (Math.random() - 0.5) * 3;
    const py = (pts[k * 2 + 1] ?? h / 2) + (Math.random() - 0.5) * 3;
    out[i * 3] = (px / w - 0.5) * 2;                 // -1..1
    out[i * 3 + 1] = -((py / h - 0.5) * 2) * (h / w); // يحافظ على النسبة
    out[i * 3 + 2] = (Math.random() - 0.5) * 0.12;
  }
  return out;
}
