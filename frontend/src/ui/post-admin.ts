// إدارة المنشورات (templates/staff/manage_posts.html): فلاتر تلقائية، تحديد جماعي، تغيير الحالة/الموعد AJAX
// مع واجهة متفائلة وتراجع عند الفشل. كل شيء يعمل بلا JS (نماذج عادية)، وهذا تحسين فقط.
import { $, $$, debounce, on } from './dom';
import { toast } from './toast';
import { postForm, type PostPayload } from './ajax';

function badgeFor(key: string): HTMLElement | null {
  const tpl = document.getElementById('kz-status-badges') as HTMLTemplateElement | null;
  const el = tpl?.content.querySelector<HTMLElement>(`[data-status-badge="${CSS.escape(key)}"]`);
  return el ? (el.cloneNode(true) as HTMLElement) : null;
}

function setRowStatus(row: HTMLElement, key: string): void {
  row.dataset.statusKey = key;
  const slot = $('[data-status-slot]', row);
  const badge = badgeFor(key);
  if (slot && badge) slot.replaceChildren(badge);
}

function setToggle(row: HTMLElement, published: boolean): void {
  const btn = $<HTMLButtonElement>('[data-row-toggle] button', row);
  if (!btn) return;
  btn.value = published ? 'draft' : 'published';
  btn.title = published ? 'إلغاء النشر' : 'نشر';
  const label = btn.getAttribute('aria-label') || '';
  btn.setAttribute('aria-label', label.replace(/^(إلغاء نشر|نشر)/, published ? 'إلغاء نشر' : 'نشر'));
  const use = btn.querySelector('use');
  if (use) use.setAttribute('href', (use.getAttribute('href') || '').replace(/#.*$/, published ? '#eye-off' : '#send'));
}

function applyPayload(row: HTMLElement, p: PostPayload): void {
  setRowStatus(row, p.status_key);
  const sel = $<HTMLSelectElement>('[data-quick-status] select', row);
  if (sel) { sel.value = p.status; sel.dataset.prev = p.status; }
  const t = $<HTMLTimeElement>('[data-when-display]', row);
  if (t) { t.textContent = p.publish_display || '—'; if (p.publish_date) t.dateTime = p.publish_date; }
  const input = $<HTMLInputElement>('[data-reschedule] input[name=publish_date]', row);
  if (input && p.publish_local) input.value = p.publish_local;
  setToggle(row, p.status === 'published');
}

function initFilters(root: HTMLElement): void {
  const form = $<HTMLFormElement>('[data-post-filters]', root);
  if (!form) return;
  const submit = () => form.requestSubmit();
  $$<HTMLSelectElement>('[data-filter-auto]', form).forEach((s) => on(s, 'change', () => {
    // تغيير القسم يلغي الفئة (قد لا تنتمي إليه)
    if (s.name === 'section') { const c = $<HTMLSelectElement>('select[name=category]', form); if (c) c.value = ''; }
    submit();
  }));
  const q = $<HTMLInputElement>('[data-filter-search]', form);
  if (!q) return;
  const initial = q.value.trim();
  on(q, 'input', debounce(() => {
    const v = q.value.trim();
    if (v !== initial && (v.length === 0 || v.length >= 2)) submit();
  }, 650));
  // بعد إعادة التحميل بنتيجة البحث: التركيز يعود لحقل البحث لمتابعة الكتابة
  if (q.value && new URLSearchParams(location.search).has('q')) { q.focus(); q.setSelectionRange(q.value.length, q.value.length); }
}

function initBulk(root: HTMLElement): void {
  const form = $<HTMLFormElement>('[data-bulk-form]', root);
  if (!form) return;
  const count = $('[data-bulk-count]', form);
  const btn = $<HTMLButtonElement>('[data-bulk-submit]', form);
  const boxes = () => $$<HTMLInputElement>('input[data-select-item]', root);
  const update = () => {
    const n = boxes().filter((b) => b.checked).length;
    if (count) count.textContent = String(n);
    form.classList.toggle('has-selection', n > 0);
    if (btn) btn.disabled = n === 0;
    boxes().forEach((b) => b.closest('tr')?.classList.toggle('is-selected', b.checked));
  };
  on(root, 'change', (e: Event) => {
    if ((e.target as HTMLElement).matches('[data-select-item], [data-select-all]')) window.setTimeout(update, 0);
  });
  update();

  on(form, 'submit', async (e: SubmitEvent) => {
    e.preventDefault();
    const action = (form.elements.namedItem('action') as HTMLSelectElement).value;
    const ids = boxes().filter((b) => b.checked).map((b) => b.value);
    if (!action) { toast('اختر إجراءً أولاً', 'warning'); return; }
    if (!ids.length) { toast('حدد منشوراً واحداً على الأقل', 'warning'); return; }
    if (action === 'delete' && !window.confirm(`حذف ${ids.length} منشور نهائياً؟ لا يمكن التراجع.`)) return;
    const body = new FormData(form);   // post_ids من خانات form="bulk-form" مضمّنة تلقائياً
    if (btn) { btn.disabled = true; btn.setAttribute('aria-busy', 'true'); }
    const r = await postForm<{ ids: number[]; posts: Record<string, PostPayload>; skipped: number }>(form.getAttribute('action') || '', body);
    btn?.removeAttribute('aria-busy');
    if (!r.ok) { toast(r.error, 'error'); update(); return; }
    for (const id of r.data.ids) {
      const row = $<HTMLElement>(`[data-post-row="${id}"]`, root);
      if (!row) continue;
      if (action === 'delete') { row.style.transition = 'opacity .3s'; row.style.opacity = '0'; window.setTimeout(() => row.remove(), 300); }
      else if (r.data.posts[id]) applyPayload(row, r.data.posts[id]);
    }
    boxes().forEach((b) => { b.checked = false; });
    const master = $<HTMLInputElement>('[data-select-all]', root);
    if (master) master.checked = false;
    update();
    toast(r.data.message || 'تم', r.data.skipped ? 'warning' : 'success');
  });
}

function initRowActions(root: HTMLElement): void {
  $$<HTMLFormElement>('[data-quick-status]', root).forEach((form) => {
    const sel = $<HTMLSelectElement>('select', form);
    if (!sel) return;
    sel.dataset.prev = sel.value;
    const send = async () => {
      const row = form.closest<HTMLElement>('[data-post-row]');
      if (!row) return;
      const prevValue = sel.dataset.prev || '';
      const prevKey = row.dataset.statusKey || prevValue;
      setRowStatus(row, sel.value);          // متفائل؛ رد السيرفر يصحّح (مثلاً «مجدول»)
      sel.disabled = true;
      const body = new FormData(form);
      body.set('status', sel.value);
      const r = await postForm<{ post: PostPayload }>(form.getAttribute('action') || '', body);
      sel.disabled = false;
      if (!r.ok) { sel.value = prevValue; setRowStatus(row, prevKey); toast(r.error, 'error'); return; }
      applyPayload(row, r.data.post);
      toast(r.data.message || 'تم تغيير الحالة', 'success');
    };
    on(sel, 'change', send);
    on(form, 'submit', (e: Event) => { e.preventDefault(); void send(); });
  });

  on(root, 'submit', async (e: SubmitEvent) => {
    const target = e.target as HTMLElement;
    const toggle = target.closest<HTMLFormElement>('[data-row-toggle]');
    const del = target.closest<HTMLFormElement>('[data-row-delete]');
    if ((!toggle && !del) || e.defaultPrevented) return;   // data-confirm المرفوض في forms.ts يمنع الإرسال قبلنا
    e.preventDefault();
    const form = (toggle || del)!;
    const row = form.closest<HTMLElement>('[data-post-row]');
    if (!row) return;
    if (toggle) {
      const btn = (e.submitter as HTMLButtonElement | null) ?? $<HTMLButtonElement>('button', form);
      if (!btn) return;
      const prevKey = row.dataset.statusKey || '';
      const body = new FormData(form);
      body.set('status', btn.value);
      setRowStatus(row, btn.value);
      btn.disabled = true;
      const r = await postForm<{ post: PostPayload }>(form.getAttribute('action') || '', body);
      btn.disabled = false;
      if (!r.ok) { setRowStatus(row, prevKey); toast(r.error, 'error'); return; }
      applyPayload(row, r.data.post);
      toast(r.data.message || 'تم', 'success');
    } else {
      row.style.opacity = '.4';
      const r = await postForm(form.getAttribute('action') || '', new FormData(form));
      if (!r.ok) { row.style.opacity = ''; toast(r.error, 'error'); return; }
      row.remove();
      toast(r.data.message || 'تم الحذف', 'success');
    }
  });
}

/** نماذج تغيير الموعد data-reschedule (في الجدول وفي قائمة التقويم) */
export function initRescheduleForms(root: ParentNode, onDone?: (form: HTMLFormElement, p: PostPayload) => void): void {
  $$<HTMLFormElement>('[data-reschedule]', root).forEach((form) => on(form, 'submit', async (e: SubmitEvent) => {
    e.preventDefault();
    const input = $<HTMLInputElement>('input[name=publish_date]', form);
    if (!input?.value) { input?.focus(); return; }
    const btn = $<HTMLButtonElement>('button[type=submit]', form);
    if (btn) btn.disabled = true;
    const r = await postForm<{ post: PostPayload }>(form.getAttribute('action') || '', new FormData(form));
    if (btn) btn.disabled = false;
    if (!r.ok) { toast(r.error, 'error'); input.setAttribute('aria-invalid', 'true'); input.focus(); return; }
    input.removeAttribute('aria-invalid');
    const details = form.closest('details');
    if (details) { details.removeAttribute('open'); details.querySelector<HTMLElement>('summary')?.focus(); }
    onDone?.(form, r.data.post);
    toast(r.data.message || 'تم تغيير الموعد', 'success');
  }));
}

/** Escape يغلق نافذة <details> المفتوحة ويعيد التركيز لزرها */
export function initDetailsEscape(root: HTMLElement): void {
  on(root, 'keydown', (e: KeyboardEvent) => {
    if (e.key !== 'Escape') return;
    const d = (e.target as HTMLElement).closest('details[open]');
    if (d) { d.removeAttribute('open'); d.querySelector<HTMLElement>('summary')?.focus(); }
  });
}

export function initPostAdmin(): void {
  const root = $<HTMLElement>('[data-post-admin]');
  if (!root) return;
  initFilters(root);
  initBulk(root);
  initRowActions(root);
  initRescheduleForms(root, (form, p) => {
    const row = form.closest<HTMLElement>('[data-post-row]');
    if (row) applyPayload(row, p);
  });
  initDetailsEscape(root);
}
