// صفحات الحساب: مؤشر قوة كلمة المرور + قائمة المتطلبات + فحص توفر اسم المستخدم/البريد (AJAX الموجود في السيرفر)
// + معاينة صورة الملف الشخصي. كل شيء يعمل عبر data-attributes (انظر templates/components/password_strength.html).
import { $, $$, debounce, on } from '@/ui/dom';

const LABELS = ['ضعيفة جداً', 'ضعيفة', 'مقبولة', 'جيدة', 'قوية', 'ممتازة'];

function strength(pw: string): { score: number; label: string; rules: Record<string, boolean> } {
  const rules = {
    length: pw.length >= 8,
    letter: /\p{L}/u.test(pw),
    digit: /\d/.test(pw),
    mixed: /[^\p{L}\p{N}]/u.test(pw) || (/\p{Ll}/u.test(pw) && /\p{Lu}/u.test(pw)),
  };
  let s = 0;
  if (pw.length >= 8) s++;
  if (pw.length >= 12) s++;
  if (/\p{Ll}/u.test(pw) && /\p{Lu}/u.test(pw)) s++;
  if (/\d/.test(pw)) s++;
  if (/[^\p{L}\p{N}]/u.test(pw)) s++;
  return { score: s, label: LABELS[s], rules };
}

function initStrength(): void {
  $$<HTMLInputElement>('input[data-strength]').forEach((input) => {
    const scope = input.closest('form') ?? document;
    const bar = $<HTMLElement>(input.dataset.strength || '[data-strength-bar]', scope);
    const text = $<HTMLElement>('[data-strength-text]', scope);
    const rules = $$<HTMLElement>('[data-strength-rules] [data-rule]', scope);
    const update = () => {
      const { score, label, rules: met } = strength(input.value);
      const has = input.value.length > 0;
      if (bar) {
        bar.style.setProperty('--w', has ? `${Math.max(score, 1) / 5 * 100}%` : '0%');
        bar.dataset.level = has ? String(score) : '';
      }
      if (text) text.textContent = has ? label : '';
      rules.forEach((li) => {
        const ok = Boolean(met[li.dataset.rule || '']);
        li.dataset.met = has && ok ? 'true' : 'false';
        const state = $('[data-rule-state]', li);
        if (state) state.textContent = has && ok ? ' (تم)' : '';
      });
    };
    on(input, 'input', update);
    update();
  });
}

function initAvailability(): void {
  const check = (input: HTMLInputElement, url: string, param: string, taken: string) => {
    const out = $(`[data-availability-for="${input.id}"]`);
    if (!out) return;
    let seq = 0;
    const run = debounce(async () => {
      const v = input.value.trim();
      const mine = ++seq;
      if (v.length < 3 || (param === 'email' && !input.validity.valid)) { out.textContent = ''; out.className = 'kz-help block'; input.removeAttribute('aria-invalid'); return; }
      try {
        const r = await fetch(`${url}?${param}=${encodeURIComponent(v)}`, { headers: { 'X-Requested-With': 'XMLHttpRequest' } });
        const data = (await r.json()) as { exists?: boolean };
        if (mine !== seq) return;   // رد قديم وصل متأخراً
        const exists = Boolean(data.exists);
        out.textContent = exists ? taken : 'متاح';
        out.className = exists ? 'kz-error block' : 'kz-help block text-success font-semibold';
        if (exists) input.setAttribute('aria-invalid', 'true'); else input.removeAttribute('aria-invalid');
      } catch { out.textContent = ''; }
    }, 400);
    on(input, 'input', run);
  };
  $$<HTMLInputElement>('input[data-check-username]').forEach((i) => check(i, '/check-username/', 'username', 'اسم المستخدم مستخدم بالفعل'));
  $$<HTMLInputElement>('input[data-check-email]').forEach((i) => check(i, '/check-email/', 'email', 'هذا البريد مسجل بالفعل'));
}

/** <input type=file data-avatar-input data-preview="#img"> + <span data-avatar-letter> يُخفى عند ظهور الصورة */
function initAvatarPreview(): void {
  $$<HTMLInputElement>('input[type=file][data-avatar-input]').forEach((input) => {
    const img = $<HTMLImageElement>(input.dataset.preview || '');
    if (!img) return;
    on(input, 'change', () => {
      const f = input.files?.[0];
      if (!f || !f.type.startsWith('image/')) return;
      const url = URL.createObjectURL(f);
      img.src = url;
      img.hidden = false;
      img.onload = () => URL.revokeObjectURL(url);
      $$('[data-avatar-letter]').forEach((l) => { l.hidden = true; });
    });
  });
}

initStrength();
initAvailability();
initAvatarPreview();
