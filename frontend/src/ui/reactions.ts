// أزرار «أعجبني» و«حفظ»: AJAX مع تحديث فوري وتراجع عند الفشل. بدون JS تعمل كنموذج POST عادي.
import { $$, on } from './dom';
import { toast } from './toast';

export function initReactions(): void {
  $$<HTMLFormElement>('form[data-reaction]').forEach((form) => on(form, 'submit', async (e: SubmitEvent) => {
    e.preventDefault();
    const btn = form.querySelector<HTMLButtonElement>('button');
    if (!btn || btn.disabled) return;
    const was = btn.getAttribute('aria-pressed') === 'true';
    const count = btn.querySelector<HTMLElement>('[data-count]');
    const label = btn.querySelector<HTMLElement>('[data-label]');
    const before = count ? Number(count.textContent) || 0 : undefined;
    const render = (active: boolean, n?: number) => {
      btn.setAttribute('aria-pressed', String(active));
      if (count && n !== undefined) count.textContent = String(n);
      if (label && btn.dataset.onText) label.textContent = active ? btn.dataset.onText : (btn.dataset.offText ?? '');
    };
    render(!was, before === undefined ? undefined : Math.max(0, before + (was ? -1 : 1)));   // تحديث تفاؤلي
    btn.disabled = true;
    try {
      const res = await fetch(form.action, {
        method: 'POST', body: new FormData(form), credentials: 'same-origin',
        headers: { 'X-Requested-With': 'XMLHttpRequest', Accept: 'application/json' },
      });
      const data = (await res.json().catch(() => ({}))) as { success?: boolean; active?: boolean; count?: number; kind?: string };
      if (!res.ok || res.redirected || data.success !== true) throw new Error(String(res.status));
      render(!!data.active, data.kind === 'like' ? data.count : undefined);
      if (data.kind === 'save') toast(data.active ? 'تم الحفظ في مكتبتك' : 'أزيل من المحفوظات', 'success');
    } catch {
      render(was, before);
      toast('تعذّر تنفيذ الطلب، تأكد من تسجيل الدخول وحاول مرة أخرى', 'error');
    } finally {
      btn.disabled = false;
    }
  }));
}
