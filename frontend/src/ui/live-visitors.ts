// تحديث جدول «المتصلون الآن» كل 15 ثانية من analytics_live_json. textContent فقط (لا innerHTML).
// الترميز: <section data-live-url="/analytics/live.json"> + #onlineRows #onlineCount #kpiOnline #liveUpdated
interface LiveRow { who: string; is_user: boolean; country: string; device: string; browser: string; exit: string; pages: number | string; duration: string; source: string }
interface LivePayload { online: LiveRow[]; online_count: number; updated: string }

const EVERY_MS = 15000;

export function initLiveVisitors(): void {
  const root = document.querySelector<HTMLElement>('[data-live-url]');
  const rows = document.getElementById('onlineRows');
  if (!root || !rows) return;
  const url = root.dataset.liveUrl!;
  const labels = Array.from(rows.closest('table')?.querySelectorAll('thead th') ?? []).map((th) => th.textContent?.trim() ?? '');
  const setText = (id: string, v: string | number): void => { const el = document.getElementById(id); if (el) el.textContent = String(v); };

  const cell = (tr: HTMLTableRowElement, text: string | number, i: number, cls = ''): HTMLTableCellElement => {
    const td = document.createElement('td');
    if (cls) td.className = cls;
    td.dataset.label = labels[i] ?? '';
    if (cls.includes('kz-cell-wrap')) {   // مسارات URL: اتجاه تلقائي داخل span (لا على td حتى لا ينقلب تخطيط البطاقة على الموبايل)
      const span = document.createElement('span');
      span.dir = 'auto';
      span.textContent = String(text);
      td.appendChild(span);
    } else td.textContent = String(text);
    tr.appendChild(td);
    return td;
  };

  const render = (d: LivePayload): void => {
    setText('onlineCount', d.online_count);
    setText('kpiOnline', d.online_count);
    setText('liveUpdated', d.updated);
    rows.textContent = '';
    if (!d.online.length) {
      const tr = document.createElement('tr');
      const td = document.createElement('td');
      td.colSpan = labels.length || 7;
      td.textContent = 'لا يوجد زوار متصلون الآن';
      tr.appendChild(td);
      rows.appendChild(tr);
      return;
    }
    d.online.forEach((v) => {
      const tr = document.createElement('tr');
      const who = cell(tr, '', 0);
      const pill = document.createElement('span');
      pill.className = 'kz-pill' + (v.is_user ? ' is-user' : '');
      pill.textContent = v.who;
      who.appendChild(pill);
      cell(tr, v.country, 1);
      cell(tr, `${v.device} · ${v.browser}`, 2);
      cell(tr, v.exit, 3, 'kz-cell-wrap');
      cell(tr, v.pages, 4, 'kz-num');
      cell(tr, v.duration, 5, 'kz-num');
      cell(tr, v.source, 6);
      rows.appendChild(tr);
    });
  };

  const refresh = async (): Promise<void> => {
    if (document.hidden) return;
    try {
      const res = await fetch(url, { headers: { 'X-Requested-With': 'XMLHttpRequest' }, credentials: 'same-origin' });
      if (res.ok) render((await res.json()) as LivePayload);
    } catch { /* الشبكة متقطعة: نُبقي آخر جدول معروض */ }
  };
  window.setInterval(() => { void refresh(); }, EVERY_MS);
}
