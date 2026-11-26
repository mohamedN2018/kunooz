"""اختبارات المرحلة 0b: صحة البيانات والأداء (N+1، الكاش، الفهارس، المصغرات، عدّاد المشاهدات، التنظيف...)."""
import io
import shutil
import tempfile
from datetime import datetime, timedelta
from unittest import mock

from django.contrib import admin
from django.contrib.auth.models import User
from django.contrib.sessions.models import Session
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from PIL import Image

from advertisements.models import AdDailyStat, Advertisement, AdPlacement
from analytics.models import Country, PageView, RealTimeVisitor, SiteAnalytics, VisitorSession
from core.context_processors import heroSections, site_settings
from core.models import Category, Comment, Post, SiteSettings, SystemLog, Tag, heroSection

PASSWORD = 'Pass-12345!'
BROWSER_UA = 'Mozilla/5.0 (Windows NT 10.0) Chrome/120'


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('b_admin', 'badmin@example.test', PASSWORD)
        cls.author = User.objects.create_user('b_author', 'bauthor@example.test', PASSWORD)
        cls.cats = {t: Category.objects.create(name=l, category_type=t) for t, l in Category.CATEGORY_TYPES}

    def setUp(self):
        cache.clear()

    def make_post(self, kind='articles', title='منشور', author=None, **extra):
        extra.setdefault('status', Post.Status.PUBLISHED)
        return Post.objects.create(title=title, category=self.cats[kind], author=author or self.author,
                                   content='<p>نص</p>', **extra)


# ---------------------------------------------------------------- 4) N+1 + العدّادات
@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class ListQueryCountTests(Base):
    """عدد الاستعلامات في صفحات القوائم لا يزيد مع عدد المنشورات (كان استعلام لكل بطاقة)."""

    def populate(self, n, start=0):
        authors = [self.author, self.admin]
        tag_pool = [Tag.objects.get_or_create(name=f'وسم{i}')[0] for i in range(3)]
        for i in range(start, start + n):
            for kind in ('articles', 'courses', 'books', 'grants'):
                post = self.make_post(kind, f'{kind}-{i}', author=authors[i % 2])
                post.tags.add(*tag_pool[: (i % 3) + 1])
                Comment.objects.create(post=post, name='ن', email='a@b.test', content='x', is_approved=True)
                Comment.objects.create(post=post, name='ن', email='a@b.test', content='y', is_approved=True)
                Comment.objects.create(post=post, name='ن', email='a@b.test', content='معلّق', is_approved=False)

    def queries(self, url):
        with CaptureQueriesContext(connection) as ctx:
            resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200, url)
        return len(ctx.captured_queries)

    def test_query_count_is_constant_per_page(self):
        self.populate(2)
        tag = Tag.objects.first()
        urls = ['/articles/', '/courses/', '/books/', '/grants/', '/', '/search/?q=articles',
                f'/tag/{tag.slug}/', '/articles/?sort=commented', '/feed/']
        for url in urls:  # تسخين (جلسة/كاش/تحميل أول مرة)
            self.client.get(url)
        before = {url: self.queries(url) for url in urls}
        self.populate(10, start=2)  # 12 منشوراً لكل قسم
        for url in urls:
            with self.subTest(url=url):
                after = self.queries(url)
                self.assertLessEqual(after, before[url], f'{url}: {before[url]} -> {after} (يزيد مع عدد المنشورات)')

    def test_articles_page_has_12_posts_and_bounded_queries(self):
        self.populate(12)
        self.client.get('/articles/')
        with CaptureQueriesContext(connection) as ctx:
            resp = self.client.get('/articles/')
        self.assertEqual(len(resp.context['posts']), 12)
        self.assertLessEqual(len(ctx.captured_queries), 20)

    def test_card_attributes_need_no_extra_queries(self):
        self.populate(3)
        resp = self.client.get('/articles/')
        with CaptureQueriesContext(connection) as ctx:
            for post in resp.context['posts']:
                post.category.name
                post.author.profile
                list(post.tags.all())
                post.comments.count()       # القوالب الحالية: approved فقط بلا استعلام
                post.comments_total
                post.approved_comments_count
        self.assertEqual(len(ctx.captured_queries), 0)

    def test_comment_counts_are_approved_only(self):
        post = self.make_post()
        Comment.objects.create(post=post, name='ن', email='a@b.test', content='x', is_approved=True)
        Comment.objects.create(post=post, name='ن', email='a@b.test', content='y', is_approved=False)
        # fallback: بدون تجميع => استعلام واحد، ويعدّ المعتمدة فقط
        self.assertEqual(Post.objects.get(pk=post.pk).comments_total, 1)
        listed = Post.objects.with_card_data().get(pk=post.pk)
        self.assertEqual(listed.approved_comments_count, 1)
        self.assertEqual(listed.comments_total, 1)
        self.assertEqual(listed.comments.count(), 1)  # القوالب القديمة
        self.assertEqual(Post.objects.with_card_data(legacy_comments=False).get(pk=post.pk).approved_comments_count, 1)

    def test_sort_by_commented_counts_only_approved(self):
        a = self.make_post(title='قليل')
        b = self.make_post(title='كثير')
        for _ in range(3):
            Comment.objects.create(post=a, name='ن', email='a@b.test', content='x', is_approved=False)
        Comment.objects.create(post=b, name='ن', email='a@b.test', content='x', is_approved=True)
        titles = [p.title for p in self.client.get('/articles/?sort=commented').context['posts']]
        self.assertEqual(titles[0], 'كثير')

    def test_category_and_totals_exclude_unlive_posts_and_unapproved_comments(self):
        live = self.make_post(title='ظاهر')
        self.make_post(title='مسودة', status=Post.Status.DRAFT)
        self.make_post(title='مجدول', publish_date=timezone.now() + timedelta(days=2))
        self.make_post(title='خاص', status=Post.Status.PRIVATE)
        draft = self.make_post(title='مسودة2', status=Post.Status.DRAFT)
        Comment.objects.create(post=live, name='ن', email='a@b.test', content='x', is_approved=True)
        Comment.objects.create(post=live, name='ن', email='a@b.test', content='x', is_approved=False)
        Comment.objects.create(post=draft, name='ن', email='a@b.test', content='x', is_approved=True)
        resp = self.client.get('/articles/')
        cat = resp.context['available_categories'][0]
        self.assertEqual(cat.post_count, 1)
        self.assertEqual(resp.context['total_comments'], 1)
        self.assertEqual(resp.context['total_authors'], 1)
        self.assertEqual(self.client.get('/courses/').context['categories'][0].post_count, 0)


# ---------------------------------------------------------------- 13) البحث بالقسم بدون كلمة
@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class CategoryBrowseTests(Base):
    def test_category_only_search_lists_that_section(self):
        self.make_post('articles', 'مقال')
        self.make_post('courses', 'كورس')
        self.make_post('articles', 'مسودة مقال', status=Post.Status.DRAFT)
        resp = self.client.get('/search/?category=articles')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([p.title for p in resp.context['results']], ['مقال'])
        self.assertEqual(resp.context['search_stats']['total'], 1)
        # رابط الفئة نفسه يعمل: صفحة الفئة /category/<slug>/ تعرض منشوراتها الظاهرة فقط
        resp = self.client.get(self.cats['courses'].get_absolute_url())
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([p.title for p in resp.context['posts']], ['كورس'])

    def test_empty_search_without_category_still_empty(self):
        self.make_post('articles', 'مقال')
        resp = self.client.get('/search/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['search_stats']['total'], 0)

    def test_query_plus_category_still_filters_both(self):
        self.make_post('articles', 'بايثون مقال')
        self.make_post('courses', 'بايثون كورس')
        resp = self.client.get('/search/?q=بايثون&category=courses')
        self.assertEqual([p.title for p in resp.context['results']], ['بايثون كورس'])


# ---------------------------------------------------------------- 5) كاش معالجات السياق
@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class ContextProcessorCacheTests(Base):
    def test_site_settings_cached_and_invalidated_on_save_and_delete(self):
        site = SiteSettings.objects.create(site_name='الأول')
        self.assertEqual(site_settings(None)['url_media'].site_name, 'الأول')
        with self.assertNumQueries(0):
            self.assertEqual(site_settings(None)['url_media'].site_name, 'الأول')
        site.site_name = 'الثاني'
        site.save()
        self.assertEqual(site_settings(None)['url_media'].site_name, 'الثاني')
        site.delete()
        self.assertIsNone(site_settings(None)['url_media'])
        with self.assertNumQueries(0):  # غياب السجل يُخزَّن أيضاً (لا استعلام في كل طلب)
            site_settings(None)

    def test_hero_cached_and_invalidated_on_save_and_delete(self):
        hero = heroSection.objects.create(title='عنوان')
        self.assertEqual(heroSections(None)['hero_sections'].title, 'عنوان')
        with self.assertNumQueries(0):
            heroSections(None)
        hero.title = 'عنوان جديد'
        hero.save()
        self.assertEqual(heroSections(None)['hero_sections'].title, 'عنوان جديد')
        hero.delete()
        ctx = heroSections(None)
        self.assertIsNone(ctx['hero_sections'])
        self.assertFalse(ctx['hero_bg_available'])

    def test_pages_do_not_query_settings_on_every_render(self):
        SiteSettings.objects.create(site_name='موقع')
        heroSection.objects.create(title='هيرو')
        self.client.get('/about/')  # يملأ الكاش
        with CaptureQueriesContext(connection) as ctx:
            self.client.get('/about/')
        sql = ' '.join(q['sql'] for q in ctx.captured_queries)
        self.assertNotIn('core_herosection', sql)


# ---------------------------------------------------------------- 6) الفهارس
class IndexTests(TestCase):
    def test_declared_indexes_exist_in_db(self):
        with connection.cursor() as cursor:
            names = {i for t in ('core_post', 'analytics_pageview', 'analytics_visitorsession')
                     for i in connection.introspection.get_constraints(cursor, t)}
        for expected in ('post_status_pubdate_idx', 'post_views_desc_idx', 'pageview_timestamp_idx',
                         'vsession_end_time_idx'):
            self.assertIn(expected, names)

    def test_no_pending_model_changes(self):
        # يضمن أن كل تغيير في النماذج له migration (يفشل إن نُسي makemigrations)
        call_command('makemigrations', 'core', 'analytics', 'advertisements', check=True, dry_run=True, verbosity=0)


# ---------------------------------------------------------------- 7) المصغرات
def png_upload(name, size, color):
    buf = io.BytesIO()
    Image.new('RGB', size, color).save(buf, 'PNG')
    return SimpleUploadedFile(name, buf.getvalue(), content_type='image/png')


@override_settings(ALLOWED_HOSTS=['testserver'])
class ThumbnailTests(Base):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        override = self.settings(MEDIA_ROOT=self.tmp)
        override.enable()
        self.addCleanup(override.disable)

    def thumb_size(self, post):
        with Image.open(post.thumbnail.path) as img:
            return img.size

    def test_thumbnail_created_then_regenerated_when_image_changes(self):
        post = self.make_post(featured_image=png_upload('a.png', (800, 600), 'red'))
        post.refresh_from_db()
        self.assertTrue(post.thumbnail.name.startswith('posts/thumbnails/'))
        self.assertEqual(self.thumb_size(post), (400, 300))
        old_thumb = post.thumbnail.path

        post = Post.objects.get(pk=post.pk)
        post.featured_image = png_upload('b.png', (300, 900), 'blue')
        post.save()
        post.refresh_from_db()
        self.assertEqual(self.thumb_size(post), (100, 300))  # مصغرة الصورة الجديدة (كانت تبقى القديمة)
        self.assertNotEqual(post.thumbnail.path, old_thumb)
        self.assertFalse(__import__('os').path.exists(old_thumb))  # القديمة حُذفت

    def test_unrelated_save_does_not_regenerate(self):
        post = self.make_post(featured_image=png_upload('a.png', (800, 600), 'red'))
        post = Post.objects.get(pk=post.pk)
        with mock.patch.object(Post, 'create_thumbnail') as m:
            post.title = 'عنوان جديد'
            post.save()
        m.assert_not_called()

    def test_clearing_image_clears_thumbnail(self):
        post = self.make_post(featured_image=png_upload('a.png', (800, 600), 'red'))
        post = Post.objects.get(pk=post.pk)
        post.featured_image = ''
        post.save()
        post.refresh_from_db()
        self.assertFalse(post.thumbnail)

    def test_legacy_image_field_also_gets_thumbnail(self):
        post = self.make_post(image=png_upload('old.png', (800, 600), 'green'))
        post.refresh_from_db()
        self.assertTrue(post.thumbnail)

    def test_thumbnail_name_replaces_only_the_folder(self):
        name = Post._thumbnail_name_for('posts/featured/2025/01/featured-photo.png')
        self.assertEqual(name, 'posts/thumbnails/2025/01/featured-photo.png')
        self.assertEqual(Post._thumbnail_name_for('posts\\featured\\2025\\x.png'), 'posts/thumbnails/2025/x.png')
        self.assertEqual(Post._thumbnail_name_for('somewhere/featured/x.png'), 'posts/thumbnails/x.png')


# ---------------------------------------------------------------- 8) عدّاد المشاهدات
@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class ViewCounterTests(Base):
    def setUp(self):
        super().setUp()
        self.post = self.make_post()

    def views(self):
        return Post.objects.get(pk=self.post.pk).views

    def get(self, ua=BROWSER_UA, ip='10.0.0.1', **extra):
        return self.client.get(self.post.get_absolute_url(), HTTP_USER_AGENT=ua, REMOTE_ADDR=ip, **extra)

    def test_same_visitor_counted_once_per_window(self):
        for _ in range(3):
            self.get()
        self.assertEqual(self.views(), 1)

    def test_different_visitors_counted_separately(self):
        self.get(ip='10.0.0.1')
        self.get(ip='10.0.0.2')
        # نفس الـ IP بمتصفح آخر لا يُحسب (User-Agent يتحكم فيه الزائر فكان تدويره يضخّم العدّاد)
        self.get(ip='10.0.0.1', ua='Mozilla/5.0 Firefox/120')
        self.assertEqual(self.views(), 2)

    def test_counted_again_after_window_expires(self):
        self.get()
        cache.clear()  # يحاكي انتهاء مفتاح الـ 12 ساعة
        self.get()
        self.assertEqual(self.views(), 2)

    def test_bots_and_tools_not_counted(self):
        for ua in ['Googlebot/2.1', 'curl/8.4.0', 'python-requests/2.31', 'Mozilla/5.0 HeadlessChrome/120', '']:
            self.get(ua=ua)
        self.assertEqual(self.views(), 0)

    def test_prefetch_not_counted(self):
        self.get(HTTP_SEC_PURPOSE='prefetch')
        self.get(HTTP_SEC_PURPOSE='prefetch;prerender', ip='10.0.0.3')
        self.get(HTTP_PURPOSE='prefetch', ip='10.0.0.4')
        self.assertEqual(self.views(), 0)
        self.get(ip='10.0.0.5')  # الزيارة الفعلية بعدها تُحتسب
        self.assertEqual(self.views(), 1)

    def test_staff_and_author_not_counted(self):
        self.client.force_login(self.admin)
        self.get()
        self.client.force_login(self.author)
        self.get(ip='10.0.0.9')
        self.assertEqual(self.views(), 0)
        self.client.logout()
        other = User.objects.create_user('b_reader', 'r@example.test', PASSWORD)
        self.client.force_login(other)
        self.get(ip='10.0.0.10')
        self.assertEqual(self.views(), 1)

    def test_rendered_page_shows_current_count_in_context(self):
        resp = self.get()
        self.assertEqual(resp.context['post'].views, 1)

    def test_head_requests_not_counted(self):
        self.client.head(self.post.get_absolute_url(), HTTP_USER_AGENT=BROWSER_UA)
        self.assertEqual(self.views(), 0)


# ---------------------------------------------------------------- 3) لوحة الإدارة: "اليوم" والمحرر
@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class AdminDashboardTests(Base):
    def mk_view(self, when):
        session = VisitorSession.objects.create(ip_address='1.2.3.0', user_agent='UA', device_type='desktop',
                                                browser='Chrome', os='Windows', landing_page='http://t/')
        pv = PageView.objects.create(session=session, url='http://t/', title='t', time_spent=timedelta(0))
        PageView.objects.filter(pk=pv.pk).update(timestamp=when)

    def test_views_today_is_real_pageviews_of_cairo_today(self):
        local_midnight = timezone.make_aware(datetime.combine(timezone.localdate(), datetime.min.time()))
        self.mk_view(local_midnight + timedelta(minutes=30))   # 00:30 بتوقيت القاهرة (اليوم السابق بتوقيت UTC)
        self.mk_view(local_midnight - timedelta(minutes=30))   # 23:30 أمس
        post = self.make_post()
        Post.objects.filter(pk=post.pk).update(views=7)
        self.client.force_login(self.admin)
        resp = self.client.get('/control/dashboard/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['views_today'], 1)
        self.assertEqual(resp.context['views_of_posts_published_today'], 7)

    def test_average_views_per_day_uses_first_post_not_fixed_date(self):
        post = self.make_post()
        Post.objects.filter(pk=post.pk).update(views=100)
        self.client.force_login(self.admin)
        resp = self.client.get('/control/dashboard/')
        # أول منشور أُنشئ اليوم => عمر الموقع 1 يوم: المتوسط = 100 (وليس 100/700 كما مع 2024-01-01)
        self.assertEqual(resp.context['average_views_per_day'], 100.0)

    def test_editor_sees_only_own_published_and_approved_counts(self):
        editor = User.objects.create_user('b_editor', 'e@example.test', PASSWORD)
        editor.profile.is_content_editor = True
        editor.profile.save()
        mine = self.make_post(title='لي', author=editor)
        for i in range(4):
            self.make_post(title=f'لغيري{i}')
        Comment.objects.create(post=mine, name='ن', email='a@b.test', content='x', is_approved=True)
        Comment.objects.create(post=Post.objects.exclude(pk=mine.pk).first(), name='ن', email='a@b.test',
                               content='x', is_approved=True)
        self.client.force_login(editor)
        ctx = self.client.get('/control/dashboard/').context
        self.assertEqual(ctx['total_posts'], 1)
        self.assertEqual(ctx['published_posts'], 1)
        self.assertEqual(ctx['published_percentage'], 100.0)
        self.assertEqual(ctx['approved_comments'], 1)
        self.assertEqual(ctx['approved_comments_percentage'], 100.0)


# ---------------------------------------------------------------- 13) المشرف: النشر + format_html
@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class AdminActionsTests(Base):
    def test_make_published_keeps_scheduled_date_and_fills_missing(self):
        future = timezone.now() + timedelta(days=5)
        scheduled = self.make_post(title='مجدول', status=Post.Status.DRAFT, publish_date=future)
        undated = self.make_post(title='بلا تاريخ', status=Post.Status.DRAFT)
        Post.objects.filter(pk=undated.pk).update(publish_date=None)
        self.client.force_login(self.admin)
        resp = self.client.post('/admin/core/post/', {
            'action': 'make_published', '_selected_action': [scheduled.pk, undated.pk]}, follow=True)
        self.assertEqual(resp.status_code, 200)
        scheduled.refresh_from_db()
        undated.refresh_from_db()
        self.assertEqual(scheduled.status, Post.Status.PUBLISHED)
        self.assertEqual(scheduled.publish_date, future)       # لم يُستبدل بالآن
        self.assertTrue(scheduled.is_scheduled)
        self.assertEqual(undated.status, Post.Status.PUBLISHED)
        self.assertIsNotNone(undated.publish_date)

    def test_category_icon_is_escaped(self):
        cat = Category.objects.create(name='خطر', category_type='articles', icon='x"><script>alert(1)</script>')
        html = str(admin.site._registry[Category].get_icon(cat))
        self.assertNotIn('<script>', html)
        self.assertIn('&lt;script&gt;', html)

    def test_image_previews_use_escaped_format_html(self):
        post = self.make_post()
        model_admin = admin.site._registry[Post]
        self.assertEqual(str(model_admin.get_featured_image_preview(post)), 'لا توجد صورة رئيسية')
        post.featured_image.name = 'posts/featured/a"b.png'
        html = str(model_admin.get_featured_image_preview(post))
        self.assertIn('<img src="', html)
        self.assertNotIn('a"b', html)


# ---------------------------------------------------------------- 10) cleanup_data
class CleanupCommandTests(TestCase):
    def setUp(self):
        cache.clear()
        now = timezone.now()
        self.old = now - timedelta(days=200)
        self.country = Country.objects.create(name='مصر', code='EG', visits=50)
        SiteAnalytics.objects.create(date=timezone.localdate() - timedelta(days=300), page_views=999)

        def session(when):
            s = VisitorSession.objects.create(ip_address='1.2.3.0', user_agent='UA', device_type='desktop',
                                              browser='Chrome', os='Windows', landing_page='http://t/',
                                              country=self.country)
            VisitorSession.objects.filter(pk=s.pk).update(start_time=when, last_seen=when)
            for _ in range(2):
                pv = PageView.objects.create(session=s, url='http://t/', title='t', time_spent=timedelta(0))
                PageView.objects.filter(pk=pv.pk).update(timestamp=when)
            rt = RealTimeVisitor.objects.create(session=s, current_page='http://t/')
            RealTimeVisitor.objects.filter(pk=rt.pk).update(last_activity=when)
            return s

        self.old_session, self.new_session = session(self.old), session(now)
        placement = AdPlacement.objects.first()
        ad = Advertisement.objects.create(title='إعلان', placement=placement, ad_type='text', link='https://a.test/',
                                          start_date=now, end_date=now + timedelta(days=5))
        AdDailyStat.objects.create(ad=ad, date=timezone.localdate() - timedelta(days=500), impressions=5)
        AdDailyStat.objects.create(ad=ad, date=timezone.localdate(), impressions=3)
        for when in (now - timedelta(days=100), now):
            log = SystemLog.objects.create(message='x')
            SystemLog.objects.filter(pk=log.pk).update(created_at=when)
        expired = Session.objects.create(session_key='old', session_data='x', expire_date=now - timedelta(days=1))
        Session.objects.create(session_key='live', session_data='x', expire_date=now + timedelta(days=1))
        self.expired = expired

    def run_cmd(self, *args):
        out = io.StringIO()
        call_command('cleanup_data', *args, stdout=out)
        return out.getvalue()

    def test_dry_run_reports_but_deletes_nothing(self):
        out = self.run_cmd('--dry-run')
        self.assertIn('[تجريبي]', out)
        self.assertEqual(PageView.objects.count(), 4)
        self.assertEqual(VisitorSession.objects.count(), 2)
        self.assertEqual(RealTimeVisitor.objects.count(), 2)
        self.assertEqual(AdDailyStat.objects.count(), 2)
        self.assertEqual(SystemLog.objects.count(), 2)
        self.assertEqual(Session.objects.count(), 2)

    def test_deletes_old_rows_keeps_recent_and_aggregates(self):
        self.run_cmd('--batch-size', '1')  # دفعات صغيرة لاختبار الحلقة
        self.assertEqual(list(VisitorSession.objects.values_list('pk', flat=True)), [self.new_session.pk])
        self.assertEqual(PageView.objects.count(), 2)
        self.assertEqual(RealTimeVisitor.objects.count(), 1)
        self.assertEqual(AdDailyStat.objects.count(), 1)
        self.assertEqual(SystemLog.objects.count(), 1)   # 100 يوماً > 90 الافتراضي
        self.assertEqual(list(Session.objects.values_list('session_key', flat=True)), ['live'])
        # التجميعات لا تُمس
        self.assertEqual(Country.objects.get(pk=self.country.pk).visits, 50)
        self.assertEqual(SiteAnalytics.objects.get().page_views, 999)

    def test_options_zero_skips_and_custom_days(self):
        self.run_cmd('--analytics-days', '0', '--ads-stat-days', '0', '--system-log-days', '0')
        self.assertEqual(PageView.objects.count(), 4)
        self.assertEqual(AdDailyStat.objects.count(), 2)
        self.assertEqual(SystemLog.objects.count(), 2)
        self.run_cmd('--analytics-days', '1000', '--ads-stat-days', '1000', '--system-log-days', '50')
        self.assertEqual(PageView.objects.count(), 4)       # لا شيء أقدم من 1000 يوم
        self.assertEqual(SystemLog.objects.count(), 1)      # أقدم من 50 يوماً حُذف


# ---------------------------------------------------------------- صفحات اللوحات بعد إضافة with_card_data
@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class DashboardSmokeTests(Base):
    """كل صفحات القوائم/اللوحات تعمل بعد تعديل استعلاماتها (select_related/prefetch/annotate + الشرائح)."""

    def setUp(self):
        super().setUp()
        tag = Tag.objects.create(name='وسم')
        for i in range(3):
            post = self.make_post('articles', f'م{i}', author=self.admin if i else self.author)
            post.tags.add(tag)
            Comment.objects.create(post=post, name='ن', email='a@b.test', content='x', is_approved=bool(i % 2))
        self.make_post('articles', 'للمراجعة', status=Post.Status.REVIEW)
        self.post = Post.objects.filter(status=Post.Status.PUBLISHED).first()

    def test_pages_render_for_each_role(self):
        cases = {
            'admin': ['/dashboard/', '/my-posts/', '/profile/', '/content/dashboard/', '/staff/dashboard/',
                      '/staff/posts/', '/staff/review/', '/control/dashboard/', '/control/comments/'],
            'author': ['/dashboard/', '/my-posts/', '/profile/'],
        }
        for role, urls in cases.items():
            self.client.force_login(self.admin if role == 'admin' else self.author)
            for url in urls:
                with self.subTest(role=role, url=url):
                    self.assertEqual(self.client.get(url).status_code, 200)

    def test_post_detail_with_similar_posts_and_comment_form(self):
        resp = self.client.get(self.post.get_absolute_url(), HTTP_USER_AGENT=BROWSER_UA)
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(len(resp.context['similar_posts']) >= 1)
        for similar in resp.context['similar_posts']:
            self.assertTrue(hasattr(similar, 'approved_comments_count'))

    def test_retained_ad_routes_still_resolve_and_dead_views_removed(self):
        from django.urls import reverse
        from advertisements import views as ad_views
        names = {
            'render': {'code': 'x'}, 'record_impression': {'ad_id': 1}, 'record_click': {'ad_id': 1},
            'dashboard': {}, 'analytics': {}, 'create': {}, 'create_with_targeting': {}, 'edit': {'pk': 1},
            'preview': {'pk': 1}, 'placements': {}, 'edit_placement': {'pk': 1}, 'toggle_status': {'pk': 1},
            'delete': {'pk': 1}, 'delete_placement': {'pk': 1}, 'bulk_actions': {}, 'ads_report': {},
            'ad_csv': {'pk': 1}, 'export_analytics': {}, 'json_feed': {}, 'json_feed_filtered': {'placement_code': 'x'},
        }
        for name, kwargs in names.items():
            with self.subTest(name=name):
                self.assertTrue(reverse(f'advertisements:{name}', kwargs=kwargs))
        for dead in ('ad_dashboard', 'analytics_dashboard', 'create_ad', 'edit_ad', 'preview_ad',
                     'manage_placements', 'edit_placement', 'create_ad_with_targeting'):
            self.assertFalse(hasattr(ad_views, dead), dead)
