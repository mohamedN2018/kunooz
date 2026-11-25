// صفحات الحساب: مؤشر قوة كلمة المرور + فحص توفر اسم المستخدم/البريد (AJAX الموجود في السيرفر)
import { $, $$, debounce, on } from '@/ui/dom';

function strength(pw: string): { score: number; label: string } {
  let s = 0;
  if (pw.length >= 8) s++;
  if (pw.length >= 12) s++;
  if (/[a-z]/.test(pw) && /[A-Z]/.test(pw)) s++;
  if (/\d/.test(pw)) s++;
  if (/[^\p{L}\p{N}]/u.test(pw)) s++;
  const labels = ['ضعيفة جداً', 'ضعيفة', 'مقبولة', 'جيدة', 'قوية', 'ممتازة'];
  return { score: s, label: labels[s] };
}

function initStrength(): void {
  $$<HTMLInputElement>('input[data-strength]').forEach((input) => {
    const bar = $<HTMLElement>(input.dataset.strength || '[data-strength-bar]');
    const text = $<HTMLElement>('[data-strength-text]', input.closest('form') ?? document);
    const update = () => {
      const { score, label } = strength(input.value);
      if (bar) {
        bar.style.setProperty('--w', input.value ? `${(score / 5) * 100}%` : '0%');
        bar.dataset.level = String(score);
      }
      if (text) text.textContent = input.value ? label : '';
    };
    on(input, 'input', update); update();
  });
}

function initAvailability(): void {
  const check = (input: HTMLInputElement, url: string, param: string, taken: string) => {
    const out = $(`[data-availability-for="${input.id}"]`);
    if (!out) return;
    const run = debounce(async () => {
      const v = input.value.trim();
      if (v.length < 3) { out.textContent = ''; input.removeAttribute('aria-invalid'); return; }
      try {
        const r = await fetch(`${url}?${param}=${encodeURIComponent(v)}`, { headers: { 'X-Requested-With': 'XMLHttpRequest' } });
        const data = (await r.json()) as { exists?: boolean };
        const exists = Boolean(data.exists);
        out.textContent = exists ? taken : 'متاح';
        out.className = exists ? 'kz-error' : 'kz-help text-success';
        if (exists) input.setAttribute('aria-invalid', 'true'); else input.removeAttribute('aria-invalid');
      } catch { out.textContent = ''; }
    }, 400);
    on(input, 'input', run);
  };
  $$<HTMLInputElement>('input[data-check-username]').forEach((i) => check(i, '/check-username/', 'username', 'اسم المستخدم مستخدم بالفعل'));
  $$<HTMLInputElement>('input[data-check-email]').forEach((i) => check(i, '/check-email/', 'email', 'هذا البريد مسجل بالفعل'));
}

initStrength();
initAvailability();
