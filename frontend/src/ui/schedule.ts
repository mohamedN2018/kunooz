// تقويم الجدولة (templates/staff/schedule.html):
//  - سحب وإفلات (HTML5) لمنشور مجدول إلى يوم آخر: يُرسل date=YYYY-MM-DD والسيرفر يُبقي وقت اليوم.
//  - بديل لوحة المفاتيح/اللمس: زر «نقل» يفتح <dialog> بحقل datetime-local.
//  - متفائل: البطاقة تنتقل فوراً وتعود لمكانها إن رفض السيرفر (موعد ماضٍ/صلاحية/جلسة منتهية).
import { $, $$, on } from './dom';
import { toast } from './toast';
import { postForm, type PostPayload } from './ajax';
import { initDetailsEscape, initRescheduleForms } from './post-admin';

function timeOf(when: string): string { return when.slice(11, 16); }

function syncEvent(root: HTMLElement, ev: HTMLElement, p: PostPayload): void {
  ev.dataset.when = p.publish_local;
  const t = $('[data-ev-time]', ev);
  if (t) t.textContent = timeOf(p.publish_local);
  const target = $<HTMLElement>(`[data-day="${p.publish_local.slice(0, 10)}"] [data-day-list]`, root);
  if (target && ev.parentElement !== target) target.prepend(ev);
  else if (!target) ev.remove();   // نُقل خارج الشهر المعروض
  const agenda = $<HTMLElement>(`[data-agenda-event="${p.id}"]`, root);
  const aw = agenda ? $('[data-agenda-when]', agenda) : null;
  if (aw) aw.textContent = p.publish_display;
}

async function moveTo(root: HTMLElement, ev: HTMLElement, body: FormData): Promise<boolean> {
  const url = ev.dataset.url;
  if (!url) return false;
  const origin = ev.parentElement;
  const next = ev.nextElementSibling;
  ev.setAttribute('aria-busy', 'true');
  const r = await postForm<{ post: PostPayload }>(url, body);
  ev.removeAttribute('aria-busy');
  if (!r.ok) {
    if (origin) origin.insertBefore(ev, next);   // تراجع
    toast(r.error, 'error');
    return false;
  }
  syncEvent(root, ev, r.data.post);
  toast(r.data.message || 'تم تغيير الموعد', 'success');
  return true;
}

function csrfForm(root: HTMLElement): FormData {
  const fd = new FormData();
  const token = $<HTMLInputElement>('input[name=csrfmiddlewaretoken]', root)?.value;
  if (token) fd.set('csrfmiddlewaretoken', token);
  return fd;
}

function initDrag(root: HTMLElement): void {
  let dragged: HTMLElement | null = null;
  on(root, 'dragstart', (e: DragEvent) => {
    const ev = (e.target as HTMLElement).closest<HTMLElement>('[data-event]');
    if (!ev || !e.dataTransfer) return;
    dragged = ev;
    e.dataTransfer.effectAllowed = 'move';
    e.dataTransfer.setData('text/plain', ev.dataset.event || '');
    ev.classList.add('is-dragging');
    root.classList.add('is-dragging');
  });
  on(root, 'dragend', () => {
    dragged?.classList.remove('is-dragging');
    root.classList.remove('is-dragging');
    $$('.is-drop', root).forEach((c) => c.classList.remove('is-drop'));
    dragged = null;
  });
  on(root, 'dragover', (e: DragEvent) => {
    const cell = (e.target as HTMLElement).closest<HTMLElement>('[data-day]');
    if (!cell || !dragged || cell.classList.contains('is-past')) return;
    e.preventDefault();
    if (e.dataTransfer) e.dataTransfer.dropEffect = 'move';
    if (!cell.classList.contains('is-drop')) { $$('.is-drop', root).forEach((c) => c.classList.remove('is-drop')); cell.classList.add('is-drop'); }
  });
  on(root, 'dragleave', (e: DragEvent) => {
    const cell = (e.target as HTMLElement).closest<HTMLElement>('[data-day]');
    if (cell && !cell.contains(e.relatedTarget as Node | null)) cell.classList.remove('is-drop');
  });
  on(root, 'drop', async (e: DragEvent) => {
    const cell = (e.target as HTMLElement).closest<HTMLElement>('[data-day]');
    const ev = dragged;
    if (!cell || !ev) return;
    e.preventDefault();
    cell.classList.remove('is-drop');
    const day = cell.dataset.day || '';
    if (day === (ev.dataset.when || '').slice(0, 10)) return;
    const list = $('[data-day-list]', cell);
    const origin = ev.parentElement;
    const next = ev.nextElementSibling;
    list?.prepend(ev);   // متفائل
    const body = csrfForm(root);
    body.set('date', day);
    const ok = await moveTo(root, ev, body);
    if (!ok && origin && ev.parentElement !== origin) origin.insertBefore(ev, next);
    if (ok) ev.querySelector<HTMLElement>('[data-move]')?.focus({ preventScroll: true });
  });
}

function initDialog(root: HTMLElement): void {
  const dialog = $<HTMLDialogElement>('#kz-move-dialog', root);
  const form = dialog ? $<HTMLFormElement>('[data-move-form]', dialog) : null;
  if (!dialog || !form || typeof dialog.showModal !== 'function') return;
  const input = $<HTMLInputElement>('input[name=publish_date]', form);
  const name = $('[data-move-name]', form);
  let current: HTMLElement | null = null;
  let opener: HTMLElement | null = null;

  on(root, 'click', (e: MouseEvent) => {
    const btn = (e.target as HTMLElement).closest<HTMLElement>('[data-move]');
    if (!btn) return;
    current = btn.closest<HTMLElement>('[data-event]');
    if (!current) return;
    opener = btn;
    if (name) name.textContent = current.dataset.title || '';
    if (input) { input.value = current.dataset.when || ''; input.min = root.dataset.now || ''; input.removeAttribute('aria-invalid'); }
    dialog.showModal();
    input?.focus();
  });
  on($('[data-move-cancel]', form), 'click', () => dialog.close());
  on(dialog, 'close', () => { opener?.focus(); current = null; });
  on(dialog, 'click', (e: MouseEvent) => { if (e.target === dialog) dialog.close(); });   // نقر الخلفية
  on(form, 'submit', async (e: SubmitEvent) => {
    e.preventDefault();
    if (!current || !input?.value) return;
    const ev = current;
    const ok = await moveTo(root, ev, new FormData(form));
    if (ok) dialog.close();
    else { input.setAttribute('aria-invalid', 'true'); input.focus(); }
  });
}

export function initSchedule(): void {
  const root = $<HTMLElement>('[data-schedule]');
  if (!root) return;
  initDrag(root);
  initDialog(root);
  initDetailsEscape(root);
  initRescheduleForms(root, (_form, p) => {
    const ev = $<HTMLElement>(`[data-event="${p.id}"]`, root);
    if (ev) syncEvent(root, ev, p);
    else {
      const agenda = $<HTMLElement>(`[data-agenda-event="${p.id}"]`, root);
      const aw = agenda ? $('[data-agenda-when]', agenda) : null;
      if (aw) aw.textContent = p.publish_display;
    }
  });
  const month = $<HTMLInputElement>('input[type=month][data-filter-auto]', root);
  on(month, 'change', () => { if (month?.value) month.form?.requestSubmit(); });
}
