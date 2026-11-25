// الثيم: يُطبَّق مبكراً بسكربت صغير في <head> (يمنع الوميض)؛ هنا فقط زر التبديل والمزامنة
import { $$, on, setCookie } from './dom';

export type Theme = 'dark' | 'light';

export function currentTheme(): Theme {
  return document.documentElement.classList.contains('dark') ? 'dark' : 'light';
}

export function applyTheme(theme: Theme, persist = true): void {
  const root = document.documentElement;
  root.classList.toggle('dark', theme === 'dark');
  root.style.colorScheme = theme;
  if (persist) {
    try { localStorage.setItem('theme', theme); } catch { /* التخزين محجوب */ }
    setCookie('theme', theme);   // يقرأه السيرفر لتفادي وميض الثيم
  }
  $$<HTMLButtonElement>('[data-theme-toggle]').forEach((b) => {
    b.setAttribute('aria-pressed', String(theme === 'dark'));
    const label = theme === 'dark' ? 'التبديل إلى الوضع الفاتح' : 'التبديل إلى الوضع الداكن';
    b.title = label;
    b.setAttribute('aria-label', label);
  });
  window.dispatchEvent(new CustomEvent('kz:theme', { detail: theme }));
}

export function initTheme(): void {
  applyTheme(currentTheme(), false);
  $$('[data-theme-toggle]').forEach((b) => on(b, 'click', () => applyTheme(currentTheme() === 'dark' ? 'light' : 'dark')));
  // متابعة تغيير تفضيل النظام فقط إن لم يختر المستخدم يدوياً
  window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', (e) => {
    let saved: string | null = null;
    try { saved = localStorage.getItem('theme'); } catch { /* */ }
    if (!saved) applyTheme(e.matches ? 'dark' : 'light', false);
  });
}
