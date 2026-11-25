"""اختبارات صفحات القوائم: الأقسام الأربعة + الفئة + الكاتب + الوسم، والنوع الفرعي، وأماكن الإعلانات."""
import importlib
import re
from datetime import timedelta

from django.apps import apps as django_apps
from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from advertisements.models import Advertisement, AdPlacement
from core.forms import PostForm
from core.models import Category, Comment, Post, SiteSettings, Tag

PASSWORD = 'Pass-12345!'
SECTIONS = ('courses', 'articles', 'grants', 'books')
ROUTES = {'courses': '/courses/', 'articles': '/articles/', 'grants': '/grants/', 'books': '/books/'}


class SectionBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author = User.objects.create_user('sec_author', 'sa@example.test', PASSWORD, first_name='سارة', last_name='أحمد')
        cls.other = User.objects.create_user('sec_other', 'so@example.test', PASSWORD)
        cls.cats = {t: Category.objects.create(name=l, category_type=t) for t, l in Category.CATEGORY_TYPES}

    def setUp(self):
        cache.clear()

    def make(self, kind='articles', title='منشور', author=None, category=None, **extra):
        extra.setdefault('status', Post.Status.PUBLISHED)
        return Post.objects.create(title=title, category=category or self.cats[kind], author=author or self.author,
                                   content='<p>نص</p>', **extra)

    def populate(self, n, start=0):
        tags = [Tag.objects.get_or_create(name=f'وسم{i}')[0] for i in range(3)]
        for i in range(start, start + n):
            for kind in SECTIONS:
                kw = {}
                if kind == 'grants':
                    kw = {'deadline': timezone.localdate() + timedelta(days=i % 40), 'subtype': 'scholarship' if i % 2 else 'training'}
                if kind == 'books':
                    kw = {'subtype': 'book' if i % 2 else 'summary'}
                post = self.make(kind, f'{kind}-{i}', author=[self.author, self.other][i % 2], **kw)
                post.tags.add(*tags[: (i % 3) + 1])
                Comment.objects.create(post=post, name='ن', email='a@b.test', content='x', is_approved=True)


@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class SectionPagesTests(SectionBase):
    def test_all_pages_render_with_one_h1_and_no_inline_js(self):
        self.populate(2)
        for section, url in ROUTES.items():
            with self.subTest(url=url):
                resp = self.client.get(url)
                self.assertEqual(resp.status_code, 200)
                html = resp.content.decode()
                self.assertEqual(html.count('<h1'), 1)
                self.assertNotRegex(html, r'\sonclick=|\sonchange=|\sonsubmit=')
                self.assertEqual(resp.context['section'], section)
                self.assertIn('data-view-target', html)
                self.assertIn('<noscript><button type="submit"', html)       # الفلاتر تعمل بدون JS
                self.assertContains(resp, 'action="/search/"')               # بحث مقيّد بالقسم
                self.assertContains(resp, f'name="category" value="{section}"')
                self.assertEqual(len(resp.context['stats']), 4)

    def test_invalid_and_hostile_params_never_500_and_are_not_echoed(self):
        self.populate(1)
        bad = ['sort=zzz', 'type=zzz', 'category=%3Cscript%3Ealert(1)%3C/script%3E', 'category=abc', 'page=abc', 'page=999',
               'page=-1', 'sort=%27%3Bdrop', 'type=book&sort=deadline&category=999']
        for url in ROUTES.values():
            for q in bad:
                with self.subTest(url=url, q=q):
                    resp = self.client.get(f'{url}?{q}')
                    self.assertEqual(resp.status_code, 200)
                    self.assertNotContains(resp, '<script>alert(1)')
                    self.assertNotContains(resp, "';drop")

    def test_query_param_contracts_are_preserved(self):
        art2 = Category.objects.create(name='تقنية', category_type='articles')
        a = self.make('articles', 'عادي'); b = self.make('articles', 'تقني', category=art2)
        resp = self.client.get('/articles/', {'category': 'تقنية'})
        self.assertEqual([p.pk for p in resp.context['posts']], [b.pk])
        self.assertEqual(resp.context['current_category_filter'], 'تقنية')
        self.assertContains(resp, 'aria-current="true"')
        pop = self.make('articles', 'مشهور', views=500)
        self.assertEqual(self.client.get('/articles/?sort=popular').context['posts'][0].pk, pop.pk)
        # الكورسات: category=<id>
        c2 = Category.objects.create(name='لغات', category_type='courses')
        c = self.make('courses', 'كورس لغة', category=c2)
        self.make('courses', 'كورس عام')
        self.assertEqual([p.pk for p in self.client.get('/courses/', {'category': c2.id}).context['posts']], [c.pk])
        self.assertEqual(self.client.get('/courses/?sort=nonsense').context['current_sort'], 'newest')
        self.assertEqual(a.category.category_type, 'articles')

    def test_stats_are_real_numbers_only(self):
        self.make('articles', 'أ', views=10)
        self.make('articles', 'ب', views=5, author=self.other)
        self.make('articles', 'مسودة', status=Post.Status.DRAFT, views=1000)
        stats = {s['label']: s['value'] for s in self.client.get('/articles/').context['stats']}
        self.assertEqual(stats['مقال منشور'], 2)
        self.assertEqual(stats['كاتب'], 2)
        self.assertEqual(stats['مشاهدة'], 15)
        html = self.client.get('/books/').content.decode()
        for fake in ('تنزيل', 'محاضر', 'ممولة بالكامل', 'دولي'):
            self.assertNotIn(fake, html)

    def test_grants_stats_deadline_cards_and_sort(self):
        today = timezone.localdate()
        self.make('grants', 'بعيدة', deadline=today + timedelta(days=60), subtype='scholarship')
        soon = self.make('grants', 'قريبة', deadline=today + timedelta(days=3), subtype='training')
        self.make('grants', 'منتهية', deadline=today - timedelta(days=2))
        self.make('grants', 'بلا موعد')
        resp = self.client.get('/grants/')
        stats = {s['label']: s['value'] for s in resp.context['stats']}
        self.assertEqual(stats['فرصة متاحة'], 3)             # المنتهية لا تُحسب
        self.assertEqual(stats['موعدها خلال 30 يوماً'], 1)
        self.assertEqual(stats['منحة دراسية'], 1)
        self.assertEqual(stats['تدريب'], 1)
        titles = [p.title for p in resp.context['posts']]
        self.assertEqual(titles[0], 'قريبة')
        self.assertEqual(titles[-1], 'منتهية')
        self.assertContains(resp, 'متبقٍ <span class="kz-num">3</span> يوم')   # عدّاد الأيام من الموعد الحقيقي
        self.assertContains(resp, 'انتهى التقديم في')
        self.assertContains(resp, soon.get_subtype_display())                   # شارة النوع الفرعي

    def test_featured_only_with_real_data_and_first_page(self):
        self.make('articles', 'عادي', views=3)
        self.assertEqual(self.client.get('/articles/').context['featured_posts'], [])
        self.assertNotContains(self.client.get('/articles/'), 'id="featured-title"')
        hot = self.make('articles', 'رائج', views=300)
        resp = self.client.get('/articles/')
        self.assertEqual([p.pk for p in resp.context['featured_posts']], [hot.pk])
        self.assertContains(resp, 'id="featured-title"')
        self.assertNotContains(self.client.get('/articles/?category=%D9%84%D8%A7'), 'id="featured-title"')  # تصفية: بلا مميز

    def test_empty_states(self):
        filters = {'courses': '?category=999', 'articles': '?category=zzz', 'grants': '?type=scholarship', 'books': '?type=book'}
        for section, url in ROUTES.items():
            with self.subTest(url=url):
                resp = self.client.get(url)
                self.assertEqual(resp.status_code, 200)
                self.assertContains(resp, 'لا يوجد محتوى هنا بعد')
                self.assertContains(self.client.get(url + filters[section]), 'لا توجد نتائج مطابقة')

    def test_pagination_keeps_query_params(self):
        for i in range(14):
            self.make('articles', f'م{i}', views=i)
        resp = self.client.get('/articles/?sort=popular')
        self.assertEqual(len(resp.context['posts']), 12)
        self.assertContains(resp, 'sort=popular&amp;page=2')
        self.assertEqual(len(self.client.get('/articles/?sort=popular&page=2').context['posts']), 2)


@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class SubtypeTests(SectionBase):
    def test_subtype_field_wins_over_title_heuristic(self):
        summary = self.make('books', 'ملخص كتاب العادات', subtype='summary')   # العنوان فيه «كتاب» لكنه ملخص
        book = self.make('books', 'العادات الذرية', subtype='book')
        legacy_book = self.make('books', 'كتاب قديم بلا نوع')                  # نوعه فارغ → تخمين العنوان
        legacy_sum = self.make('books', 'عنوان', seo_keywords='ملخص, قراءة')
        self.make('books', 'مجهول النوع')
        books = {p.pk for p in self.client.get('/books/?type=book').context['posts']}
        sums = {p.pk for p in self.client.get('/books/?type=summary').context['posts']}
        self.assertEqual(books, {book.pk, legacy_book.pk})
        self.assertEqual(sums, {summary.pk, legacy_sum.pk})
        self.assertEqual(self.client.get('/books/?type=zzz').context['current_type'], '')   # قيمة غير معروفة = بلا تصفية
        stats = {s['label']: s['value'] for s in self.client.get('/books/').context['stats']}
        self.assertEqual((stats['كتاب'], stats['ملخص']), (2, 2))

    def test_grants_filter_by_subtype(self):
        s = self.make('grants', 'فرصة أ', subtype='scholarship')
        t = self.make('grants', 'فرصة ب', subtype='training')
        old = self.make('grants', 'منحة قديمة')                                # بلا نوع: تخمين
        self.assertEqual({p.pk for p in self.client.get('/grants/?type=scholarship').context['posts']}, {s.pk, old.pk})
        self.assertEqual({p.pk for p in self.client.get('/grants/?type=training').context['posts']}, {t.pk})

    def test_badge_on_card_only_when_subtype_set(self):
        self.make('books', 'ملخص كتاب', subtype='summary')
        self.make('books', 'كتاب بلا نوع')
        html = self.client.get('/books/').content.decode()
        self.assertEqual(html.count('class="kz-post-card__kind"'), 1)
        self.assertIn('ملخص', html)

    def test_subtype_mismatching_section_is_cleared_on_save(self):
        p = self.make('articles', 'مقال', subtype='book')
        p.refresh_from_db()
        self.assertEqual(p.subtype, '')
        ok = self.make('books', 'كتاب', subtype='book')
        ok.refresh_from_db()
        self.assertEqual(ok.subtype, 'book')

    def test_post_form_subtype_optional_and_validated(self):
        form = PostForm()
        self.assertIn('subtype', form.fields)
        self.assertFalse(form.fields['subtype'].required)
        data = {'title': 'ملخص', 'category': self.cats['books'].pk, 'content': '<p>x</p>', 'status': 'draft', 'link_delay': 5}
        self.assertTrue(PostForm(data).is_valid(), PostForm(data).errors)
        self.assertTrue(PostForm({**data, 'subtype': 'summary'}).is_valid())
        bad = PostForm({**data, 'subtype': 'scholarship'})        # منحة داخل قسم الكتب
        self.assertFalse(bad.is_valid())
        self.assertIn('subtype', bad.errors)

    def test_migration_infers_subtype_with_old_heuristics(self):
        mig = importlib.import_module('core.migrations.0011_fill_category_slugs_post_subtypes')
        infer = mig.infer_subtype
        self.assertEqual(infer('books', 'ملخص كتاب العادات', ''), 'summary')
        self.assertEqual(infer('books', 'كتاب الفكر', ''), 'book')
        self.assertEqual(infer('books', 'عنوان', 'تنمية, ملخص'), 'summary')
        self.assertEqual(infer('books', 'عنوان', 'كتاب'), 'book')
        self.assertEqual(infer('books', 'عنوان عادي', ''), '')
        self.assertEqual(infer('grants', 'منحة ستانفورد', ''), 'scholarship')
        self.assertEqual(infer('grants', 'دورة تدريب مجاني', ''), 'training')
        self.assertEqual(infer('grants', 'عنوان', 'تدريب'), 'training')
        self.assertEqual(infer('articles', 'ملخص كتاب منحة', ''), '')   # لا نوع فرعي لغير الكتب والمنح

    def test_migration_fills_existing_rows_and_slugs(self):
        mig = importlib.import_module('core.migrations.0011_fill_category_slugs_post_subtypes')
        a = self.make('books', 'ملخص كتاب'); b = self.make('grants', 'تدريب صيفي'); c = self.make('grants', 'عنوان عادي')
        d = self.make('articles', 'مقال منحة')
        Post.objects.filter(pk__in=[a.pk, b.pk, c.pk, d.pk]).update(subtype='')
        mig.fill_subtypes(django_apps, None)
        self.assertEqual([Post.objects.get(pk=x.pk).subtype for x in (a, b, c, d)], ['summary', 'training', '', ''])
        # الروابط: فئة بلا رابط تأخذ رابطاً فريداً حتى لو تصادم اسمها مع رابط موجود
        dup = Category.objects.create(name='برمجة', category_type='courses')
        clash = Category.objects.create(name='برمجة!', category_type='courses')      # slugify → «برمجة-» أو «برمجة»
        Category.objects.filter(pk=clash.pk).update(slug='')
        mig.fill_category_slugs(django_apps, None)
        clash.refresh_from_db()
        self.assertTrue(clash.slug)
        self.assertNotEqual(clash.slug, dup.slug)


@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class CategoryPageTests(SectionBase):
    def test_slug_autofilled_unique_and_url(self):
        c1 = Category.objects.create(name='برمجة وتطوير', category_type='courses')
        c2 = Category.objects.create(name='برمجة وتطوير', category_type='articles')
        self.assertEqual(c1.slug, 'برمجة-وتطوير')
        self.assertEqual(c2.slug, 'برمجة-وتطوير-2')
        self.assertEqual(c1.get_absolute_url(), reverse('category_posts', kwargs={'slug': c1.slug}))
        c1.save()
        self.assertEqual(c1.slug, 'برمجة-وتطوير')   # لا يتغير عند إعادة الحفظ
        self.assertTrue(Category.objects.create(name='!!!', category_type='books').slug)   # اسم بلا حروف صالحة

    def test_page_renders_with_section_skeleton_and_pagination(self):
        cat = Category.objects.create(name='لغات', category_type='courses', description='كورسات اللغات')
        for i in range(14):
            self.make('courses', f'لغة {i}', category=cat, views=i)
        self.make('courses', 'كورس آخر')
        self.make('courses', 'مسودة', category=cat, status=Post.Status.DRAFT)
        resp = self.client.get(cat.get_absolute_url())
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()
        self.assertEqual(html.count('<h1'), 1)
        self.assertEqual(resp.context['posts'].paginator.count, 14)       # المسودة وكورس الفئة الأخرى غير ظاهرين
        self.assertEqual(len(resp.context['posts']), 12)
        self.assertContains(resp, 'data-view-target')
        self.assertContains(resp, 'كورسات اللغات')
        self.assertEqual(resp.context['section'], 'courses')
        self.assertEqual(len(self.client.get(cat.get_absolute_url() + '?page=2').context['posts']), 2)
        self.assertEqual(self.client.get(cat.get_absolute_url() + '?sort=zzz').status_code, 200)
        self.assertEqual(self.client.get(cat.get_absolute_url() + '?sort=popular').context['posts'][0].title, 'لغة 13')

    def test_unknown_slug_is_404_and_empty_category_is_200(self):
        self.assertEqual(self.client.get('/category/لا-يوجد/').status_code, 404)
        empty = Category.objects.create(name='فارغة', category_type='books')
        resp = self.client.get(empty.get_absolute_url())
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'لا توجد منشورات في هذه الفئة بعد')

    def test_card_category_badge_links_to_category_page(self):
        post = self.make('articles', 'مقال')
        self.assertContains(self.client.get('/articles/'), f'href="{post.category.get_absolute_url()}"')

    def test_sitemap_lists_only_categories_with_live_posts(self):
        live = Category.objects.create(name='ظاهرة', category_type='articles')
        hidden = Category.objects.create(name='مخفية', category_type='articles')
        self.make('articles', 'ظاهر', category=live)
        self.make('articles', 'مسودة', category=hidden, status=Post.Status.DRAFT)
        xml = self.client.get('/sitemap.xml').content.decode()
        self.assertIn(live.get_absolute_url(), xml)
        self.assertNotIn(hidden.get_absolute_url(), xml)


@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class AuthorAndTagPageTests(SectionBase):
    def test_author_page(self):
        profile = self.author.profile
        profile.bio = 'كاتبة محتوى تعليمي'
        profile.save()
        for i in range(13):
            self.make('articles', f'مقال {i}')
        self.make('articles', 'مسودة', status=Post.Status.DRAFT)
        self.make('books', 'من كاتب آخر', author=self.other)
        url = reverse('author_posts', kwargs={'id': self.author.pk})
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()
        self.assertEqual(html.count('<h1'), 1)
        self.assertContains(resp, 'سارة أحمد')                # post.author_name: الاسم الكامل
        self.assertContains(resp, 'كاتبة محتوى تعليمي')
        self.assertContains(resp, 'kz-author__avatar--initial')
        self.assertEqual(resp.context['posts'].paginator.count, 13)
        self.assertEqual(len(self.client.get(url + '?page=2').context['posts']), 1)
        self.assertEqual(self.client.get(url + '?sort=zzz').status_code, 200)
        self.assertEqual(self.client.get(url + '?sort=popular').status_code, 200)

    def test_author_page_404_without_live_posts_or_user(self):
        self.make('articles', 'مسودة', status=Post.Status.DRAFT)
        self.make('articles', 'مجدول', publish_date=timezone.now() + timedelta(days=3))
        self.assertEqual(self.client.get(reverse('author_posts', kwargs={'id': self.author.pk})).status_code, 404)
        self.assertEqual(self.client.get(reverse('author_posts', kwargs={'id': self.other.pk})).status_code, 404)  # حساب بلا نشر
        self.assertEqual(self.client.get('/author/999999/').status_code, 404)
        self.assertEqual(self.client.get('/author/abc/').status_code, 404)
        gone = User.objects.create_user('gone', 'g@example.test', PASSWORD, is_active=False)
        self.make('articles', 'منشور', author=gone)
        self.assertEqual(self.client.get(reverse('author_posts', kwargs={'id': gone.pk})).status_code, 404)

    def test_author_name_not_leaked_for_deleted_author(self):
        post = self.make('articles', 'يتيم', author=self.other)
        self.other.delete()
        post.refresh_from_db()
        self.assertEqual(post.author_name, 'كاتب سابق')
        self.assertContains(self.client.get('/articles/'), 'يتيم')

    def test_tag_page(self):
        tag = Tag.objects.create(name='بايثون')
        post = self.make('articles', 'عن بايثون')
        post.tags.add(tag)
        self.make('articles', 'بلا وسم')
        resp = self.client.get(tag.get_absolute_url())
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([p.pk for p in resp.context['posts']], [post.pk])
        self.assertEqual(resp.content.decode().count('<h1'), 1)
        self.assertContains(resp, 'بايثون')
        self.assertEqual(self.client.get('/tag/غير-موجود/').status_code, 404)
        empty = Tag.objects.create(name='فارغ')
        self.assertContains(self.client.get(empty.get_absolute_url()), 'لا توجد منشورات بهذا الوسم حالياً')


@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class AdSlotPlacementTests(SectionBase):
    def enable_ad(self):
        SiteSettings.objects.all().delete()
        SiteSettings.objects.create(ads_enabled=True)
        placement = AdPlacement.objects.get(code='list_between')
        now = timezone.now()
        Advertisement.objects.bulk_create([Advertisement(
            title='إعلان', placement=placement, ad_type='text', text_content='نص', link='https://example.com',
            start_date=now - timedelta(days=1), end_date=now + timedelta(days=5), active=True)])
        cache.clear()

    def test_slot_after_sixth_card_full_width(self):
        self.enable_ad()
        for i in range(8):
            self.make('articles', f'م{i}')
        html = self.client.get('/articles/').content.decode()
        self.assertEqual(html.count('data-slot="list_between"'), 1)
        before = html[:html.index('data-slot="list_between"')]
        self.assertEqual(before.count('class="kz-card kz-card-hover kz-post-card"'), 6)
        self.assertRegex(html, r'<div class="col-span-full[^"]*"><aside class="kz-ad-slot" data-slot="list_between"')
        self.assertIn('data-ad-id=', html)

    def test_no_slot_without_a_seventh_card_or_when_ads_disabled(self):
        self.enable_ad()
        for i in range(6):
            self.make('courses', f'م{i}')
        self.assertNotContains(self.client.get('/courses/'), 'data-slot="list_between"')
        for i in range(6, 9):
            self.make('courses', f'م{i}')
        SiteSettings.objects.update(ads_enabled=False)
        cache.clear()
        self.assertNotContains(self.client.get('/courses/'), 'data-slot="list_between"')


@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class SectionQueryCountTests(SectionBase):
    def queries(self, url):
        with CaptureQueriesContext(connection) as ctx:
            resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200, url)
        return len(ctx.captured_queries)

    def test_no_per_card_query_growth(self):
        self.populate(2)
        cat = self.cats['courses']
        tag = Tag.objects.first()
        urls = ['/courses/', '/articles/', '/grants/', '/books/', '/articles/?sort=commented', '/grants/?type=training',
                '/books/?type=summary', cat.get_absolute_url(), f'/author/{self.author.pk}/', tag.get_absolute_url()]
        for url in urls:  # تسخين
            self.client.get(url)
        before = {url: self.queries(url) for url in urls}
        self.populate(10, start=2)
        for url in urls:
            with self.subTest(url=url):
                after = self.queries(url)
                self.assertLessEqual(after, before[url], f'{url}: {before[url]} -> {after}')
