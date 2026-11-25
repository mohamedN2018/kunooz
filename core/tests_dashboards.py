"""اختبارات لوحات التحكم/الطاقم/التحليلات/الإعلانات (إعادة تصميم الواجهة): الصلاحيات، العرض، نقاط الإجراءات، والعقود."""
import json
import re
from datetime import timedelta
from pathlib import Path

from django.contrib.auth.models import User
from django.core.cache import cache
from django.template.loader import render_to_string
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from advertisements.models import AdDailyStat, Advertisement, AdPlacement
from analytics.models import Country, PageView, VisitorSession
from core.models import Category, Comment, Post, SiteSettings, SystemLog

PASSWORD = 'Pass-12345!'
AJAX = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}
TEMPLATES = Path(__file__).resolve().parent.parent / 'templates'

STAFF_URLS = ['staff_dashboard', 'staff_manage_posts', 'review_queue', 'control_comments', 'content_dashboard',
              'analytics_dashboard', 'visitors_log', 'legacy_analytics_dashboard', 'country_analytics',
              'time_analytics', 'page_analytics', 'device_analytics', 'realtime_analytics', 'advertisements:ads_report']
SUPERUSER_URLS = ['control_dashboard', 'control_settings', 'control_users', 'control_logs']


@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class DashBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('d_admin', 'dadmin@example.test', PASSWORD)
        cls.staff = User.objects.create_user('d_staff', 'dstaff@example.test', PASSWORD, is_staff=True)
        cls.editor = User.objects.create_user('d_editor', 'deditor@example.test', PASSWORD)
        cls.editor.profile.is_content_editor = True
        cls.editor.profile.save()
        cls.user = User.objects.create_user('d_user', 'duser@example.test', PASSWORD)
        cls.cats = {t: Category.objects.create(name=l, category_type=t) for t, l in Category.CATEGORY_TYPES}

    def setUp(self):
        cache.clear()

    def post(self, status=Post.Status.PUBLISHED, title='منشور تجريبي', **extra):
        return Post.objects.create(title=title, category=self.cats['articles'], author=self.editor,
                                   content='<p>نص</p>', status=status, **extra)

    def comment(self, approved=False, post=None):
        return Comment.objects.create(post=post or self.post(), name='زائر', email='v@example.test', content='تعليق', is_approved=approved)

    def login(self, user):
        self.client.force_login(user)

    def session(self, **kw):
        data = dict(ip_address='198.51.100.7', user_agent='Mozilla/5.0', device_type='mobile', browser='Chrome', os='Android',
                    landing_page='https://testserver/articles/', entry_source='search', visitor_id=None)
        data.update(kw)
        return VisitorSession.objects.create(**data)


# ====================================================================== الصلاحيات والعرض
class AccessTests(DashBase):
    def test_anonymous_is_redirected_everywhere(self):
        for name in STAFF_URLS + SUPERUSER_URLS:
            with self.subTest(name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 302)

    def test_plain_user_is_blocked(self):
        self.login(self.user)
        for name in STAFF_URLS + SUPERUSER_URLS:
            with self.subTest(name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 302)

    def test_editor_gets_content_dashboards_only(self):
        self.login(self.editor)
        for name in ('content_dashboard', 'control_dashboard'):
            with self.subTest(name):
                r = self.client.get(reverse(name))
                self.assertEqual(r.status_code, 200)
                self.assertTemplateUsed(r, 'content_dashboard.html')
        for name in ('staff_manage_posts', 'review_queue', 'control_comments', 'control_settings', 'analytics_dashboard'):
            with self.subTest(name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 302)

    def test_staff_sees_staff_pages_but_not_superuser_ones(self):
        self.login(self.staff)
        for name in STAFF_URLS:
            with self.subTest(name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)
        r = self.client.get(reverse('control_dashboard'))
        self.assertTemplateUsed(r, 'staff_dashboard.html')
        for name in ('control_settings', 'control_users', 'control_logs'):
            with self.subTest(name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 302)

    def test_superuser_sees_everything_with_data(self):
        self.post()
        self.post(status=Post.Status.REVIEW, title='للمراجعة')
        self.comment()
        SystemLog.objects.create(log_type='error', message='خطأ تجريبي')
        self.login(self.admin)
        for name in STAFF_URLS + SUPERUSER_URLS:
            with self.subTest(name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)
        r = self.client.get(reverse('control_dashboard'))
        self.assertTemplateUsed(r, 'admin_dashboard.html')
        self.assertContains(r, 'data-ajax-post')

    def test_dashboards_use_app_layout_and_single_h1(self):
        self.login(self.admin)
        for name in SUPERUSER_URLS + STAFF_URLS:
            with self.subTest(name):
                r = self.client.get(reverse(name))
                self.assertTemplateUsed(r, 'layouts/app.html')
                self.assertEqual(r.content.decode().count('<h1'), 1)
                self.assertContains(r, 'noindex')

    def test_users_page_links_to_django_admin_in_arabic(self):
        self.login(self.admin)
        r = self.client.get(reverse('control_users'))
        self.assertContains(r, reverse('admin:auth_user_change', args=[self.user.pk]))
        body = r.content.decode()
        self.assertNotIn('>Super Admin<', body)
        self.assertNotIn('/admin/auth/user/', body.replace(reverse('admin:auth_user_changelist'), ''))
        self.assertContains(r, 'مشرف عام')


# ====================================================================== التعليقات
class CommentActionTests(DashBase):
    def test_ajax_approve_and_reject(self):
        c1, c2 = self.comment(), self.comment()
        self.login(self.staff)
        r = self.client.post(reverse('control_comment_approve', args=[c1.pk]), **AJAX)
        self.assertEqual(r.json()['success'], True)
        c1.refresh_from_db()
        self.assertTrue(c1.is_approved)
        r = self.client.post(reverse('control_comment_reject', args=[c2.pk]), **AJAX)
        self.assertEqual(r.json()['success'], True)
        self.assertFalse(Comment.objects.filter(pk=c2.pk).exists())

    def test_get_does_not_change_anything(self):
        c = self.comment()
        self.login(self.staff)
        r = self.client.get(reverse('control_comment_approve', args=[c.pk]))
        self.assertFalse(r.json()['success'])
        c.refresh_from_db()
        self.assertFalse(c.is_approved)

    def test_anonymous_cannot_moderate(self):
        c = self.comment()
        self.assertEqual(self.client.post(reverse('control_comment_approve', args=[c.pk]), **AJAX).status_code, 302)
        c.refresh_from_db()
        self.assertFalse(c.is_approved)

    def test_bulk_endpoints(self):
        ids = [self.comment().pk for _ in range(3)]
        self.login(self.staff)
        self.client.post(reverse('control_comments_bulk_approve'), {'comment_ids': ids[:2]})
        self.assertEqual(Comment.objects.filter(is_approved=True).count(), 2)
        self.client.post(reverse('control_comments_bulk_delete'), {'comment_ids': ids[1:]})
        self.assertEqual(Comment.objects.count(), 1)
        r = self.client.post(reverse('control_comments_bulk_delete'), {}, follow=True)
        self.assertContains(r, 'لم يتم تحديد أي تعليق')

    def test_manage_comments_markup(self):
        c = self.comment()
        self.login(self.staff)
        r = self.client.get(reverse('control_comments'))
        self.assertContains(r, 'data-select-all')
        self.assertContains(r, 'data-select-item')
        self.assertContains(r, 'name="comment_ids"')
        self.assertContains(r, reverse('control_comments_bulk_approve'))
        self.assertContains(r, 'data-confirm=')
        self.assertContains(r, reverse('control_comment_reject', args=[c.pk]))
        self.assertNotIn('onsubmit=', r.content.decode())

    def test_dashboard_pending_comments_use_ajax_buttons(self):
        c = self.comment()
        self.login(self.admin)
        r = self.client.get(reverse('control_dashboard'))
        self.assertContains(r, 'data-ajax-post="%s"' % reverse('control_comment_approve', args=[c.pk]))
        self.assertContains(r, 'data-remove="#comment-%d"' % c.pk)

    def test_pending_count_is_real_total_not_slice(self):
        for _ in range(12):
            self.comment()
        self.login(self.staff)
        r = self.client.get(reverse('control_dashboard'))
        self.assertEqual(r.context['pending_count'], 12)


# ====================================================================== الإعدادات
class SettingsFormTests(DashBase):
    def payload(self, **over):
        data = {'site_name': 'كنوز الجديد', 'site_description': 'وصف', 'default_link_delay': 15, 'allow_comments': 'on',
                'contact_email': 'hello@example.test', 'ads_enabled': '', 'adsense_client': '', 'ads_txt': '',
                'about_content': '', 'privacy_content': '', 'terms_content': ''}
        data.update(over)
        return data

    def test_form_renders_grouped_fieldsets(self):
        self.login(self.admin)
        r = self.client.get(reverse('control_settings'))
        body = r.content.decode()
        self.assertEqual(body.count('<fieldset'), 5)
        for field in ('site_name', 'allow_comments', 'ads_enabled', 'about_content', 'facebook_url'):
            self.assertIn('name="%s"' % field, body)
        self.assertContains(r, 'enctype="multipart/form-data"')
        self.assertContains(r, 'csrfmiddlewaretoken')

    def test_save_updates_settings(self):
        SiteSettings.objects.create()
        self.login(self.admin)
        r = self.client.post(reverse('control_settings'), self.payload(ads_enabled='on', adsense_client='ca-pub-1'))
        self.assertRedirects(r, reverse('control_settings'))
        s = SiteSettings.objects.first()
        self.assertEqual((s.site_name, s.default_link_delay, s.ads_enabled, s.adsense_client), ('كنوز الجديد', 15, True, 'ca-pub-1'))
        self.assertFalse(s.require_comment_approval)

    def test_invalid_email_shows_error_next_to_field(self):
        self.login(self.admin)
        r = self.client.post(reverse('control_settings'), self.payload(contact_email='not-an-email'))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'role="alert"')

    def test_staff_cannot_save(self):
        self.login(self.staff)
        self.assertEqual(self.client.post(reverse('control_settings'), self.payload()).status_code, 302)
        self.assertFalse(SiteSettings.objects.filter(site_name='كنوز الجديد').exists())


# ====================================================================== posts_table
class PostsTableTests(DashBase):
    def render(self, posts, **ctx):
        from django.test import RequestFactory
        return render_to_string('includes/posts_table.html', {'posts': posts, **ctx}, request=RequestFactory().get('/'))

    def test_status_badges_and_links(self):
        pub = self.post(title='منشور حي', publish_date=timezone.now() - timedelta(days=1))
        sched = self.post(title='منشور مجدول', publish_date=timezone.now() + timedelta(days=2))
        draft = self.post(Post.Status.DRAFT, 'مسودة')
        review = self.post(Post.Status.REVIEW, 'مراجعة')
        html = self.render(Post.objects.all(), show_author=True, show_approve=True)
        self.assertIn('kz-table-stack', html)
        self.assertIn('data-label="العنوان"', html)
        self.assertIn('مجدول', html)
        self.assertIn(reverse('post_detail', args=[pub.slug]), html)               # المنشور الحي: رابط عام
        self.assertNotIn(reverse('post_detail', args=[sched.slug]), html)          # المجدول/المسودة: معاينة فقط
        self.assertNotIn(reverse('post_detail', args=[draft.slug]), html)
        self.assertIn(reverse('post_preview', args=[sched.pk]), html)
        self.assertIn(reverse('edit_post', args=[draft.pk]), html)
        self.assertIn('الكاتب', html)
        self.assertEqual(html.count('action="%s"' % reverse('approve_post', args=[review.pk])), 1)
        self.assertEqual(html.count('<form'), 1)   # زر النشر للمنشورات قيد المراجعة فقط
        self.assertIn('csrfmiddlewaretoken', html)

    def test_no_author_no_approve_by_default(self):
        review = self.post(Post.Status.REVIEW, 'مراجعة')
        html = self.render(Post.objects.all())
        self.assertNotIn('الكاتب', html)
        self.assertNotIn(reverse('approve_post', args=[review.pk]), html)

    def test_empty_state(self):
        html = self.render(Post.objects.none(), show_author=True)
        self.assertIn('لا توجد منشورات بعد', html)
        self.assertIn('colspan="7"', html)

    def test_review_queue_uses_table_with_approve(self):
        review = self.post(Post.Status.REVIEW, 'مراجعة')
        self.login(self.staff)
        r = self.client.get(reverse('review_queue'))
        self.assertContains(r, reverse('approve_post', args=[review.pk]))
        Post.objects.all().delete()
        self.assertContains(self.client.get(reverse('review_queue')), 'لا توجد منشورات بانتظار المراجعة')


# ====================================================================== التحليلات
class AnalyticsPagesTests(DashBase):
    def setUp(self):
        super().setUp()
        self.login(self.staff)

    def seed(self):
        eg = Country.objects.create(name='مصر', code='EG', flag_emoji='🇪🇬', visits=2)
        s = self.session(country=eg, entry_source='direct', referrer='https://www.google.com/')
        self.session(country=eg, device_type='desktop', user=self.user, is_active=False,
                     end_time=timezone.now(), exit_page='https://testserver/books/')
        PageView.objects.create(session=s, url='https://testserver/articles/', title='مقالات', time_spent=timedelta(seconds=40))
        return eg

    def test_all_pages_render_on_empty_database(self):
        for name in ('analytics_dashboard', 'visitors_log', 'legacy_analytics_dashboard', 'country_analytics',
                     'time_analytics', 'page_analytics', 'device_analytics', 'realtime_analytics', 'simple_analytics'):
            with self.subTest(name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_traffic_dashboard_contracts(self):
        self.seed()
        r = self.client.get(reverse('analytics_dashboard') + '?range=30d')
        body = r.content.decode()
        for dom_id in ('flowChart', 'flowTable', 'flow-data', 'onlineRows', 'onlineCount', 'kpiOnline', 'liveUpdated'):
            self.assertIn('id="%s"' % dom_id, body)
        self.assertIn('data-live-url="%s"' % reverse('analytics_live_json'), body)
        self.assertRegex(body, r'<script id="flow-data" type="application/json">')
        data = json.loads(re.search(r'<script id="flow-data" type="application/json">(.*?)</script>', body, re.S).group(1))
        self.assertEqual(set(data), {'labels', 'entries', 'exits', 'hourly'})
        self.assertEqual(sum(data['entries']), 2)
        # لا منطق JS داخل القالب: كل السكربتات المضمّنة إما بيانات (json/ld+json) أو سكربت الثيم المبكر في base
        for attrs, inline in re.findall(r'<script(?![^>]*src=)([^>]*)>(.*?)</script>', body, re.S):
            self.assertTrue('json' in attrs or 'documentElement' in inline, inline[:80])
        self.assertNotIn('setInterval', body)
        self.assertContains(r, 'aria-current="page"')
        self.assertContains(r, 'analytics', msg_prefix='analytics entry')
        self.assertTrue(re.search(r'static/dist/assets/analytics-[\w-]+\.js', body), 'مدخل analytics غير محمّل')

    def test_live_json_unchanged(self):
        self.seed()
        data = self.client.get(reverse('analytics_live_json')).json()
        self.assertIn('online', data)
        self.assertIn('updated', data)

    def test_visitors_log_filters_autosubmit(self):
        self.seed()
        r = self.client.get(reverse('visitors_log'))
        self.assertContains(r, 'data-autosubmit', count=3)
        self.assertContains(r, '<noscript>')
        self.assertNotIn('onchange=', r.content.decode())
        self.assertContains(r, 'kz-table-stack')
        self.assertEqual(self.client.get(reverse('visitors_log') + '?who=users&status=left').context['total'], 1)

    def test_report_pages_have_labelled_cells(self):
        self.seed()
        r = self.client.get(reverse('country_analytics'))
        self.assertTemplateUsed(r, 'analytics/report.html')
        self.assertContains(r, 'data-label=')
        self.assertContains(r, 'kz-table-stack')

    def test_nav_is_consistent_with_aria_current(self):
        for name in ('analytics_dashboard', 'visitors_log', 'legacy_analytics_dashboard', 'country_analytics'):
            with self.subTest(name):
                body = self.client.get(reverse(name)).content.decode()
                self.assertEqual(body.count('aria-label="أقسام التحليلات"'), 1)
                nav = body[body.find('aria-label="أقسام التحليلات"'):]
                self.assertIn('href="%s" aria-current="page"' % reverse(name), nav[:3000])

    def test_styles_partial_is_gone(self):
        self.assertFalse((TEMPLATES / 'analytics' / '_styles.html').exists())


class AdvancedDashboardTests(DashBase):
    def setUp(self):
        super().setUp()
        self.login(self.staff)

    def test_no_fake_data_or_inline_logic(self):
        body = self.client.get(reverse('legacy_analytics_dashboard')).content.decode()
        raw = (TEMPLATES / 'analytics' / 'advanced_dashboard.html').read_text(encoding='utf-8')
        for bad in ('Math.random', 'random', 'Chart(', 'setInterval', 'onclick', 'toFixed', 'cdn.jsdelivr', 'cdnjs'):
            self.assertNotIn(bad, body)
            self.assertNotIn(bad, raw)
        self.assertLess(len(raw.splitlines()), 160)

    def test_empty_database_shows_honest_empty_states(self):
        r = self.client.get(reverse('legacy_analytics_dashboard'))
        self.assertContains(r, 'لا توجد إحداثيات جغرافية')
        self.assertNotContains(r, 'data-map=')
        self.assertContains(r, 'لا توجد زيارات في آخر 30 يوماً')
        self.assertEqual(r.context['map_points'], [])

    def test_charts_and_map_from_real_data(self):
        eg = Country.objects.create(name='مصر', code='EG', flag_emoji='🇪🇬')
        s = self.session(country=eg)
        PageView.objects.create(session=s, url='https://testserver/', title='الرئيسية', time_spent=timedelta(seconds=5))
        body = self.client.get(reverse('legacy_analytics_dashboard')).content.decode()
        for chart_id in ('daily-data', 'hourly-data', 'map-data'):
            self.assertIn('<script id="%s" type="application/json">' % chart_id, body)
        self.assertIn('<canvas data-chart="daily-data"', body)
        self.assertIn('data-map="map-data"', body)
        daily = json.loads(re.search(r'<script id="daily-data" type="application/json">(.*?)</script>', body, re.S).group(1))
        self.assertEqual(daily['datasets'][0]['data'], [1])
        self.assertEqual(daily['datasets'][0]['color'], '--kz-s1')
        points = json.loads(re.search(r'<script id="map-data" type="application/json">(.*?)</script>', body, re.S).group(1))
        self.assertEqual([p['name'] for p in points], ['مصر'])
        self.assertAlmostEqual(points[0]['lat'], 26.8206, places=3)   # مركز الدولة لغياب إحداثيات الجلسات

    def test_session_coordinates_take_priority_and_unknown_country_is_not_invented(self):
        eg = Country.objects.create(name='مصر', code='EG')
        zz = Country.objects.create(name='دولة غير معروفة', code='ZZ')
        self.session(country=eg, latitude='30.0444', longitude='31.2357')
        self.session(country=zz)
        r = self.client.get(reverse('legacy_analytics_dashboard'))
        pts = r.context['map_points']
        self.assertEqual(len(pts), 1)
        self.assertAlmostEqual(pts[0]['lat'], 30.0444, places=3)
        self.assertEqual(r.context['map_missing'], 1)
        self.assertContains(r, 'بلا إحداثيات معروفة')

    def test_export_link_is_real_csv(self):
        r = self.client.get(reverse('legacy_analytics_dashboard'))
        self.assertContains(r, reverse('export_analytics', args=['csv']))
        self.assertEqual(self.client.get(reverse('export_analytics', args=['csv'])).status_code, 200)


# ====================================================================== الإعلانات
class AdsReportTests(DashBase):
    def test_report_renders_with_data_and_contracts(self):
        pl = AdPlacement.objects.create(name='بانر', code='dash_banner', placement_type='header')
        now = timezone.now()
        ad = Advertisement.objects.create(title='إعلان تجريبي', placement=pl, ad_type='text', text_content='نص', link='https://example.com',
                                          start_date=now, end_date=now + timedelta(days=5))
        AdDailyStat.objects.create(ad=ad, date=timezone.localdate(), impressions=10, clicks=2)
        self.login(self.staff)
        r = self.client.get(reverse('advertisements:ads_report'))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'noindex')
        self.assertContains(r, 'kz-verdict')
        self.assertContains(r, 'data-state=')
        self.assertContains(r, reverse('advertisements:ad_csv', args=[ad.pk]))
        self.assertContains(r, '<script id="ads-daily" type="application/json">')
        self.assertNotContains(r, 'kz-ad-slot')            # بلا إعلانات داخل صفحة تقرير الإعلانات
        self.assertContains(r, 'kz-steps')

    def test_report_empty(self):
        self.login(self.staff)
        self.assertEqual(self.client.get(reverse('advertisements:ads_report')).status_code, 200)

    def test_ads_css_contracts_and_logical_properties(self):
        css = (Path(__file__).resolve().parent.parent / 'static' / 'css' / 'kz-ads.css').read_text(encoding='utf-8')
        for cls in ('.kz-ad ', '.kz-ad-slot', '.kz-ad-label', '.kz-ad-preview', '.kz-ads-preview-bar'):
            self.assertIn(cls, css)
        self.assertNotRegex(css, r'(?<![\w-])(margin|padding)-(left|right)\b|(?<![\w-])(left|right)\s*:|text-align:\s*(left|right)')


# ====================================================================== Django admin
class DjangoAdminTests(DashBase):
    def test_admin_pages_render(self):
        self.login(self.admin)
        for url in (reverse('admin:index'), reverse('admin:core_post_changelist'), reverse('admin:analytics_pageview_changelist')):
            with self.subTest(url):
                r = self.client.get(url)
                self.assertEqual(r.status_code, 200)
                self.assertContains(r, 'css/admin_rtl.css')

    def test_admin_css_has_brand_tokens_and_rtl_fixes(self):
        css = (Path(__file__).resolve().parent.parent / 'static' / 'css' / 'admin_rtl.css').read_text(encoding='utf-8')
        self.assertIn('--kz-brand', css)
        self.assertIn('.main-sidebar', css)
        self.assertIn('margin-right: 250px', css)
        self.assertNotIn('perspective', css)


# ====================================================================== قواعد القوالب (لا inline JS / لا خصائص فيزيائية / لا ألوان خام)
class TemplateRulesTests(TestCase):
    OWNED = ['admin_dashboard.html', 'content_dashboard.html', 'staff_dashboard.html', 'staff/dashboard.html', 'staff/manage_posts.html',
             'staff/review_queue.html', 'admin/admin_settings.html', 'admin/manage_users.html', 'admin/manage_comments.html',
             'admin/system_logs.html', 'includes/posts_table.html', 'includes/pending_comments.html', 'advertisements/report.html',
             'analytics/traffic_dashboard.html', 'analytics/report.html', 'analytics/visitors_log.html', 'analytics/advanced_dashboard.html',
             'analytics/_nav.html', 'analytics/_bars.html']

    def test_rules(self):
        for name in self.OWNED:
            text = (TEMPLATES / name).read_text(encoding='utf-8')
            with self.subTest(name):
                self.assertNotRegex(text, r'\son(click|change|submit|input|load)\s*=')
                self.assertNotRegex(text, r'<script\b(?![^>]*src=)(?![^>]*application/json)')
                self.assertNotRegex(text, r'class="[^"]*(?<![\w-])(ml|mr|pl|pr|left|right)-[\w\[]')
                self.assertNotRegex(text, r'class="[^"]*\btext-(left|right)\b')
                self.assertNotRegex(text, r'class="[^"]*\b(gray|slate|zinc)-\d')
                self.assertNotRegex(text, r'class="[^"]*\bdark:')
                self.assertNotIn('fas fa-', text)
                self.assertNotRegex(text, r'#[0-9a-fA-F]{6}\b')
