// إشعارات عابرة (للأحداث التي تحدث بـ JS فقط؛ رسائل Django تُعرض من السيرفر كـ .kz-alert)
import { $ } from './dom';

export type ToastKind = 'success' | 'error' | 'info' | 'warning';

export function toast(message: string, kind: ToastKind = 'info', ms = 3500): void {
  let host = $('#kz-toasts');
  if (!host) {
    host = document.createElement('div');
    host.id = 'kz-toasts';
    host.setAttribute('aria-live', 'polite');
    host.className = 'fixed z-[300] flex flex-col gap-2 pointer-events-none';
    host.style.cssText = 'inset-block-end:1rem;inset-inline-start:1rem;max-inline-size:min(24rem,calc(100vw - 2rem))';
    document.body.appendChild(host);
  }
  const el = document.createElement('div');
  el.className = `kz-alert kz-alert-${kind === 'error' ? 'error' : kind} pointer-events-auto shadow-lg`;
  el.setAttribute('role', kind === 'error' ? 'alert' : 'status');
  el.textContent = message;
  host.appendChild(el);
  window.setTimeout(() => { el.style.transition = 'opacity .3s'; el.style.opacity = '0'; window.setTimeout(() => el.remove(), 320); }, ms);
}
