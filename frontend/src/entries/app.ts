// لوحات المستخدم والطاقم: تحديد الكل، إجراءات AJAX للتعليقات (موافقة/رفض)، وفلاتر الجداول
import { $$, csrfToken, on } from '@/ui/dom';
import { toast } from '@/ui/toast';
import { initSideScroll } from '@/ui/side-scroll';
import { initPostAdmin } from '@/ui/post-admin';
import { initSchedule } from '@/ui/schedule';
import '../styles/staff-admin.css';

function initSelectAll(): void {
  $$<HTMLInputElement>('[data-select-all]').forEach((master) => {
    const scope = master.closest('form, table') ?? document;
    const boxes = () => $$<HTMLInputElement>('input[type=checkbox][data-select-item]', scope as ParentNode);
    on(master, 'change', () => boxes().forEach((b) => { b.checked = master.checked; }));
    on(scope, 'change', (e: Event) => {
      if ((e.target as HTMLElement).matches('[data-select-item]')) master.checked = boxes().every((b) => b.checked);
    });
  });
}

/** <button data-ajax-post="/control/comments/approve/5/" data-remove="#comment-5"> — يرسل POST ثم يزيل الصف */
function initAjaxActions(): void {
  on(document, 'click', async (e: MouseEvent) => {
    const btn = (e.target as HTMLElement).closest<HTMLButtonElement>('[data-ajax-post]');
    if (!btn) return;
    e.preventDefault();
    const msg = btn.dataset.confirm;
    if (msg && !window.confirm(msg)) return;
    btn.disabled = true;
    try {
      const res = await fetch(btn.dataset.ajaxPost!, { method: 'POST', headers: { 'X-CSRFToken': csrfToken(), 'X-Requested-With': 'XMLHttpRequest' } });
      const data = (await res.json().catch(() => ({}))) as { success?: boolean };
      if (!res.ok || res.redirected || data.success !== true) throw new Error(String(res.status));
      const target = btn.dataset.remove ? document.querySelector<HTMLElement>(btn.dataset.remove) : null;
      if (target) { target.style.transition = 'opacity .3s'; target.style.opacity = '0'; window.setTimeout(() => target.remove(), 300); }
      toast(btn.dataset.success || 'تم', 'success');
    } catch {
      btn.disabled = false;
      toast('حدث خطأ، حاول مرة أخرى', 'error');
    }
  });
}

initSelectAll();
initAjaxActions();
initSideScroll();
initPostAdmin();
initSchedule();
