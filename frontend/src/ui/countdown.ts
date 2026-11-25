// عدّاد واحد لكل الروابط المؤجلة (المقال/الكتب/المنح) بدل 3 نسخ:
//   <div data-countdown data-seconds="30">
//     <span data-countdown-value>30</span>
//     <div data-countdown-bar></div>                       (اختياري: شريط تقدم عرضه يتناقص)
//     <button data-countdown-go data-url="https://…" disabled>الانتقال للرابط</button>
//   </div>
// الرابط لا يظهر في HTML (يُقرأ من data-url بعد انتهاء العد)، وبدون JS يوجد <noscript> بالرابط المباشر.
import { $, $$, on } from './dom';

export function initCountdowns(): void {
  $$('[data-countdown]').forEach((root) => {
    const total = Math.max(0, Number(root.dataset.seconds ?? 0));
    const valueEl = $('[data-countdown-value]', root);
    const bar = $<HTMLElement>('[data-countdown-bar]', root);
    const go = $<HTMLButtonElement | HTMLAnchorElement>('[data-countdown-go]', root);
    if (!go) return;
    let left = total;

    const finish = () => {
      go.removeAttribute('disabled');
      go.removeAttribute('aria-disabled');
      root.classList.add('is-done');
      if (valueEl) valueEl.textContent = '0';
      if (bar) bar.style.setProperty('--w', '0%');
      root.dispatchEvent(new CustomEvent('kz:countdown-done', { bubbles: true }));
    };
    on(go, 'click', (e: Event) => {
      const url = (go as HTMLElement).dataset.url;
      if (!url) return;
      e.preventDefault();
      window.open(url, '_blank', 'noopener,noreferrer');
    });

    if (total <= 0) { finish(); return; }
    go.setAttribute('disabled', ''); go.setAttribute('aria-disabled', 'true');
    if (valueEl) valueEl.textContent = String(left);
    if (bar) bar.style.setProperty('--w', '100%');
    const started = Date.now();
    const timer = window.setInterval(() => {
      // يعتمد على الساعة لا عدد النقرات: لا يتباطأ في التبويب الخلفي
      left = Math.max(0, total - Math.round((Date.now() - started) / 1000));
      if (valueEl) valueEl.textContent = String(left);
      if (bar) bar.style.setProperty('--w', `${(left / total) * 100}%`);
      if (left <= 0) { window.clearInterval(timer); finish(); }
    }, 250);
  });
}
