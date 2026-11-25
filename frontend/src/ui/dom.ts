// أدوات DOM صغيرة (بدون مكتبات)
export const $ = <T extends Element = HTMLElement>(sel: string, root: ParentNode = document): T | null => root.querySelector<T>(sel);
export const $$ = <T extends Element = HTMLElement>(sel: string, root: ParentNode = document): T[] => Array.from(root.querySelectorAll<T>(sel));

export function on(
  target: EventTarget | null | undefined, type: string, handler: (e: any) => void, opts?: AddEventListenerOptions,
): void {
  target?.addEventListener(type, handler as EventListener, opts);
}

/** ينفّذ الدالة عند جاهزية DOM */
export function ready(fn: () => void): void {
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', fn, { once: true });
  else fn();
}

export function getCookie(name: string): string {
  for (const part of document.cookie.split('; ')) {
    const i = part.indexOf('=');
    if (i > 0 && part.slice(0, i) === name) return decodeURIComponent(part.slice(i + 1));
  }
  return '';
}

export function setCookie(name: string, value: string, days = 365): void {
  const secure = location.protocol === 'https:' ? '; Secure' : '';
  document.cookie = `${name}=${encodeURIComponent(value)}; Max-Age=${days * 86400}; Path=/; SameSite=Lax${secure}`;
}

export function csrfToken(): string {
  return getCookie('csrftoken') || ($<HTMLInputElement>('input[name=csrfmiddlewaretoken]')?.value ?? '');
}

export function debounce<A extends unknown[]>(fn: (...a: A) => void, ms: number): (...a: A) => void {
  let t: number | undefined;
  return (...a: A) => { window.clearTimeout(t); t = window.setTimeout(() => fn(...a), ms); };
}

export function focusables(root: HTMLElement): HTMLElement[] {
  return $$<HTMLElement>(
    'a[href], button:not([disabled]), input:not([disabled]):not([type=hidden]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
    root,
  ).filter((el) => !el.hasAttribute('hidden') && el.offsetParent !== null);
}
