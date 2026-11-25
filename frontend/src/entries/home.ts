// الرئيسية: دخول عنوان الهيرو كلمةً كلمة (بدون تقسيم الحروف: الحروف العربية تتصل ببعضها)
import { $$ } from '@/ui/dom';
import { motionEnabled } from '@/motion/prefs';

async function heroIntro(): Promise<void> {
  const els = $$('[data-hero-split]');
  if (!els.length || !motionEnabled()) return;
  const { gsap } = await import('gsap');
  els.forEach((el) => {
    const text = el.textContent?.trim() ?? '';
    el.setAttribute('aria-label', text);
    el.textContent = '';
    text.split(/\s+/).forEach((word, i, all) => {
      const span = document.createElement('span');
      span.textContent = word + (i < all.length - 1 ? ' ' : '');
      span.setAttribute('aria-hidden', 'true');
      span.style.display = 'inline-block';
      el.appendChild(span);
    });
  });
  gsap.from('[data-hero-split] span', { yPercent: 60, opacity: 0, duration: 0.9, ease: 'power3.out', stagger: 0.09, delay: 0.1 });
  gsap.from('[data-hero-fade]', { y: 18, opacity: 0, duration: 0.8, ease: 'power3.out', stagger: 0.12, delay: 0.45 });
}

void heroIntro();
