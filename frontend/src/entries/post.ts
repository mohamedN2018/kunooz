import { initReactions } from '@/ui/reactions';
// صفحة المقال: جدول محتويات من h2/h3 + شريط تقدم القراءة + تمييز العنوان الحالي
import { $, $$ } from '@/ui/dom';

function slug(text: string, i: number): string {
  const s = text.trim().replace(/\s+/g, '-').replace(/[^\p{L}\p{N}-]+/gu, '').slice(0, 60);
  return s ? `${s}-${i}` : `sec-${i}`;
}

function initToc(): void {
  const list = $('[data-toc-list]');
  const box = $('[data-toc]');
  const heads = $$<HTMLHeadingElement>('.kz-prose h2, .kz-prose h3');
  if (!list || !box || heads.length < 3) return;       // لا يستحق جدولاً
  const links = new Map<Element, HTMLAnchorElement>();
  heads.forEach((h, i) => {
    if (!h.id) h.id = slug(h.textContent ?? '', i);
    const li = document.createElement('li');
    if (h.tagName === 'H3') li.className = 'ps-4';
    const a = document.createElement('a');
    a.href = '#' + h.id;
    a.textContent = h.textContent;
    a.className = 'block py-1 text-muted hover:text-brand aria-[current=true]:text-brand aria-[current=true]:font-bold';
    li.appendChild(a);
    list.appendChild(li);
    links.set(h, a);
  });
  box.hidden = false;
  const io = new IntersectionObserver((entries) => {
    for (const e of entries) {
      if (e.isIntersecting) {
        links.forEach((a) => a.removeAttribute('aria-current'));
        links.get(e.target)?.setAttribute('aria-current', 'true');
      }
    }
  }, { rootMargin: '-15% 0px -70% 0px' });
  heads.forEach((h) => io.observe(h));
}

function initProgress(): void {
  const bar = $<HTMLElement>('[data-read-progress]');
  const article = $('[data-article]');
  if (!bar || !article) return;
  const update = () => {
    const r = article.getBoundingClientRect();
    const total = r.height - window.innerHeight * 0.6;
    const p = total > 0 ? Math.min(1, Math.max(0, -r.top / total)) : 1;
    bar.style.setProperty('--w', `${(p * 100).toFixed(1)}%`);
  };
  update();
  window.addEventListener('scroll', update, { passive: true });
  window.addEventListener('resize', update);
}

initToc();
initProgress();

// حجم خط القراءة: 5 درجات، يُحفظ في localStorage ويُطبَّق قبل الرسم من نفس المفتاح
const STEPS = [0.88, 0.94, 1, 1.12, 1.26];
function initFontSize(): void {
  const tools = $<HTMLElement>('[data-reader-tools]');
  if (!tools) return;
  let i = 2;
  try { const v = parseInt(localStorage.getItem('kz-font') ?? '', 10); if (v >= 0 && v < STEPS.length) i = v; } catch { /* خاصية التخزين غير متاحة */ }
  const apply = () => {
    document.documentElement.style.setProperty('--kz-prose-scale', String(STEPS[i]));
    try { localStorage.setItem('kz-font', String(i)); } catch { /* تجاهل */ }
    $$<HTMLButtonElement>('[data-font-step]', tools).forEach((b) => {
      const d = Number(b.dataset.fontStep);
      b.disabled = (d < 0 && i === 0) || (d > 0 && i === STEPS.length - 1);
    });
  };
  tools.hidden = false;
  tools.addEventListener('click', (e) => {
    const b = (e.target as HTMLElement).closest<HTMLButtonElement>('[data-font-step]');
    if (!b) return;
    const d = Number(b.dataset.fontStep);
    i = d === 0 ? 2 : Math.min(STEPS.length - 1, Math.max(0, i + d));
    apply();
  });
  apply();
}
initFontSize();

initReactions();
