// صورة لم تُحمَّل (ملف مفقود/صيغة لا يدعمها المتصفح): بدل أيقونة الصورة المكسورة
// نجرّب data-fallback إن وُجد، وإلا نخفيها ويظهر خلف الإطار (لون/أيقونة القسم) عبر .is-broken
export function initImageFallbacks(): void {
  const handle = (img: HTMLImageElement) => {
    const fb = img.dataset.fallback;
    if (fb && img.getAttribute('src') !== fb) { img.src = fb; return; }
    img.classList.add('is-broken');
    img.closest('.kz-post-card__media, figure')?.classList.add('has-broken-img');
  };
  document.addEventListener('error', (e) => {
    const t = e.target;
    if (t instanceof HTMLImageElement) handle(t);
  }, true);
  // صور فشلت قبل تشغيل السكربت
  document.querySelectorAll<HTMLImageElement>('img').forEach((img) => {
    if (img.complete && img.naturalWidth === 0 && img.getAttribute('src')) handle(img);
  });
}
