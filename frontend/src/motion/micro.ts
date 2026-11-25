// تفاعلات دقيقة بـ GSAP (تُحمَّل كسولاً فقط إذا وُجدت عناصرها): عدّادات، tilt للكروت، أزرار مغناطيسية
import { $$ } from '@/ui/dom';
import { motionEnabled } from './prefs';

export async function initMicro(): Promise<void> {
  const counters = $$('[data-count-to]');
  const tilts = $$('[data-tilt]');
  const magnets = $$('[data-magnetic]');
  if (!counters.length && !tilts.length && !magnets.length) return;

  const { gsap } = await import('gsap');
  const fine = window.matchMedia('(pointer: fine)').matches;

  // عدّادات: تعدّ من 0 عند الظهور (الرقم النهائي موجود في HTML أصلاً)
  if (counters.length) {
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) {
        if (!e.isIntersecting) continue;
        io.unobserve(e.target);
        const el = e.target as HTMLElement;
        const to = Number(el.dataset.countTo ?? el.textContent ?? 0);
        if (!Number.isFinite(to) || !motionEnabled()) continue;
        const obj = { v: 0 };
        gsap.to(obj, {
          v: to, duration: 1.4, ease: 'power3.out',
          onUpdate: () => { el.textContent = Math.round(obj.v).toLocaleString('en-US'); },
          onComplete: () => { el.textContent = to.toLocaleString('en-US'); },
        });
      }
    }, { threshold: 0.4 });
    counters.forEach((c) => io.observe(c));
  }

  if (!fine) return;

  // tilt ثلاثي الأبعاد خفيف للكروت
  tilts.forEach((el) => {
    const max = Number(el.dataset.tilt || 6);
    const xTo = gsap.quickTo(el, 'rotationY', { duration: 0.5, ease: 'power3.out' });
    const yTo = gsap.quickTo(el, 'rotationX', { duration: 0.5, ease: 'power3.out' });
    gsap.set(el, { transformPerspective: 900, transformStyle: 'preserve-3d' });
    el.addEventListener('pointermove', (e) => {
      if (!motionEnabled()) return;
      const r = el.getBoundingClientRect();
      const px = (e.clientX - r.left) / r.width - 0.5;
      const py = (e.clientY - r.top) / r.height - 0.5;
      xTo(px * max); yTo(-py * max);
    });
    el.addEventListener('pointerleave', () => { xTo(0); yTo(0); });
  });

  // أزرار مغناطيسية
  magnets.forEach((el) => {
    const x = gsap.quickTo(el, 'x', { duration: 0.4, ease: 'power3.out' });
    const y = gsap.quickTo(el, 'y', { duration: 0.4, ease: 'power3.out' });
    el.addEventListener('pointermove', (e) => {
      if (!motionEnabled()) return;
      const r = el.getBoundingClientRect();
      x((e.clientX - (r.left + r.width / 2)) * 0.25);
      y((e.clientY - (r.top + r.height / 2)) * 0.25);
    });
    el.addEventListener('pointerleave', () => { x(0); y(0); });
  });
}
