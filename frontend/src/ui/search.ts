// البحث: حوار عام (Ctrl/Cmd+K أو «/») + اكتمال تلقائي لأي حقل [data-search-input]
// الواجهة الخلفية: GET /autocomplete_search/?term=  →  [{title, url}]  (ثابتة: لا تُغيَّر)
import { $, $$, debounce, on } from './dom';

const RECENT_KEY = 'recentSearches';   // نفس مفتاح الموقع القديم
type Hit = { title: string; url: string };

function recent(): string[] {
  try { const v = JSON.parse(localStorage.getItem(RECENT_KEY) || '[]'); return Array.isArray(v) ? v.filter((x) => typeof x === 'string').slice(0, 5) : []; } catch { return []; }
}
export function saveRecent(term: string): void {
  const t = term.trim();
  if (t.length < 2) return;
  try { localStorage.setItem(RECENT_KEY, JSON.stringify([t, ...recent().filter((x) => x !== t)].slice(0, 10))); } catch { /* */ }
}
function clearRecent(): void { try { localStorage.removeItem(RECENT_KEY); } catch { /* */ } }

function row(href: string, icon: string, text: string, sub?: string): HTMLAnchorElement {
  const a = document.createElement('a');
  a.href = href; a.setAttribute('role', 'option');
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('class', 'kz-icon'); svg.setAttribute('aria-hidden', 'true');
  const use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
  use.setAttribute('href', (document.documentElement.dataset.icons || '/static/img/icons.svg') + '#' + icon);
  svg.appendChild(use);
  const span = document.createElement('span');
  span.textContent = text;
  a.append(svg, span);
  if (sub) { const s = document.createElement('small'); s.className = 'text-muted ms-auto'; s.textContent = sub; a.appendChild(s); }
  return a;
}

export function attachAutocomplete(input: HTMLInputElement, list: HTMLElement, onNavigate?: () => void): void {
  let items: HTMLAnchorElement[] = [];
  let active = -1;
  let ctrl: AbortController | null = null;

  const setActive = (i: number) => {
    items.forEach((a, n) => a.setAttribute('aria-selected', String(n === i)));
    active = i;
    items[i]?.scrollIntoView({ block: 'nearest' });
  };

  const render = (term: string, hits: Hit[]) => {
    list.replaceChildren();
    if (!term) {
      const r = recent();
      if (r.length) {
        const head = document.createElement('div');
        head.className = 'flex items-center justify-between px-5 py-2 text-xs font-bold text-muted';
        const t = document.createElement('span'); t.textContent = 'عمليات بحث سابقة';
        const c = document.createElement('button'); c.type = 'button'; c.textContent = 'مسح'; c.className = 'hover:text-danger';
        on(c, 'click', () => { clearRecent(); render('', []); });
        head.append(t, c); list.appendChild(head);
        r.forEach((q) => list.appendChild(row('/search/?q=' + encodeURIComponent(q), 'history', q)));
      }
    } else {
      list.appendChild(row('/search/?q=' + encodeURIComponent(term), 'search', `ابحث عن «${term}»`));
      hits.forEach((h) => list.appendChild(row(h.url, 'file', h.title)));
    }
    items = $$<HTMLAnchorElement>('a', list);
    items.forEach((a) => on(a, 'click', () => { saveRecent(term); onNavigate?.(); }));
    active = -1;
    list.hidden = items.length === 0;
    input.setAttribute('aria-expanded', String(items.length > 0));
  };

  const fetchHits = debounce(async (term: string) => {
    ctrl?.abort();
    if (term.length < 2) { render(term.length ? term : '', []); return; }
    ctrl = new AbortController();
    try {
      const res = await fetch('/autocomplete_search/?term=' + encodeURIComponent(term), { signal: ctrl.signal, headers: { 'X-Requested-With': 'XMLHttpRequest' } });
      if (!res.ok) throw new Error(String(res.status));
      const data = (await res.json()) as Hit[];
      if (input.value.trim() === term) render(term, Array.isArray(data) ? data.slice(0, 6) : []);
    } catch (e) { if ((e as Error).name !== 'AbortError') render(term, []); }
  }, 220);

  input.setAttribute('role', 'combobox');
  input.setAttribute('aria-autocomplete', 'list');
  input.setAttribute('aria-expanded', 'false');
  input.setAttribute('autocomplete', 'off');
  list.setAttribute('role', 'listbox');
  on(input, 'input', () => fetchHits(input.value.trim()));
  on(input, 'focus', () => { if (!input.value.trim()) render('', []); });
  on(input, 'keydown', (e: KeyboardEvent) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); setActive(Math.min(items.length - 1, active + 1)); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setActive(Math.max(0, active - 1)); }
    else if (e.key === 'Enter' && active >= 0) { e.preventDefault(); saveRecent(input.value); items[active].click(); }
    else if (e.key === 'Escape') { list.hidden = true; }
  });
  input.form && on(input.form, 'submit', () => saveRecent(input.value));
}

export function initSearch(): void {
  const dialog = $<HTMLDialogElement>('#kz-search-dialog');
  const input = $<HTMLInputElement>('#kz-search-input');
  const list = $('#kz-search-results');
  if (dialog && input && list) {
    attachAutocomplete(input, list, () => dialog.close());
    const open = () => { if (!dialog.open) { dialog.showModal(); input.focus(); input.dispatchEvent(new Event('focus')); } };
    $$('[data-search-open]').forEach((b) => on(b, 'click', open));
    on(dialog, 'click', (e: MouseEvent) => { if (e.target === dialog) dialog.close(); });   // النقر على الخلفية
    $$('[data-search-close]').forEach((b) => on(b, 'click', () => dialog.close()));
    on(document, 'keydown', (e: KeyboardEvent) => {
      const typing = /^(INPUT|TEXTAREA|SELECT)$/.test((e.target as HTMLElement)?.tagName ?? '') || (e.target as HTMLElement)?.isContentEditable;
      if ((e.key === 'k' && (e.ctrlKey || e.metaKey)) || (e.key === '/' && !typing)) { e.preventDefault(); open(); }
    });
  }
  // حقول بحث أخرى في الصفحة (مثل هيرو الرئيسية): <input data-search-input> + <div data-search-list>
  $$<HTMLInputElement>('[data-search-input]').forEach((inp) => {
    const lst = inp.closest('[data-search-widget]')?.querySelector<HTMLElement>('[data-search-list]');
    if (lst) attachAutocomplete(inp, lst);
  });
}
