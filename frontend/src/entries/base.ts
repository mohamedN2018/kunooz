// المدخل الأساسي: يُحمَّل في كل صفحة (CSS + سلوكيات الواجهة المشتركة). كل شيء يعمل عبر data-attributes.
// الثقيل (GSAP للتفاعلات الدقيقة، three.js والمشاهد) يُحمَّل كسولاً وبعد التحميل فقط، فلا يؤخر LCP.
import '../styles/app.css';
import { ready } from '@/ui/dom';
import { initTheme } from '@/ui/theme';
import { initBackToTop, initDrawer, initHeader, initPopovers } from '@/ui/nav';
import { initSearch } from '@/ui/search';
import { initForms } from '@/ui/forms';
import { initTabs } from '@/ui/tabs';
import { initCountdowns } from '@/ui/countdown';
import { initMisc } from '@/ui/misc';
import { initMotionPrefs } from '@/motion/prefs';
import { initReveal } from '@/motion/reveal';
import { initImageFallbacks } from '@/ui/images';

ready(() => {
  document.documentElement.classList.add('kz-ready');   // يلغي failsafe إظهار المحتوى
  initTheme();
  initImageFallbacks();
  initMotionPrefs();
  initHeader();
  initDrawer();
  initPopovers();
  initBackToTop();
  initSearch();
  initForms();
  initTabs();
  initCountdowns();
  initMisc();
  initReveal();

  // GSAP: فقط إن وُجدت عناصر تحتاجه
  if (document.querySelector('[data-count-to], [data-tilt], [data-magnetic]')) {
    import('@/motion/micro').then((m) => m.initMicro()).catch(() => undefined);
  }

  // المسرح ثلاثي الأبعاد: بعد load ووقت الخمول
  const scene = document.body.dataset.scene;
  if (scene) {
    const boot = () => import('@/three/engine').then((m) => { m.watchStage(scene); return m.startStage(scene); }).catch(() => undefined);
    const later = () => {
      const w = window as unknown as { requestIdleCallback?: (cb: () => void, o?: { timeout: number }) => void };
      if (w.requestIdleCallback) w.requestIdleCallback(boot, { timeout: 2500 }); else window.setTimeout(boot, 400);
    };
    if (document.readyState === 'complete') later(); else window.addEventListener('load', later, { once: true });
  }
});
