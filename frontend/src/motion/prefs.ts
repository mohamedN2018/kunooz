// تفضيلات الحركة: يحترم prefers-reduced-motion + زر «إيقاف الحركة» (WCAG 2.2.2) ويحفظ الاختيار
import { $$, on } from '@/ui/dom';

const KEY = 'kz-motion';
const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
const listeners = new Set<(enabled: boolean) => void>();

function stored(): 'on' | 'off' | null {
  try { const v = localStorage.getItem(KEY); return v === 'on' || v === 'off' ? v : null; } catch { return null; }
}

export function motionEnabled(): boolean {
  const s = stored();
  if (s) return s === 'on';
  return !mq.matches;
}

function apply(): void {
  const enabled = motionEnabled();
  document.documentElement.classList.toggle('no-motion', !enabled);
  $$<HTMLButtonElement>('[data-motion-toggle]').forEach((b) => {
    b.setAttribute('aria-pressed', String(!enabled));
    b.title = enabled ? 'إيقاف الحركة' : 'تشغيل الحركة';
    b.setAttribute('aria-label', b.title);
  });
  listeners.forEach((cb) => cb(enabled));
}

export function onMotionChange(cb: (enabled: boolean) => void): () => void {
  listeners.add(cb);
  return () => { listeners.delete(cb); };
}

export function initMotionPrefs(): void {
  apply();
  mq.addEventListener('change', apply);
  $$('[data-motion-toggle]').forEach((b) => on(b, 'click', () => {
    try { localStorage.setItem(KEY, motionEnabled() ? 'off' : 'on'); } catch { /* التخزين محجوب */ }
    apply();
  }));
}
