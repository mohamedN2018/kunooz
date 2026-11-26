// تبويبات ARIA:
//   <div class="kz-tabs" data-tabs data-tabs-param="tab">
//     <div role="tablist"><button role="tab" id="t-info" aria-controls="p-info">…</button></div>
//     <div role="tabpanel" id="p-info" aria-labelledby="t-info">…</div>
// بدون JS: كل اللوحات ظاهرة (تُخفى بـ hidden فقط عبر JS). يدعم الأسهم + ?tab=id + #id
import { $$, on } from './dom';

export function initTabs(): void {
  $$('[data-tabs]').forEach((root) => {
    const tabs = $$<HTMLButtonElement>('[role="tab"]', root);
    const panels = tabs.map((t) => document.getElementById(t.getAttribute('aria-controls') || ''));
    if (!tabs.length) return;
    const param = root.dataset.tabsParam || 'tab';

    const select = (i: number, focus = false) => {
      tabs.forEach((t, n) => {
        const on_ = n === i;
        t.setAttribute('aria-selected', String(on_));
        t.tabIndex = on_ ? 0 : -1;
        panels[n]?.toggleAttribute('hidden', !on_);
      });
      if (focus) tabs[i].focus();
    };

    const qs = new URLSearchParams(location.search);
    const fromUrl = qs.get(param) || (qs.has('page') ? root.dataset.tabsPage || '' : '') || location.hash.slice(1);
    const initial = Math.max(0, tabs.findIndex((t) => t.id === fromUrl || t.getAttribute('aria-controls') === fromUrl || t.dataset.tab === fromUrl));
    select(initial);

    tabs.forEach((t, i) => {
      on(t, 'click', () => {
        select(i);
        const url = new URL(location.href);
        url.searchParams.set(param, t.dataset.tab || t.id);
        history.replaceState(null, '', url);
      });
      on(t, 'keydown', (e: KeyboardEvent) => {
        const rtl = getComputedStyle(root).direction === 'rtl';
        let j = i;
        if (e.key === 'ArrowRight') j = rtl ? i - 1 : i + 1;
        else if (e.key === 'ArrowLeft') j = rtl ? i + 1 : i - 1;
        else if (e.key === 'Home') j = 0;
        else if (e.key === 'End') j = tabs.length - 1;
        else return;
        e.preventDefault();
        select((j + tabs.length) % tabs.length, true);
      });
    });
  });
}
