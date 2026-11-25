"""بحث عربي متسامح: يجعل أ/إ/آ/ا و ة/ه و ى/ي والتشكيل والتطويل تتطابق مع بعضها.

الفكرة (تعمل بنفس الشكل على SQLite و PostgreSQL): نبني لكل كلمة بحث تعبيراً نمطياً غير حساس لحالة الأحرف
تُستبدل فيه الحروف المتكافئة بفئات أحرف، ويُسمح بين كل حرفين بعلامات تشكيل اختيارية، ثم نستعلم بـ __iregex.
أي حرف آخر يمرّ عبر re.escape فلا يمكن حقن تعبير نمطي (مثل `(` أو `.*` أو `\\`) عبر مربع البحث.
نوسّع الفئات بسرد الحروف صراحةً (لا مجالات a-z) لأن مجالات الأقواس في PostgreSQL تتبع الـ collation.
"""
import functools
import operator
import re
import unicodedata

from django.db.models import Case, Count, IntegerField, Q, Value, When
from django.utils.html import escape, format_html
from django.utils.safestring import mark_safe

# تشكيل (U+064B–U+0652) + ألف خنجرية (U+0670) + تطويل (U+0640)
DIACRITICS = 'ًٌٍَُِّْٰـ'
_DIACRITICS_CLASS = '[' + DIACRITICS + ']'
_OPTIONAL_DIACRITICS = _DIACRITICS_CLASS + '*'
_STRIP_RE = re.compile(_DIACRITICS_CLASS)

# مجموعات الأحرف المتكافئة (كل مجموعة تصبح فئة أحرف)
_EQUIV_GROUPS = (
    'اأإآٱ',   # ا أ إ آ ٱ
    'ةه',                          # ة ه
    'ىيی',                    # ى ي ی
    'كک',                     # ك ک
    '0٠۰', '1١۱', '2٢۲', '3٣۳', '4٤۴',
    '5٥۵', '6٦۶', '7٧۷', '8٨۸', '9٩۹',
)
_CLASS_OF = {}
for _group in _EQUIV_GROUPS:
    for _ch in _group:
        _CLASS_OF[_ch] = '[' + _group + ']'

MAX_TERMS = 6
MAX_TERM_LENGTH = 40
MAX_QUERY_LENGTH = 120


def strip_diacritics(text):
    return _STRIP_RE.sub('', text)


def clean_query(query):
    """يقصّ الاستعلام ويحذف محارف التحكم (منها NUL التي يرفضها PostgreSQL) ويوحّد الأشكال (NFKC)."""
    text = unicodedata.normalize('NFKC', str(query or ''))
    text = ''.join(' ' if unicodedata.category(c) == 'Cc' else c for c in text)
    return ' '.join(text.split())[:MAX_QUERY_LENGTH]


def split_terms(query):
    """كلمات البحث بعد التنظيف وحذف التشكيل (بحد أقصى MAX_TERMS كلمات، كل منها حتى MAX_TERM_LENGTH حرفاً)."""
    terms = []
    for raw in clean_query(query).split():
        term = strip_diacritics(raw)[:MAX_TERM_LENGTH]
        if term and term not in terms:
            terms.append(term)
    return terms[:MAX_TERMS]


def term_regex(term):
    """تعبير نمطي آمن لكلمة واحدة: حروف متكافئة + تشكيل اختياري بين الحروف. أي شيء آخر يُهرَّب."""
    term = strip_diacritics(clean_query(term).replace(' ', ''))
    pieces = [_CLASS_OF.get(ch) or re.escape(ch) for ch in term]
    return _OPTIONAL_DIACRITICS.join(pieces)


def term_regexes(query):
    return [rx for rx in (term_regex(t) for t in split_terms(query)) if rx]


# ---------------------------------------------------------------- استعلامات ORM
TEXT_FIELDS = ('title', 'excerpt', 'seo_title', 'seo_description', 'category__name', 'content')


def post_matches_q(regexes):
    """Q يطلب أن تظهر كل كلمة في أي من: العنوان/الملخص/حقول SEO/اسم القسم/المحتوى/اسم وسم.
    الوسوم عبر استعلام فرعي (pk__in) فلا تتضاعف الصفوف ولا نحتاج distinct()."""
    from django.apps import apps
    Post = apps.get_model('core', 'Post')
    through = Post.tags.through
    combined = Q()
    for rx in regexes:
        term_q = Q(pk__in=through.objects.filter(tag__name__iregex=rx).values('post_id'))
        for field in TEXT_FIELDS:
            term_q |= Q(**{field + '__iregex': rx})
        combined &= term_q
    return combined


def relevance_score(regexes):
    """درجة الصلة: التطابق في العنوان (3 لكل كلمة) ثم الملخص/عنوان SEO (1). لا تُستخدم بدون كلمات."""
    parts = []
    for rx in regexes:
        parts.append(Case(When(title__iregex=rx, then=Value(3)), default=Value(0), output_field=IntegerField()))
        parts.append(Case(When(Q(excerpt__iregex=rx) | Q(seo_title__iregex=rx), then=Value(1)),
                          default=Value(0), output_field=IntegerField()))
    return functools.reduce(operator.add, parts) if parts else Value(0)


def section_stats(queryset):
    """عدد النتائج الكلي وحسب القسم باستعلام واحد."""
    return queryset.aggregate(
        total=Count('pk'),
        courses=Count('pk', filter=Q(category__category_type='courses')),
        articles=Count('pk', filter=Q(category__category_type='articles')),
        grants=Count('pk', filter=Q(category__category_type='grants')),
        books=Count('pk', filter=Q(category__category_type='books')),
    )


def title_matches_q(query, fields=('title',)):
    """Q بسيط لاقتراحات/الإكمال التلقائي: كلمات البحث كلها في أحد الحقول."""
    regexes = term_regexes(query)
    if not regexes:
        return None
    combined = Q()
    for rx in regexes:
        term_q = Q()
        for field in fields:
            term_q |= Q(**{field + '__iregex': rx})
        combined &= term_q
    return combined


# ---------------------------------------------------------------- تمييز الكلمات (آمن)
def highlight_html(text, query):
    """يهرّب النص كاملاً ثم يلفّ الكلمات المطابقة بـ <mark>. المطابقة على النص الأصلي (لا على الـ HTML المهرَّب)
    ثم تُهرَّب كل قطعة على حدة، فلا يمكن لأي نص أو استعلام أن يُنتج وسماً."""
    text = '' if text is None else str(text)
    regexes = term_regexes(query)
    if not regexes or not text:
        return escape(text)
    pattern = re.compile('|'.join(sorted(regexes, key=len, reverse=True)), re.IGNORECASE)
    out, pos = [], 0
    for m in pattern.finditer(text):
        if m.end() == m.start():
            continue
        out.append(escape(text[pos:m.start()]))
        out.append(format_html('<mark>{}</mark>', m.group(0)))
        pos = m.end()
    out.append(escape(text[pos:]))
    return mark_safe(''.join(out))
