"""وسوم واجهة كنوز: الأيقونات، أصول Vite، ترقيم الصفحات، وتحسينات عرض المحتوى."""
import json
import logging
import os
import re
from urllib.parse import urlencode

from django import template
from django.conf import settings
from django.templatetags.static import static
from django.utils.html import format_html
from django.utils.safestring import mark_safe

register = template.Library()
logger = logging.getLogger(__name__)


# ======================================================================
# الأيقونات: sprite واحد static/img/icons.svg (يُبنى بـ: cd frontend && npm run icons)
# ======================================================================
# أسماء Font Awesome القديمة المخزنة في Category.icon → أسماء الـ sprite
LEGACY_ICONS = {
    'fa-book': 'book', 'fa-book-open': 'book-open', 'fa-books': 'books', 'fa-graduation-cap': 'graduation',
    'fa-video': 'courses', 'fa-play': 'play', 'fa-play-circle': 'play', 'fa-newspaper': 'articles',
    'fa-award': 'grants', 'fa-medal': 'grants', 'fa-trophy': 'grants', 'fa-certificate': 'badge',
    'fa-folder': 'folder', 'fa-folder-open': 'folder', 'fa-tag': 'tag', 'fa-tags': 'tags',
    'fa-code': 'terminal', 'fa-laptop-code': 'laptop', 'fa-laptop': 'laptop', 'fa-desktop': 'monitor',
    'fa-globe': 'globe', 'fa-language': 'languages', 'fa-chart-line': 'trending', 'fa-chart-bar': 'chart',
    'fa-briefcase': 'handshake', 'fa-lightbulb': 'lightbulb', 'fa-star': 'star', 'fa-heart': 'heart',
    'fa-file-alt': 'file-text', 'fa-file': 'file', 'fa-flask': 'sparkles', 'fa-palette': 'palette',
    'fa-microscope': 'sparkles', 'fa-rocket': 'rocket', 'fa-bullseye': 'target', 'fa-users': 'users',
}
CATEGORY_TYPE_ICONS = {'courses': 'courses', 'articles': 'articles', 'grants': 'grants', 'books': 'books'}


@register.simple_tag
def icon(name, css='', label=''):
    """{% icon "search" %} أو {% icon "arrow-left" "kz-icon-dir" %}.  label = نص مقروء لقارئ الشاشة (وإلا تُخفى الأيقونة)."""
    href = '%s#%s' % (static('img/icons.svg'), name)
    cls = ('kz-icon %s' % css).strip()
    if label:
        return format_html('<svg class="{}" role="img" aria-label="{}" focusable="false"><use href="{}"/></svg>', cls, label, href)
    return format_html('<svg class="{}" aria-hidden="true" focusable="false"><use href="{}"/></svg>', cls, href)


@register.simple_tag
def category_icon(category, css=''):
    """أيقونة القسم: تقبل اسم sprite أو اسم Font Awesome قديم، وإلا أيقونة نوع القسم."""
    raw = (getattr(category, 'icon', '') or '').strip()
    name = None
    if raw:
        key = raw.split()[-1] if ' ' in raw else raw
        name = LEGACY_ICONS.get(key) or (raw if raw in CATEGORY_TYPE_ICONS.values() or re.fullmatch(r'[a-z0-9-]+', raw) else None)
    name = name or CATEGORY_TYPE_ICONS.get(getattr(category, 'category_type', ''), 'folder')
    return icon(name, css)


@register.simple_tag
def type_icon(category_type, css=''):
    return icon(CATEGORY_TYPE_ICONS.get(category_type, 'folder'), css)


# ======================================================================
# أصول Vite (بديل خفيف لـ django-vite بلا اعتماد إضافي)
# ======================================================================
_manifest_cache = {'mtime': None, 'data': {}}


def _manifest():
    path = os.path.join(settings.BASE_DIR, 'static', 'dist', 'manifest.json')
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return {}
    if _manifest_cache['mtime'] != mtime:
        with open(path, encoding='utf-8') as fh:
            _manifest_cache.update(mtime=mtime, data=json.load(fh))
    return _manifest_cache['data']


def _dist(path):
    return static('dist/' + path)


def _collect(manifest, key, seen):
    """يجمع (css, imports) لمدخل وكل ما يستورده بشكل ثابت."""
    css, imports = [], []
    chunk = manifest.get(key)
    if not chunk or key in seen:
        return css, imports
    seen.add(key)
    for dep in chunk.get('imports', []):
        c, i = _collect(manifest, dep, seen)
        css += c
        imports += i
        if dep in manifest:
            imports.append(manifest[dep]['file'])
    css += chunk.get('css', [])
    return css, imports


@register.simple_tag
def vite_client():
    """سكربت HMR أثناء التطوير فقط (VITE_DEV=True)."""
    if getattr(settings, 'VITE_DEV', False):
        return format_html('<script type="module" src="{}/@vite/client"></script>', settings.VITE_DEV_SERVER)
    return ''


@register.simple_tag
def vite_asset(entry):
    """{% vite_asset 'base' %} → وسوم CSS + modulepreload + script type=module لمدخل من frontend/src/entries."""
    key = 'entries/%s.ts' % entry
    if getattr(settings, 'VITE_DEV', False):
        return format_html('<script type="module" src="{}/{}"></script>', settings.VITE_DEV_SERVER, key)
    manifest = _manifest()
    chunk = manifest.get(key)
    if not chunk:
        logger.warning('vite: المدخل %s غير موجود في manifest (شغّل: cd frontend && npm run build)', key)
        return mark_safe('<!-- vite: assets not built -->')
    css, imports = _collect(manifest, key, set())
    out = []
    seen = set()
    for f in css:
        if f not in seen:
            seen.add(f)
            out.append(format_html('<link rel="stylesheet" href="{}">', _dist(f)))
    for f in imports:
        if f not in seen:
            seen.add(f)
            out.append(format_html('<link rel="modulepreload" href="{}">', _dist(f)))
    out.append(format_html('<script type="module" src="{}"></script>', _dist(chunk['file'])))
    return mark_safe('\n'.join(out))


# ======================================================================
# ترقيم الصفحات + الحفاظ على معاملات الـ query
# ======================================================================
@register.simple_tag
def page_range(page_obj, around=1):
    """قائمة أرقام الصفحات مع None كفواصل «…»: [1, None, 4, 5, 6, None, 20]."""
    total, current = page_obj.paginator.num_pages, page_obj.number
    wanted = sorted({1, total, *range(max(1, current - around), min(total, current + around) + 1)})
    out, prev = [], 0
    for n in wanted:
        if n - prev > 1:
            out.append(None)
        out.append(n)
        prev = n
    return out


@register.simple_tag(takes_context=True)
def qs(context, **overrides):
    """{% qs page=3 %} → ?a=1&page=3 : يحافظ على معاملات الطلب الحالية ويستبدل/يحذف (قيمة فاضية) ما يُمرَّر."""
    request = context['request']
    params = request.GET.copy()
    for key, value in overrides.items():
        if value in (None, ''):
            params.pop(key, None)
        else:
            params[key] = value
    encoded = urlencode(params, doseq=True)
    return '?' + encoded if encoded else '?'


# ======================================================================
# محتوى المقال
# ======================================================================
_BIDI_RE = re.compile(r'<(p|li|h[1-6]|blockquote|td|th|figcaption)(?=[\s>])((?:(?!\bdir=)[^>])*)>', re.I)


@register.filter
def bidi_html(html):
    """يضيف dir="auto" لعناصر الكتل في محتوى منظَّف مسبقاً، فيتجه كل مقطع إنجليزي/عربي حسب أول حرف فيه
    (حل لانقلاب علامات الترقيم عند خلط اللغتين في صفحة RTL). لا يغيّر شيئاً آخر."""
    if not html:
        return html
    return mark_safe(_BIDI_RE.sub(lambda m: '<%s dir="auto"%s>' % (m.group(1), m.group(2)), str(html)))


@register.filter
def reading_minutes(html):
    """تقدير زمن القراءة بالدقائق (200 كلمة/دقيقة)."""
    from django.utils.html import strip_tags
    words = len(strip_tags(str(html or '')).split())
    return max(1, round(words / 200))


@register.filter
def get_item(mapping, key):
    try:
        return mapping.get(key)
    except AttributeError:
        return None


@register.filter
def highlight(text, query):
    """{{ post.title|highlight:q }} → النص مهرَّباً مع <mark> حول كلمات البحث (مطابقة عربية متسامحة).
    يعامل المدخل كنص عادي دائماً (يهرّبه) فلا يُفلت منه HTML."""
    from core.search import highlight_html
    return highlight_html(text, query)


# ======================================================================
# {% capture as var %}...{% endcapture %}: يرسم المحتوى مرة ويخزّنه كنص عادي (بلا HTML ومسافات مكررة)
# ليُستعمل في أكثر من مكان (title / og:title / description) دون تكرار كتل القوالب الفرعية.
# ======================================================================
class CaptureNode(template.Node):
    def __init__(self, nodelist, var):
        self.nodelist, self.var = nodelist, var

    def render(self, context):
        from django.utils.html import strip_tags
        import html as _html
        text = _html.unescape(strip_tags(self.nodelist.render(context)))
        context[self.var] = ' '.join(text.split())
        return ''


@register.tag('capture')
def do_capture(parser, token):
    bits = token.split_contents()
    if len(bits) != 3 or bits[1] != 'as':
        raise template.TemplateSyntaxError("الصيغة: {% capture as اسم %}")
    nodelist = parser.parse(('endcapture',))
    parser.delete_first_token()
    return CaptureNode(nodelist, bits[2])
