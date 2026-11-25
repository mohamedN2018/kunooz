// صفحات الأقسام (كورسات/مقالات/منح/كتب): تبديل عرض شبكة/قائمة + إعادة ترتيب الكروت بأنيميشن عند الفلترة
import { $, $$, on } from '@/ui/dom';

const VIEW_KEY = 'kz-view';

function initViewToggle(): void {
  const grid = $('[data-view-target]');
  const buttons = $$<HTMLButtonElement>('[data-view]');
  if (!grid || !buttons.length) return;
  const apply = (v: string) => {
    grid.dataset.viewMode = v;
    buttons.forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.view === v)));
  };
  let saved = 'grid';
  try { saved = localStorage.getItem(VIEW_KEY) || 'grid'; } catch { /* */ }
  apply(saved);
  buttons.forEach((b) => on(b, 'click', () => {
    const v = b.dataset.view || 'grid';
    apply(v);
    try { localStorage.setItem(VIEW_KEY, v); } catch { /* */ }
  }));
}

initViewToggle();
