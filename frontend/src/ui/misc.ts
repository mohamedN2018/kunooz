// تفاصيل صغيرة: إغلاق التنبيهات، تحميل كسول للصور الجديدة، رابط تخطي المحتوى
import { $$, on } from './dom';

export function initMisc(): void {
  // زر إغلاق في أي .kz-alert: <button data-dismiss>
  $$('[data-dismiss]').forEach((b) => on(b, 'click', () => b.closest('.kz-alert')?.remove()));

  // رسائل Django تختفي تلقائياً بعد وقت (ما عدا الأخطاء)
  $$('.kz-alert[data-autohide]').forEach((a) => window.setTimeout(() => a.remove(), 7000));

  // أي رابط خارجي بدون rel → rel آمن
  $$<HTMLAnchorElement>('a[target="_blank"]:not([rel])').forEach((a) => { a.rel = 'noopener noreferrer'; });
}
