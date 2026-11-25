# دليل واجهة كنوز (Design System + قواعد القوالب)

هذا هو المرجع لكل من يعيد كتابة قالب. المرجع الحي: `templates/home.html` (+ `components/*`, `layouts/*`).

## 1) البناء والتشغيل
- المصدر: `frontend/src` (Vite + Tailwind v4 + TypeScript). الناتج: `static/dist` (مُتجاهَل في git، يُبنى في Docker).
- **Tailwind يمسح القوالب**: أي كلاس جديد تكتبه في قالب لا يظهر قبل إعادة البناء. أعد البناء بعد كل دفعة تعديلات:
  `cd frontend && npm run build:lock`  (قفل يمنع تصادم عدة مبانٍ متوازية). التحقق من الأنواع: `npx tsc --noEmit`.
- تشغيل سيرفر تجريبي بنسخة DB خاصة بك (لا تلمس `db.sqlite3` الأصلية أبداً):
  `bash "<scratch>/run/serve.sh" <port> <name>` — ينسخ DB تجريبية ويضيف مستخدمين: `qa_admin` (superuser) و`qa_staff` (staff+محرر) و`qa_user` — كلمة مرور الجميع `QA-pass-12345!`.
  السيرفر يخبّئ القوالب (`--noreload`): أعد تشغيله بنفس الأمر بعد تعديل القوالب.
- لقطات/فحص كونسول (Chrome حقيقي + WebGL): `KZ_PORT=<port> [KZ_LOGIN=qa_admin] node "<scratch>/run/probe.mjs" <path> <outname> <W> <H> <scrollY> <waitMs> [dark|light]`
  (في Git Bash ضع `export MSYS_NO_PATHCONV=1` قبله). الصور في `<scratch>/shots/<outname>.png` — افتحها بأداة Read لترى النتيجة فعلاً.
- الاختبارات: `export MY_SECRET_KEY=x-dev-key-for-tests-0123456789abcdef LOCAL=True DEBUG=False SECURE_COOKIES=False PYTHONUTF8=1; .venv/Scripts/python.exe manage.py test core advertisements analytics --noinput` (يجب أن تبقى كلها ناجحة).

## 2) قواعد غير قابلة للتفاوض
1. **RTL منطقي فقط**: `ms-/me-/ps-/pe-/start-/end-/text-start/text-end/border-s/border-e` — ممنوع `ml-/mr-/pl-/pr-/left-/right-/text-left/text-right/space-x-*` (إلا لعنصر LTR صريح مثل الكود). الأسهم: `{% icon "arrow-left" "kz-icon-dir" %}` (تنعكس تلقائياً).
2. **لا JS inline** (لا `onclick/onchange/onsubmit`، لا `<script>` بمنطق في القوالب). السلوك عبر data-attributes (القسم 5) أو وحدة TS في مدخل الصفحة.
3. **لا ألوان hex ولا gray-*/slate-* في القوالب**: استخدم الـ tokens (`bg-surface`، `text-ink`، `text-ink-2`، `text-muted`، `border-line`، `bg-raised`، `text-brand`، `bg-brand-solid`، `text-danger`…) أو كلاسات المكوّنات `kz-*`. ألوان الأقسام: ضع `data-section="courses|articles|grants|books"` على حاوية فتتلوّن الشارات/الأزرار/الأيقونات تلقائياً عبر `--c` و`--c-ink`.
4. **الأيقونات** فقط `{% icon "name" %}` (sprite). أيقونة ناقصة؟ أضفها في `frontend/scripts/build-icons.mjs` (خريطة LUCIDE) ثم `npm run icons` — لا Font Awesome ولا emoji كأيقونات.
5. **إتاحة**: `<h1>` واحد لكل صفحة، ترتيب عناوين سليم، كل حقل له `<label for>` (استخدم `components/form_field.html`)، أزرار الأيقونات لها `aria-label`، الجداول `<th scope>`، لا تعتمد على اللون وحده، روابط بنص مفهوم.
6. **المحتوى يعمل بدون JS**: لا تُخفِ شيئاً بـ JS فقط. الحركة اختيارية عبر `data-reveal`.
7. **صور**: `width`/`height` دائماً، `loading="lazy" decoding="async"` تحت الطيّ، `fetchpriority="high"` لصورة LCP فقط.
8. **نصوص**: عربية فصحى بسيطة، بلا أخطاء إملائية. أرقام لاتينية (الإعداد القائم). محتوى المستخدم الذي يختلط فيه الإنجليزي: `dir="auto"` على العنصر.
9. **الأمان**: لا `|safe` إلا على HTML منظَّف أصلاً (محتوى المنشور: `{{ post.content|bidi_html }}`)، كل نموذج POST فيه `{% csrf_token %}`، الحذف/التغيير بـ POST فقط، لا قيم GET خام في JS/attributes.
10. **لا تكسر العقود** (القسم 6).

## 3) الـ Tokens (CSS variables + أدوات Tailwind)
سطوح: `bg-plane` (خلفية الصفحة)، `bg-surface` (البطاقات)، `bg-raised` (مرتفع/hover)، `border-line`. نص: `text-ink`، `text-ink-2`، `text-muted`. علامة: `text-brand`، `bg-brand-solid`. حالات: `success|warning|danger|info` (+ `--kz-*-bg`). أقسام: `courses` أزرق، `articles` أخضر، `grants` كهرماني، `books` بنفسجي. ظل: `shadow-card`/`shadow-lift`. الثيم داكن افتراضياً و`.dark` على `<html>`؛ كل token يتبدل تلقائياً — **لا تكتب `dark:` إلا نادراً**.

## 4) المكوّنات (`templates/components/*`) — استخدمها ولا تكرر الماركاب
| المكوّن | المعاملات |
|---|---|
| `post_card.html` | `post`، `show_category` (افتراضي نعم)، `index`، `eager` |
| `pagination.html` | `page_obj` (يحفظ كل معاملات GET) |
| `pagehead.html` | `title`، `lead`، `eyebrow`، `section`، `icon` |
| `stat_card.html` | `label`، `value`، `icon`، `section`، `count` |
| `empty_state.html` | `title`، `text`، `icon`، `cta_url`، `cta_label` |
| `form_field.html` | `field`، `icon`، `hint` |
| `countdown.html` | `seconds`، `url`، `label`، `hint`، `section` — لكل الروابط المؤجلة (مقال/تنزيل كتاب/تقديم منحة) |
| `breadcrumb.html` | `parent_label`، `parent_url`، `current` |
| `share.html` | `url` (مطلق)، `title` |
| `app_nav.html` | قائمة اللوحات (تُضمَّن عبر `layouts/app.html`) |
الاستخدام: `{% include "components/x.html" with a=b %}`.
**الهياكل**: `base.html` (عام؛ كتل: `meta`، `meta_description`، `og_title`، `og_image`، `extra_head`، `title`، `extra_css`، `body_class`، `scene`، `scene_tone`، `ad_header`، `content`، `ad_footer`، `page_entry`، `extra_js`)، `layouts/auth.html`، `layouts/app.html`، `layouts/error.html`، `pages/_page.html` (صفحات نصية).
**وسوم** (`{% load ui %}`): `icon`، `category_icon`، `type_icon`، `vite_asset 'entry'`، `page_range`، `qs page=3` (يحافظ على الـ query)، فلاتر `bidi_html`، `reading_minutes`، `get_item`.
**كلاسات مكوّنات** (في `frontend/src/styles/app.css`): `kz-container(-narrow)`، `kz-section`، `kz-grid-cards`، `kz-card(-pad,-hover)`، `kz-glass`، `kz-btn` + `-primary|-secondary|-ghost|-danger|-section` + `-sm|-lg|-icon|-block`، `kz-badge(-section|-success|-warning|-danger|-info)`، `kz-chip`، `kz-input|select|textarea|check|label|help|error`، `kz-field-icon`، `kz-alert-*`، `kz-table-wrap/kz-table/kz-table-stack`، `kz-tabs`، `kz-prose`، `kz-progress`، `kz-ring`، `kz-stat`، `kz-empty`، `kz-pagehead`، `kz-app/kz-side`، `kz-hp` (honeypot). حقول نماذج Django تأخذ الكلاسات الدلالية تلقائياً من `core/forms.py`. احتجت كلاساً جديداً؟ أضفه **في نهاية app.css** داخل `@layer components` تحت تعليق باسمك — إضافات فقط، لا تعدّل الموجود.

## 5) السلوكيات عبر data-attributes (في `frontend/src/ui/*` و`motion/*`)
`data-reveal[=fade|scale]` + `style="--i:n"` (كشف تدريجي) · `data-reveal-group` (تتابع للأبناء) · `data-tilt="6"` · `data-magnetic` · `data-count-to="123"` · `data-autosubmit` (select) · `data-confirm="نص"` (form/button) · `data-toggle-password="#id"` · `data-counter` + `<span data-counter-for="id">` · `data-once` (form) · `data-copy`/`data-copy-from` · `data-share` · `data-tabs` + `role=tab/tabpanel` (ARIA، يدعم `?tab=`) · `data-countdown` (مكوّن countdown) · `data-pop-toggle` (قائمة منسدلة) · `data-search-widget/input/list` · `data-ajax-post` + `data-remove` (app.ts) · `data-select-all`/`data-select-item` · `data-dismiss` · `data-view`/`data-view-target` (شبكة/قائمة، section.ts) · `data-toc`/`data-toc-list`/`data-article`/`data-read-progress` (post.ts).
مدخل الصفحة: `{% block page_entry %}{% vite_asset 'home' %}{% endblock %}` — المداخل: `base` (تلقائي)، `home`، `section`، `post`، `auth`، `app`، `editor`، `analytics`. وحدة جديدة؟ ضعها في `frontend/src/ui/` واستوردها من مدخل صفحتك.

## 6) العقود التي لا تُكسر
- **الإعلانات**: `{% load ad_tags %}{% ad_slot 'CODE' %}` بالأكواد الموجودة: `header_banner`, `sidebar_left`, `footer_banner` (في base)، `home_middle`، `list_between` (بعد البطاقة السادسة في قوائم الأقسام)، `post_top`، `post_bottom`. وسم الإعلان `.kz-ad[data-ad-id]` لا يُخفى ولا يوضع في عنصر `overflow:hidden` يقصّه (يعدّ `kz-ads.js` الظهور بـ IntersectionObserver).
- **التتبع**: `static/js/kz-track.js` (في base لغير الـ staff) — لا تغيّره.
- **المحرر**: `textarea[data-rich-editor]` + `static/js/post-editor.js` + Jodit (`{{ form.media }}` داخل الصفحة) + `/editor/upload-image/`. الثيم الداكن لـ Jodit في `static/css/post-editor.css`.
- **البحث**: `GET /search/?q=&category=&sort=`، الاكتمال `GET /autocomplete_search/?term=` ← `[{title,url}]`.
- **معاملات التصفح**: articles `category=<Category.name>&sort=newest|popular|commented`، courses `category=<id>&sort=`، books `type=book|summary&category=<name>&sort=newest|downloads|popular`، grants `type=scholarship|training&sort=deadline|newest|funding|popular`، الكل `page`.
- **نماذج**: أسماء الحقول (`username/password/remember_me/next`، `password1/2`، `new_password1/2`، `old_password`، `full_name/phone/birth_date/bio/profile_image`، التعليق `name/email/content` + `comment_form=1` + honeypot `website`)، أزرار المنشور `save_draft|submit_review|publish_now`، حقول `id_*` في فورم المنشور.
- **SEO**: كتل `meta`/`title`/`og_*`، `{% post_jsonld %}`/`{% website_jsonld %}` (seo_tags)، canonical، `noindex` للوحات.
- **الثيم**: كوكي `theme` يقرأه السيرفر على `<html>`.

## 7) المسرح ثلاثي الأبعاد
`{% block scene %}home|courses|articles|grants|books|article|search|auth|notfound|ambient{% endblock %}` + اختيارياً `{% block scene_tone %}courses{% endblock %}` (لون المشهد الهادئ). بدون `scene` لا يُحمَّل شيء (لوحات التحكم/التحليلات: بلا WebGL). المحتوى فوق المسرح: اترك الأقسام الأولى شفافة وضع المحتوى القرائي الكثيف على `kz-card`/`bg-surface`.
