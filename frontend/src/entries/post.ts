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
