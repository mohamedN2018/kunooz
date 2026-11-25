// موبايل: قائمة اللوحة شريط أفقي قابل للتمرير؛ نُظهر الصفحة الحالية (aria-current) داخل الشريط عند التحميل.
export function initSideScroll(): void {
  const nav = document.querySelector<HTMLElement>('.kz-side nav');
  const current = nav?.querySelector<HTMLElement>('[aria-current="page"]');
  if (!nav || !current || nav.scrollWidth <= nav.clientWidth) return;
  nav.scrollLeft += current.getBoundingClientRect().left - nav.getBoundingClientRect().left - (nav.clientWidth - current.offsetWidth) / 2;
}
