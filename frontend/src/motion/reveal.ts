// كشف تدريجي عند الظهور: IntersectionObserver + CSS (المحتوى ظاهر بدون JS: الإخفاء تحت html.js فقط)
import { $$ } from '@/ui/dom';

export function initReveal(): void {
  const items = $$('[data-reveal]');
  if (!items.length) return;

  // تتابع تلقائي لأبناء الحاوية [data-reveal-group]
  $$('[data-reveal-group]').forEach((g) => {
    Array.from(g.children).forEach((c, i) => { (c as HTMLElement).style.setProperty('--i', String(Math.min(i, 8))); });
  });

  if (!('IntersectionObserver' in window)) { items.forEach((el) => el.classList.add('is-in')); return; }
  const io = new IntersectionObserver((entries) => {
    for (const e of entries) {
      if (e.isIntersecting) { (e.target as HTMLElement).classList.add('is-in'); io.unobserve(e.target); }
    }
  }, { rootMargin: '0px 0px -8% 0px', threshold: 0.08 });
  items.forEach((el) => io.observe(el));
}
