// رسم الدخول والخروج: SVG خطي يدوي (بلا مكتبة) + tooltip بلوحة المفاتيح + جدول بيانات بديل لقارئ الشاشة.
// البيانات من <script id="flow-data" type="application/json"> (json_script) والعناصر: #flowChart و #flowTable.
interface FlowData { labels: string[]; entries: number[]; exits: number[]; hourly: boolean }

const NS = 'http://www.w3.org/2000/svg';

function svgEl<K extends keyof SVGElementTagNameMap>(name: K, attrs: Record<string, string | number>, parent?: Element): SVGElementTagNameMap[K] {
  const n = document.createElementNS(NS, name);
  for (const k in attrs) n.setAttribute(k, String(attrs[k]));
  parent?.appendChild(n);
  return n;
}

export function initFlowChart(): void {
  const host = document.getElementById('flowChart');
  const src = document.getElementById('flow-data');
  const table = document.getElementById('flowTable');
  if (!host || !src?.textContent) return;
  const data = JSON.parse(src.textContent) as FlowData;
  const css = (v: string) => getComputedStyle(host).getPropertyValue(v).trim();
  const series = [
    { key: 'entries' as const, name: 'دخول', color: '--kz-s1' },
    { key: 'exits' as const, name: 'خروج', color: '--kz-s2' },
  ];

  // جدول البيانات (بديل الرسم لقارئ الشاشة والطباعة) — textContent فقط
  if (table) {
    table.textContent = '';
    data.labels.forEach((label, i) => {
      const tr = document.createElement('tr');
      [label, data.entries[i], data.exits[i]].forEach((v, k) => {
        const td = document.createElement('td');
        td.dataset.label = ['', 'دخول', 'خروج'][k];
        td.textContent = String(v);
        tr.appendChild(td);
      });
      table.appendChild(tr);
    });
  }

  function draw(): void {
    host!.querySelectorAll('svg,.kz-tip').forEach((n) => n.remove());
    const n = data.labels.length;
    const W = Math.max(host!.clientWidth, 280), H = 260, padL = 36, padR = 12, padT = 12, padB = 28;
    const max = Math.max(1, ...data.entries, ...data.exits);
    const nice = Math.pow(10, Math.floor(Math.log10(max)));
    const top = Math.max(4, Math.ceil(max / nice) * nice);
    // الزمن يتقدم يساراً→يميناً في الرسوم حتى في الواجهات العربية (عرف الأرقام والتواريخ)
    const x = (i: number) => padL + (n <= 1 ? (W - padL - padR) / 2 : (i * (W - padL - padR)) / (n - 1));
    const y = (v: number) => padT + (H - padT - padB) * (1 - v / top);
    const svg = svgEl('svg', { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: 'group', 'aria-label': 'رسم خطي لعدد الزيارات الداخلة والخارجة (البيانات الكاملة في الجدول أسفل الرسم)', direction: 'ltr' }, host!);

    for (let t = 0; t <= 4; t++) {
      const v = (top * t) / 4, yy = y(v);
      svgEl('line', { x1: padL, x2: W - padR, y1: yy, y2: yy, stroke: css(t === 0 ? '--kz-muted' : '--kz-line'), 'stroke-width': 1, opacity: t === 0 ? 0.5 : 1 }, svg);
      svgEl('text', { x: padL - 6, y: yy + 4, 'text-anchor': 'end', 'font-size': 11, fill: css('--kz-muted') }, svg).textContent = String(Math.round(v));
    }
    const step = Math.max(1, Math.ceil(n / Math.max(1, Math.floor((W - padL - padR) / 52))));
    data.labels.forEach((l, i) => {
      if (i % step) return;
      svgEl('text', { x: x(i), y: H - 8, 'text-anchor': 'middle', 'font-size': 11, fill: css('--kz-muted') }, svg).textContent = l;
    });
    series.forEach((s) => {
      const d = data[s.key].map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join(' ');
      svgEl('path', { d, fill: 'none', stroke: css(s.color), 'stroke-width': 2.25, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' }, svg);
    });
    // آخر نقطة لكل سلسلة: علامة بحلقة بلون السطح
    if (n > 0) series.forEach((s) => svgEl('circle', { cx: x(n - 1), cy: y(data[s.key][n - 1]), r: 4, fill: css(s.color), stroke: css('--kz-surface'), 'stroke-width': 2 }, svg));

    // طبقة التفاعل: خط عمودي يلتقط أقرب نقطة + tooltip يعرض السلسلتين
    const cross = svgEl('line', { y1: padT, y2: H - padB, stroke: css('--kz-muted'), 'stroke-width': 1, visibility: 'hidden' }, svg);
    const dots = series.map((s) => svgEl('circle', { r: 4, fill: css(s.color), stroke: css('--kz-surface'), 'stroke-width': 2, visibility: 'hidden' }, svg));
    const hit = svgEl('rect', { x: padL, y: padT, width: W - padL - padR, height: H - padT - padB, fill: 'transparent', tabindex: 0, role: 'img', 'aria-label': 'الرسم التفاعلي: استخدم الأسهم للتنقل بين النقاط' }, svg);
    const tip = document.createElement('div');
    tip.className = 'kz-tip';
    host!.appendChild(tip);

    const show = (i: number): void => {
      if (i < 0 || i >= n) return;
      cross.setAttribute('x1', String(x(i))); cross.setAttribute('x2', String(x(i))); cross.setAttribute('visibility', 'visible');
      series.forEach((s, k) => { dots[k].setAttribute('cx', String(x(i))); dots[k].setAttribute('cy', String(y(data[s.key][i]))); dots[k].setAttribute('visibility', 'visible'); });
      tip.textContent = '';
      const head = document.createElement('div');
      head.className = 'kz-tip__head';
      head.textContent = data.labels[i];
      tip.appendChild(head);
      series.forEach((s) => {
        const row = document.createElement('div');
        row.className = 'kz-tip__row';
        const b = document.createElement('b');
        b.textContent = String(data[s.key][i]);
        const sp = document.createElement('span');
        const key = document.createElement('i');
        key.style.background = css(s.color);
        sp.append(key, document.createTextNode(s.name));
        row.append(b, sp);
        tip.appendChild(row);
      });
      tip.style.display = 'block';
      const scale = host!.clientWidth / W;
      let left = x(i) * scale + 12;
      if (left + tip.offsetWidth > host!.clientWidth) left = x(i) * scale - tip.offsetWidth - 12;
      tip.style.left = `${Math.max(0, left)}px`;
    };
    const hide = (): void => {
      tip.style.display = 'none';
      cross.setAttribute('visibility', 'hidden');
      dots.forEach((d) => d.setAttribute('visibility', 'hidden'));
    };
    let cur = n - 1;
    hit.addEventListener('pointermove', (e: Event) => {
      const pe = e as PointerEvent, r = svg.getBoundingClientRect(), px = (pe.clientX - r.left) * (W / r.width);
      cur = Math.max(0, Math.min(n - 1, Math.round((px - padL) / ((W - padL - padR) / Math.max(1, n - 1)))));
      show(cur);
    });
    hit.addEventListener('pointerleave', hide);
    hit.addEventListener('focus', () => show(cur));
    hit.addEventListener('blur', hide);
    hit.addEventListener('keydown', (e: Event) => {
      const key = (e as KeyboardEvent).key;
      if (key === 'ArrowLeft') cur = Math.max(0, cur - 1);
      else if (key === 'ArrowRight') cur = Math.min(n - 1, cur + 1);
      else return;
      e.preventDefault();
      show(cur);
    });
  }

  draw();
  let rt = 0;
  window.addEventListener('resize', () => { window.clearTimeout(rt); rt = window.setTimeout(draw, 150); });
  new MutationObserver(draw).observe(document.documentElement, { attributes: true, attributeFilter: ['class'] });
}
