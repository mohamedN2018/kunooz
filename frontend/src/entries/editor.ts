// محرر المنشورات: معاينة الصور، معاينة SEO، وإبقاء ثيم Jodit متزامناً مع ثيم الموقع.
// Jodit نفسه يُحمَّل من static/vendor/jodit عبر {{ form.media }} ويُهيَّأ في static/js/post-editor.js (عقد ثابت: textarea[data-rich-editor]).
import { $, $$, on } from '@/ui/dom';

function initImagePreview(): void {
  $$<HTMLInputElement>('input[type=file][data-preview]').forEach((input) => {
    const img = $<HTMLImageElement>(input.dataset.preview || '');
    if (!img) return;
    on(input, 'change', () => {
      const f = input.files?.[0];
      if (!f || !f.type.startsWith('image/')) return;
      const url = URL.createObjectURL(f);
      img.src = url; img.hidden = false;
      img.onload = () => URL.revokeObjectURL(url);
    });
  });
}

function initSeoPreview(): void {
  const title = $<HTMLInputElement>('#id_seo_title') ?? $<HTMLInputElement>('#id_title');
  const desc = $<HTMLTextAreaElement>('#id_seo_description') ?? $<HTMLTextAreaElement>('#id_excerpt');
  const pt = $('[data-seo-preview-title]'), pd = $('[data-seo-preview-desc]');
  if (!title || !pt) return;
  const upd = () => {
    pt.textContent = title.value || $<HTMLInputElement>('#id_title')?.value || '';
    if (pd && desc) pd.textContent = desc.value;
  };
  on(title, 'input', upd); if (desc) on(desc, 'input', upd); upd();
}

function syncJoditTheme(): void {
  // Jodit يحدّد الثيم عند التهيئة فقط؛ نُبدّل الصنف على الحاويات عند تغيير ثيم الموقع
  const apply = () => {
    const dark = document.documentElement.classList.contains('dark');
    $$('.jodit-container').forEach((c) => c.classList.toggle('jodit_theme_dark', dark));
  };
  window.addEventListener('kz:theme', apply);
  window.setTimeout(apply, 800);
}

initImagePreview();
initSeoPreview();
syncJoditTheme();
