"""اختبارات البحث العربي المتسامح (core/search.py) وتمييز النتائج الآمن وصفحة النتائج."""
from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import connection
from django.template import Context, Template
from django.test import SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils.safestring import SafeString

from core import search
from core.models import Category, Post, Tag

PASSWORD = 'Pass-12345!'


class RegexBuilderTests(SimpleTestCase):
    """الوحدة: بناء التعبير النمطي وتهريبه وتمييز النص (بلا قاعدة بيانات)."""

    def test_normalization_classes_and_diacritics(self):
        import re
        rx = re.compile(search.term_regex('إسلام'), re.I)
        for text in ('اسلام', 'أسلام', 'آسلام', 'إسلام', 'إِسْلَام', 'اسـلام'):
            self.assertTrue(rx.search(text), text)
        self.assertTrue(re.search(search.term_regex('مدرسة'), 'مدرسه', re.I))
        self.assertTrue(re.search(search.term_regex('مدرسه'), 'مدرسةٌ', re.I))
        self.assertTrue(re.search(search.term_regex('على'), 'علي', re.I))
        self.assertTrue(re.search(search.term_regex('مصطفى'), 'مصطفي', re.I))
        self.assertTrue(re.search(search.term_regex('2024'), 'سنة ٢٠٢٤', re.I))
        self.assertFalse(re.search(search.term_regex('كتاب'), 'قلم', re.I))

    def test_input_diacritics_are_ignored(self):
        self.assertEqual(search.term_regex('كِتَاب'), search.term_regex('كتاب'))

    def test_regex_metacharacters_are_escaped(self):
        import re
        for hostile in ('(', ')', '.*', '\\', '[a-z', 'a|b', '+++', '?', '^$', '{1,2}', '(?i)', '(a+)+$', '\\1'):
            rx = search.term_regex(hostile)
            compiled = re.compile(rx, re.I)           # لا يرمي re.error
            self.assertIsNone(compiled.search('نص عادي بلا رموز'), hostile)
            self.assertTrue(compiled.search('xx ' + hostile + ' yy'), hostile)   # يطابق الحرف نفسه حرفياً

    def test_split_terms_limits_and_control_chars(self):
        self.assertEqual(search.split_terms('  بايثون \x00 للمبتدئين  '), ['بايثون', 'للمبتدئين'])
        self.assertEqual(len(search.split_terms('a b c d e f g h i j')), search.MAX_TERMS)
        self.assertEqual(search.split_terms(''), [])
        self.assertEqual(search.split_terms('ـــ'), [])      # تطويل فقط
        self.assertLessEqual(len(search.split_terms('x' * 500)[0]), search.MAX_TERM_LENGTH)

    def test_highlight_wraps_matches_and_ignores_variants(self):
        out = search.highlight_html('تعلّم الإسلام والعلوم', 'اسلام')
        self.assertIn('ال<mark>إسلام</mark>', out)
        self.assertIsInstance(out, SafeString)

    def test_highlight_is_xss_safe(self):
        payloads = ['<script>alert(1)</script>', '"><img src=x onerror=alert(1)>', "';alert(1);//", '&lt;b&gt;', '<mark>x</mark>']
        for payload in payloads:
            # الاستعلام والنص كلاهما عدائي: الوسوم الوحيدة في الناتج هي <mark> التي نضيفها نحن
            for text, query in (('نص يحوي ' + payload + ' ونهاية', payload), (payload, 'alert'), (payload, 'img')):
                out = str(search.highlight_html(text, query))
                stripped = out.replace('<mark>', '').replace('</mark>', '')
                self.assertNotIn('<', stripped, (text, query))
                self.assertNotIn('>', stripped, (text, query))
                self.assertNotIn('"', stripped, (text, query))
        # استعلام بريء على نص عدائي
        out = str(search.highlight_html('<script>alert(1)</script>', 'script'))
        self.assertEqual(out, '&lt;<mark>script</mark>&gt;alert(1)&lt;/<mark>script</mark>&gt;')
        # لا نطابق داخل الكيانات المهرَّبة: «amp» لا يكسر &amp;
        self.assertEqual(str(search.highlight_html('a & b', 'amp')), 'a &amp; b')

    def test_highlight_empty_inputs(self):
        self.assertEqual(str(search.highlight_html(None, 'x')), '')
        self.assertEqual(str(search.highlight_html('نص <b>', '')), 'نص &lt;b&gt;')

    def test_highlight_template_filter(self):
        tpl = Template('{% load ui %}{{ t|highlight:q }}')
        html = tpl.render(Context({'t': 'كتاب <i>بايثون</i>', 'q': 'بايثون'}))
        self.assertEqual(html, 'كتاب &lt;i&gt;<mark>بايثون</mark>&lt;/i&gt;')


@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class SearchViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('s_user', 's@example.test', PASSWORD)
        cls.cats = {t: Category.objects.create(name=l, category_type=t) for t, l in Category.CATEGORY_TYPES}

    def setUp(self):
        cache.clear()

    def make(self, title, kind='articles', **extra):
        extra.setdefault('status', Post.Status.PUBLISHED)
        extra.setdefault('content', '<p>محتوى</p>')
        return Post.objects.create(title=title, category=self.cats[kind], author=self.user, **extra)

    def titles(self, **params):
        resp = self.client.get('/search/', params)
        self.assertEqual(resp.status_code, 200)
        return [p.title for p in resp.context['results']]

    # ---------- مطابقة الأحرف المتكافئة
    def test_alef_variants_match_each_other(self):
        self.make('الإسلام والحضارة')
        for q in ('اسلام', 'إسلام', 'أسلام', 'الاسلام', 'الإسلام'):
            self.assertEqual(self.titles(q=q), ['الإسلام والحضارة'], q)

    def test_teh_marbuta_and_heh(self):
        self.make('مدرسة الحياة')
        self.assertEqual(self.titles(q='مدرسه'), ['مدرسة الحياة'])
        self.make('كتابه الأخير')
        self.assertIn('كتابه الأخير', self.titles(q='كتابة'))

    def test_alef_maqsura_and_yeh(self):
        self.make('قصة مصطفى كامل')
        self.assertEqual(self.titles(q='مصطفي'), ['قصة مصطفى كامل'])
        self.make('تعلم على الإنترنت')
        self.assertIn('تعلم على الإنترنت', self.titles(q='علي'))

    def test_diacritics_and_tatweel(self):
        self.make('تعلّم البرمجة')
        self.assertEqual(self.titles(q='تعلم'), ['تعلّم البرمجة'])
        self.assertEqual(self.titles(q='تَعَلُّم'), ['تعلّم البرمجة'])
        self.assertEqual(self.titles(q='تعـــلم'), ['تعلّم البرمجة'])
        self.make('كِتَابُ الأمل')
        self.assertEqual(self.titles(q='كتاب'), ['كِتَابُ الأمل'])

    def test_arabic_indic_digits(self):
        self.make('منح 2024 الدراسية')
        self.assertEqual(self.titles(q='٢٠٢٤'), ['منح 2024 الدراسية'])

    def test_matches_content_excerpt_seo_category_and_tag(self):
        by_content = self.make('عنوان أول', content='<p>شرح الإحصاء التطبيقي</p>')
        by_excerpt = self.make('عنوان ثان', excerpt='مقدمة في الإحصاء')
        by_seo = self.make('عنوان ثالث', seo_title='دليل الإحصاء', seo_description='وصف')
        tagged = self.make('عنوان رابع')
        tagged.tags.add(Tag.objects.create(name='الإحصاء'))
        self.make('غير ذي صلة')
        found = set(self.titles(q='احصاء'))
        self.assertEqual(found, {by_content.title, by_excerpt.title, by_seo.title, tagged.title})
        # اسم القسم
        self.assertIn('عنوان أول', self.titles(q='المقالات'))

    def test_all_terms_must_match_across_fields(self):
        self.make('بايثون للمبتدئين', content='<p>شرح مبسط</p>')
        self.make('بايثون متقدم')
        self.assertEqual(self.titles(q='بايثون مبتدئين'), ['بايثون للمبتدئين'])
        self.assertEqual(self.titles(q='بايثون جافا'), [])

    def test_drafts_never_match(self):
        self.make('مسودة سرية إسلام', status=Post.Status.DRAFT)
        self.assertEqual(self.titles(q='اسلام'), [])
        self.assertEqual(self.client.get('/autocomplete_search/', {'term': 'اسلام'}).json(), [])

    # ---------- الأمان
    def test_regex_injection_is_safe(self):
        self.make('مقال عادي')
        for hostile in ('(', ')', '.*', '\\', '[', '(?i)', '(a+)+$', '\\1', '|', '*', '+', '?', '{', '}', '%', '_'):
            self.assertEqual(self.titles(q=hostile), [], hostile)
            resp = self.client.get('/autocomplete_search/', {'term': hostile})
            self.assertEqual(resp.status_code, 200, hostile)
            self.assertEqual(resp.json(), [], hostile)

    def test_dot_star_does_not_match_everything(self):
        self.make('مقال عادي')
        self.assertEqual(self.titles(q='.*'), [])

    def test_literal_special_characters_are_findable(self):
        self.make('تعلم C++ و(Python) بسرعة')
        self.assertEqual(self.titles(q='C++'), ['تعلم C++ و(Python) بسرعة'])
        self.assertEqual(self.titles(q='(Python)'), ['تعلم C++ و(Python) بسرعة'])

    def test_nul_and_control_characters(self):
        self.make('مقال عادي')
        resp = self.client.get('/search/', {'q': 'مقال\x01'})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([p.title for p in resp.context['results']], ['مقال عادي'])
        # NUL يُرفض مبكراً (RejectNullBytesMiddleware) بدل 500 على PostgreSQL
        self.assertEqual(self.client.get('/search/', {'q': 'مقال\x00'}).status_code, 400)

    def test_query_of_only_diacritics_returns_nothing(self):
        self.make('مقال عادي')
        resp = self.client.get('/search/', {'q': 'ـــ'})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['search_stats']['total'], 0)

    def test_results_page_escapes_query_and_highlights_safely(self):
        self.make('مقال عن بايثون', excerpt='نبذة <script>alert(1)</script> عن بايثون')
        payload = '"><script>alert(7)</script>'
        resp = self.client.get('/search/', {'q': payload})
        self.assertNotContains(resp, '<script>alert(7)</script>')
        resp = self.client.get('/search/', {'q': 'بايثون'})
        self.assertContains(resp, '<mark>بايثون</mark>', count=None)
        self.assertNotContains(resp, '<script>alert(1)</script>')

    # ---------- الحالات الحدّية والتصفح
    def test_empty_query_and_no_category_is_empty(self):
        self.make('مقال')
        resp = self.client.get('/search/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['search_stats']['total'], 0)
        self.assertEqual(len(resp.context['results']), 0)
        resp = self.client.get('/search/', {'q': '   '})
        self.assertEqual(resp.context['search_stats']['total'], 0)

    def test_category_only_browsing_still_works(self):
        self.make('مقال', 'articles')
        self.make('كورس', 'courses')
        resp = self.client.get('/search/', {'category': 'articles'})
        self.assertEqual([p.title for p in resp.context['results']], ['مقال'])
        self.assertEqual(resp.context['search_stats']['total'], 1)
        self.assertContains(resp, 'مقال')

    def test_query_plus_category_filters_and_chip_counts_ignore_category(self):
        self.make('بايثون مقال', 'articles')
        self.make('بايثون كورس', 'courses')
        self.make('بايثون كتاب', 'books')
        resp = self.client.get('/search/', {'q': 'بايثون', 'category': 'courses'})
        self.assertEqual([p.title for p in resp.context['results']], ['بايثون كورس'])
        stats = resp.context['search_stats']
        self.assertEqual((stats['total'], stats['courses'], stats['articles'], stats['books'], stats['grants']), (1, 1, 1, 1, 0))
        # قسم غير معروف: لا نتائج ولا خطأ
        resp = self.client.get('/search/', {'q': 'بايثون', 'category': 'zzz'})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['search_stats']['total'], 0)

    def test_title_matches_rank_first(self):
        body_only = self.make('شيء آخر', content='<p>نص عن الذكاء الاصطناعي</p>')
        in_title = self.make('مقدمة الذكاء الاصطناعي')
        Post.objects.filter(pk=in_title.pk).update(publish_date=body_only.publish_date - __import__('datetime').timedelta(days=30))
        self.assertEqual(self.titles(q='ذكاء'), [in_title.title, body_only.title])
        self.assertEqual(self.titles(q='ذكاء', sort='date'), [body_only.title, in_title.title])

    def test_sort_options(self):
        a = self.make('باء بايثون', views=5)
        b = self.make('ألف بايثون', views=50)
        self.assertEqual(self.titles(q='بايثون', sort='title'), ['ألف بايثون', 'باء بايثون'])
        self.assertEqual(self.titles(q='بايثون', sort='popularity'), [b.title, a.title])

    def test_no_duplicate_rows_with_many_matching_tags(self):
        post = self.make('مقال متعدد الوسوم')
        for i in range(4):
            post.tags.add(Tag.objects.create(name=f'وسم بايثون {i}'))
        self.assertEqual(self.titles(q='بايثون'), ['مقال متعدد الوسوم'])

    def test_pagination_keeps_query(self):
        for i in range(14):
            self.make(f'بايثون رقم {i}')
        resp = self.client.get('/search/', {'q': 'بايثون', 'sort': 'date'})
        self.assertEqual(len(resp.context['results']), 12)
        self.assertContains(resp, 'q=%D8%A8%D8%A7%D9%8A%D8%AB%D9%88%D9%86')
        self.assertContains(resp, 'page=2')
        resp = self.client.get('/search/', {'q': 'بايثون', 'page': 2})
        self.assertEqual(len(resp.context['results']), 2)

    # ---------- الأداء
    def test_no_n_plus_one_in_results(self):
        def count_queries(n):
            Post.objects.all().delete()
            Tag.objects.all().delete()
            for i in range(n):
                p = self.make(f'بايثون {i}', excerpt='ملخص')
                p.tags.add(Tag.objects.create(name=f'وسم{i}'))
            cache.clear()
            with CaptureQueriesContext(connection) as ctx:
                resp = self.client.get('/search/', {'q': 'بايثون'})
            self.assertEqual(len(resp.context['results']), n)
            return len(ctx)
        self.assertEqual(count_queries(2), count_queries(11))

    def test_stats_use_single_aggregate_query(self):
        for i in range(3):
            self.make(f'بايثون {i}')
        cache.clear()
        with CaptureQueriesContext(connection) as ctx:
            self.client.get('/search/', {'q': 'بايثون'})
        aggregates = [q for q in ctx.captured_queries if 'COUNT' in q['sql'] and 'FILTER' in q['sql'].upper() or q['sql'].upper().count('COUNT(') >= 5]
        self.assertLessEqual(len(aggregates), 1)

    # ---------- الإكمال التلقائي
    def test_autocomplete_arabic_variants_and_shape(self):
        self.make('دورة الإسلام والعلوم')
        data = self.client.get('/autocomplete_search/', {'term': 'اسلام'}).json()
        self.assertEqual(len(data), 1)
        self.assertEqual(set(data[0]), {'title', 'url'})
        self.assertEqual(data[0]['title'], 'دورة الإسلام والعلوم')
        self.assertEqual(self.client.get('/autocomplete_search/', {'term': ''}).json(), [])
        self.assertEqual(self.client.get('/autocomplete_search/').json(), [])

    def test_autocomplete_includes_matching_category(self):
        self.make('منشور')
        data = self.client.get('/autocomplete_search/', {'term': 'المقالات'}).json()
        self.assertIn({'title': 'المقالات', 'url': self.cats['articles'].get_absolute_url()}, data)

    def test_autocomplete_does_not_load_full_content(self):
        for i in range(5):
            self.make(f'بايثون {i}', content='<p>' + 'نص طويل ' * 500 + '</p>')
        with CaptureQueriesContext(connection) as ctx:
            data = self.client.get('/autocomplete_search/', {'term': 'بايثون'}).json()
        self.assertEqual(len(data), 5)
        main = [q['sql'] for q in ctx.captured_queries if 'core_post' in q['sql'] and 'SELECT' in q['sql']][0]
        select_part = main.split(' FROM ')[0]
        self.assertNotIn('"content"', select_part)
