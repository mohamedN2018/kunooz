// الهيدر: حالة التمرير، القائمة الجانبية للموبايل (inert + حبس التركيز)، القوائم المنسدلة، زر الصعود
import { $, $$, focusables, on } from './dom';

export function initHeader(): void {
  const header = $('.kz-header');
  if (header) {
    const update = () => header.classList.toggle('is-scrolled', window.scrollY > 8);
    update();
    window.addEventListener('scroll', update, { passive: true });
  }
}

export function initDrawer(): void {
  const drawer = $('#kz-drawer');
  const scrim = $('#kz-scrim');
  if (!drawer || !scrim) return;
  let lastFocus: HTMLElement | null = null;

  const setOpen = (open: boolean) => {
    drawer.classList.toggle('is-open', open);
    scrim.classList.toggle('is-open', open);
    if (open) drawer.removeAttribute('inert'); else drawer.setAttribute('inert', '');
    drawer.setAttribute('aria-hidden', String(!open));
    document.documentElement.style.overflow = open ? 'hidden' : '';
    $$('[data-drawer-open]').forEach((b) => b.setAttribute('aria-expanded', String(open)));
    if (open) { lastFocus = document.activeElement as HTMLElement; (focusables(drawer)[0] ?? drawer).focus(); }
    else lastFocus?.focus();
  };

  setOpen(false);
  lastFocus = null;
  $$('[data-drawer-open]').forEach((b) => on(b, 'click', () => setOpen(true)));
  $$('[data-drawer-close]').forEach((b) => on(b, 'click', () => setOpen(false)));
  on(scrim, 'click', () => setOpen(false));
  on(document, 'keydown', (e: KeyboardEvent) => {
    if (!drawer.classList.contains('is-open')) return;
    if (e.key === 'Escape') { setOpen(false); return; }
    if (e.key === 'Tab') {   // حبس التركيز داخل القائمة
      const f = focusables(drawer);
      if (!f.length) return;
      const first = f[0], last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
  });
  window.matchMedia('(min-width: 1024px)').addEventListener('change', (m) => { if (m.matches) setOpen(false); });
  $$('a', drawer).forEach((a) => on(a, 'click', () => setOpen(false)));
}

/** قوائم منسدلة: <button data-pop-toggle="id" aria-expanded="false" aria-controls="id"> + <div id="id" class="kz-pop"> */
export function initPopovers(): void {
  const toggles = $$<HTMLButtonElement>('[data-pop-toggle]');
  if (!toggles.length) return;
  const closeAll = (except?: HTMLElement) => {
    toggles.forEach((t) => {
      const pop = document.getElementById(t.dataset.popToggle || '');
      if (pop && pop !== except) { pop.classList.remove('is-open'); t.setAttribute('aria-expanded', 'false'); }
    });
  };
  toggles.forEach((t) => {
    const pop = document.getElementById(t.dataset.popToggle || '');
    if (!pop) return;
    pop.setAttribute('inert', '');
    on(t, 'click', (e: Event) => {
      e.stopPropagation();
      const open = !pop.classList.contains('is-open');
      closeAll(pop);
      pop.classList.toggle('is-open', open);
      if (open) pop.removeAttribute('inert'); else pop.setAttribute('inert', '');
      t.setAttribute('aria-expanded', String(open));
      if (open) focusables(pop)[0]?.focus();
    });
    on(pop, 'keydown', (e: KeyboardEvent) => {
      if (e.key === 'Escape') { pop.classList.remove('is-open'); pop.setAttribute('inert', ''); t.setAttribute('aria-expanded', 'false'); t.focus(); }
    });
  });
  on(document, 'click', (e: Event) => {
    const target = e.target as Node;
    toggles.forEach((t) => {
      const pop = document.getElementById(t.dataset.popToggle || '');
      if (pop && pop.classList.contains('is-open') && !pop.contains(target) && !t.contains(target)) {
        pop.classList.remove('is-open'); pop.setAttribute('inert', ''); t.setAttribute('aria-expanded', 'false');
      }
    });
  });
}

export function initBackToTop(): void {
  const btn = $<HTMLButtonElement>('[data-back-to-top]');
  if (!btn) return;
  const update = () => { btn.hidden = window.scrollY < 600; };
  update();
  window.addEventListener('scroll', update, { passive: true });
  on(btn, 'click', () => window.scrollTo({ top: 0, behavior: 'smooth' }));
}
