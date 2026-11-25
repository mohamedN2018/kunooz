// محرر المنشورات: معاينة الصور، عدّادات الحروف، معاينة SEO، فتح التبويب الذي فيه الحقل غير الصالح، والتحقق من المحتوى.
// Jodit نفسه يُحمَّل من static/vendor/jodit عبر {{ form.media }} ويُهيَّأ في static/js/post-editor.js (عقد ثابت: textarea[data-rich-editor]).
import { $, $$, on } from '@/ui/dom';
import { toast } from '@/ui/toast';

type JoditLike = { value: string; focus?: () => void; o: Record<string, unknown>; container?: HTMLElement };
type RichTextarea = HTMLTextAreaElement & { joditEditor?: JoditLike };

function initImagePreview(): void {
  $$<HTMLInputElement>('input[type=file][data-preview]').forEach((input) => {
    const img = $<HTMLImageElement>(input.dataset.preview || '');
    if (!img) return;
    on(input, 'change', () => {
      const f = input.files?.[0];
      if (!f || !f.type.startsWith('image/')) return;
      const url = URL.createObjectURL(f);
      img.src = url;
      img.hidden = false;
      img.onload = () => URL.revokeObjectURL(url);
    });
  });
}

/** عدّاد حروف لأي حقل له <span data-counter-for="id_field"> (maxlength من النموذج) — لا يحتاج data-counter على الحقل. */
function initCounters(): void {
  $$<HTMLElement>('[data-counter-for]').forEach((out) => {
    const field = $<HTMLInputElement | HTMLTextAreaElement>(`#${out.dataset.counterFor}`);
    if (!field || field.hasAttribute('data-counter')) return;   // forms.ts يتولاها
    const max = Number(field.getAttribute('maxlength') || 0);
    const update = () => {
      const n = field.value.length;
      out.textContent = max ? `${n} / ${max}` : String(n);
      out.classList.toggle('text-danger', Boolean(max) && n > max * 0.95);
    };
    on(field, 'input', update);
    update();
  });
}

function initSeoPreview(): void {
  const pt = $('[data-seo-preview-title]');
  const pd = $('[data-seo-preview-desc]');
  if (!pt) return;
  const seoTitle = $<HTMLInputElement>('#id_seo_title');
  const title = $<HTMLInputElement>('#id_title');
  const seoDesc = $<HTMLTextAreaElement>('#id_seo_description');
  const excerpt = $<HTMLTextAreaElement>('#id_excerpt');
  const upd = () => {
    pt.textContent = (seoTitle?.value || title?.value || '').trim() || 'عنوان المنشور';
    if (pd) pd.textContent = (seoDesc?.value || excerpt?.value || '').trim() || 'سيظهر هنا وصف المنشور في نتائج البحث.';
  };
  [seoTitle, title, seoDesc, excerpt].forEach((f) => on(f, 'input', upd));
  upd();
}

function selectTabFor(el: Element): void {
  const panel = el.closest('[role="tabpanel"]');
  if (!panel) return;
  const tab = document.querySelector<HTMLElement>(`[role="tab"][aria-controls="${panel.id}"]`);
  if (tab && tab.getAttribute('aria-selected') !== 'true') tab.click();
}

function initForm(): void {
  const form = $<HTMLFormElement>('#postForm');
  if (!form) return;

  // Jodit يُخفي الـ textarea الأصلي؛ وجود required عليها يمنع الإرسال بصمت — نتحقق من المحتوى يدوياً عند الإرسال
  const rich = $<RichTextarea>('textarea[data-rich-editor]', form);
  if (rich) rich.removeAttribute('required');

  // حقل غير صالح داخل تبويب مخفي: افتح التبويب قبل أن يحاول المتصفح التركيز عليه
  form.addEventListener('invalid', (e) => selectTabFor(e.target as Element), true);

  on(form, 'submit', (e: SubmitEvent) => {
    if (!rich) return;
    const html = rich.joditEditor ? rich.joditEditor.value : rich.value;
    const text = html.replace(/<(?!img|iframe|video)[^>]*>|&nbsp;/gi, '').trim();
    if (!text) {
      e.preventDefault();
      selectTabFor(rich);
      toast('المحتوى مطلوب: اكتب نص المنشور أولاً.', 'error');
      window.setTimeout(() => (rich.joditEditor ? rich.joditEditor.focus?.() : rich.focus()), 60);
    }
  }, { capture: false });

  // روابط ملخص الأخطاء تفتح التبويب المناسب وتركّز الحقل
  $$<HTMLAnchorElement>('a[data-focus-field]').forEach((a) => on(a, 'click', (e: Event) => {
    const field = $<HTMLElement>(`#${a.dataset.focusField}`);
    if (!field) return;
    e.preventDefault();
    selectTabFor(field);
    const rt = field as RichTextarea;
    window.setTimeout(() => (rt.joditEditor ? rt.joditEditor.focus?.() : field.focus()), 60);
  }));
}

// محرر Jodit داخل تبويب كان مخفياً: نطلب إعادة حساب المقاسات عند إظهار التبويب
function initTabResize(): void {
  $$('[role="tab"]').forEach((t) => on(t, 'click', () => window.setTimeout(() => window.dispatchEvent(new Event('resize')), 30)));
}

function syncJoditTheme(): void {
  // الألوان نفسها تأتي من tokens الموقع (static/css/post-editor.css) فتتبدل فوراً؛ هنا نبدّل صنف الثيم أيضاً للنوافذ المنبثقة
  const apply = () => {
    const dark = document.documentElement.classList.contains('dark');
    $$('.jodit-container').forEach((c) => c.classList.toggle('jodit_theme_dark', dark));
    $$('textarea[data-rich-editor]').forEach((t) => {
      const ed = (t as RichTextarea).joditEditor;
      if (ed) ed.o.theme = dark ? 'dark' : 'default';
    });
  };
  window.addEventListener('kz:theme', apply);
  window.setTimeout(apply, 800);
}

initImagePreview();
initCounters();
initSeoPreview();
initForm();
initTabResize();
syncJoditTheme();
