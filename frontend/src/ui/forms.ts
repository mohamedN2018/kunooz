// سلوكيات النماذج عبر data-attributes (لا JS inline في القوالب أبداً):
//   <select data-autosubmit>           يرسل النموذج عند التغيير
//   <form data-confirm="نص التأكيد">   تأكيد قبل الإرسال  (أو <button data-confirm=...>)
//   <button data-toggle-password="#id">  إظهار/إخفاء كلمة المرور
//   <input maxlength data-counter>  + <span data-counter-for="id">  عدّاد حروف
//   <form data-once>                   يعطّل زر الإرسال بعد أول إرسال (منع الضغط المزدوج)
//   <button data-copy="نص" | data-copy-from="#id">  نسخ للحافظة
//   <button data-share data-title data-url>         مشاركة أصلية إن توفرت
import { $, $$, on } from './dom';
import { toast } from './toast';

export function initForms(): void {
  $$<HTMLSelectElement>('[data-autosubmit]').forEach((el) => on(el, 'change', () => el.form?.requestSubmit()));

  // تأكيد قبل الإجراءات الخطرة (يستبدل onsubmit="return confirm()")
  on(document, 'submit', (e: SubmitEvent) => {
    const form = e.target as HTMLFormElement;
    const submitter = e.submitter as HTMLElement | null;
    const msg = submitter?.dataset.confirm || form.dataset.confirm;
    if (msg && !window.confirm(msg)) e.preventDefault();
  }, { capture: true });

  $$<HTMLButtonElement>('[data-toggle-password]').forEach((btn) => on(btn, 'click', () => {
    const input = $<HTMLInputElement>(btn.dataset.togglePassword || '');
    if (!input) return;
    const show = input.type === 'password';
    input.type = show ? 'text' : 'password';
    btn.setAttribute('aria-pressed', String(show));
    btn.setAttribute('aria-label', show ? 'إخفاء كلمة المرور' : 'إظهار كلمة المرور');
  }));

  $$<HTMLInputElement | HTMLTextAreaElement>('[data-counter]').forEach((field) => {
    const max = Number(field.getAttribute('maxlength') || 0);
    const out = $(`[data-counter-for="${field.id}"]`);
    if (!max || !out) return;
    const update = () => {
      const n = field.value.length;
      out.textContent = `${n} / ${max}`;
      out.classList.toggle('text-danger', n > max * 0.95);
    };
    on(field, 'input', update); update();
  });

  $$<HTMLFormElement>('form[data-once]').forEach((form) => on(form, 'submit', (e: SubmitEvent) => {
    const btn = form.querySelector<HTMLButtonElement>('button[type=submit]:not([data-keep])');
    if (btn) window.setTimeout(() => { if (e.defaultPrevented) return; btn.disabled = true; btn.setAttribute('aria-busy', 'true'); }, 0);
  }));

  $$<HTMLElement>('[data-copy], [data-copy-from]').forEach((btn) => on(btn, 'click', async () => {
    const text = btn.dataset.copy ?? ($<HTMLInputElement>(btn.dataset.copyFrom || '')?.value ?? location.href);
    try { await navigator.clipboard.writeText(text); toast('تم النسخ', 'success'); }
    catch { toast('تعذّر النسخ، انسخ يدوياً', 'error'); }
  }));

  $$<HTMLElement>('[data-share]').forEach((btn) => {
    if (!navigator.share) { btn.hidden = true; return; }
    on(btn, 'click', () => { navigator.share({ title: btn.dataset.title || document.title, url: btn.dataset.url || location.href }).catch(() => undefined); });
  });
}
