"""اختبارات المرحلة 0b للتحليلات: أرقام لا تتضخم بالـ JOIN، تعريف الارتداد، الجلب المسبق، الكاش."""
import importlib
from datetime import timedelta
from unittest import mock

from django.apps import apps
from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from . import reports, views
from .models import PageView, RealTimeVisitor, VisitorSession

UA = 'Mozilla/5.0 (Windows NT 10.0) Chrome/120'


def make_session(page_count=1, minutes=0, when=None, **kw):
    s = VisitorSession.objects.create(
        ip_address='1.2.3.0', user_agent='UA', device_type='desktop', browser='Chrome', os='Windows',
        landing_page='http://testserver/', page_count=page_count, total_time_spent=timedelta(minutes=minutes), **kw)
    if when:
        VisitorSession.objects.filter(pk=s.pk).update(start_time=when)
    for i in range(page_count):
        PageView.objects.create(session=s, url=f'http://testserver/p{i}/', title='t', time_spent=timedelta(0))
    return s


@override_settings(ALLOWED_HOSTS=['testserver'])
class JoinInflationTests(TestCase):
    """جلستان و5 مشاهدات: sessions يجب أن تساوي 2 وليس 5، والمتوسطات غير مرجَّحة بعدد الصفحات."""

    def setUp(self):
        cache.clear()
        self.when = timezone.now() - timedelta(seconds=30)  # اليوم وقبل "الآن" (تقارير today تستبعد المستقبل)
        make_session(page_count=3, minutes=10, when=self.when)     # ليست ارتداداً
        make_session(page_count=2, minutes=20, when=self.when)

    def test_hourly_daily_weekday_not_inflated(self):
        start = timezone.localdate() - timedelta(days=2)
        for name, fn in [('hourly', views.get_hourly_analytics), ('daily', views.get_daily_analytics),
                         ('weekday', views.get_weekday_analytics)]:
            with self.subTest(name=name):
                rows = fn(start)
                self.assertEqual(sum(r['sessions'] for r in rows), 2)
                self.assertEqual(sum(r['pageviews'] for r in rows), 5)
                busy = [r for r in rows if r['sessions']]
                self.assertEqual(len(busy), 1)
                # متوسط المدة = (10 + 20) / 2 = 15 دقيقة (كان مرجَّحاً بعدد الصفحات: 14)
                self.assertIn(str(timedelta(minutes=15)), str(busy[0]['avg_duration']))

    def test_monthly_not_inflated_and_bounce_rate(self):
        make_session(page_count=1, minutes=0, when=self.when)  # ارتداد
        rows = views.get_monthly_analytics()
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row['sessions'], 3)
        self.assertEqual(row['pageviews'], 6)
        self.assertAlmostEqual(row['bounce_rate'], 1 / 3, places=4)  # جلسة واحدة من ثلاث
        self.assertEqual(row['avg_duration'], timedelta(minutes=10))  # (10+20+0)/3

    def test_bounce_rate_helpers_consistent(self):
        make_session(page_count=1, when=self.when)
        make_session(page_count=1, when=self.when)
        # جلستان بصفحة واحدة من أربع = 50%
        self.assertEqual(views.calculate_bounce_rate(), 50)
        self.assertEqual(reports.traffic_report('today')['kpis']['bounce_rate'], 50)

    def test_device_report_bounce_uses_same_definition(self):
        make_session(page_count=1, when=self.when)
        admin = User.objects.create_superuser('an_admin2', 'a2@example.test', 'Pass-12345!')
        self.client.force_login(admin)
        resp = self.client.get('/analytics/devices/')
        self.assertEqual(resp.status_code, 200)
        dev = list(resp.context['devices'])[0]
        self.assertEqual(dev['count'], 3)
        self.assertAlmostEqual(dev['bounce_rate'], 1 / 3, places=4)

    def test_report_pages_render(self):
        admin = User.objects.create_superuser('an_admin3', 'a3@example.test', 'Pass-12345!')
        self.client.force_login(admin)
        for url in ['/analytics/time/', '/analytics/dashboard/advanced/', '/analytics/dashboard/simple/']:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)


@override_settings(ALLOWED_HOSTS=['testserver'])
class BounceFlagTests(TestCase):
    """الارتداد = جلسة بمشاهدة واحدة. كان المنطق معكوساً: الصفحة الأولى لجلسة متعددة الصفحات تُعلَّم ارتداداً."""

    def setUp(self):
        cache.clear()

    def flags(self):
        return list(PageView.objects.order_by('id').values_list('is_bounce', flat=True))

    def test_single_page_session_is_bounce(self):
        self.client.get('/', HTTP_USER_AGENT=UA)
        self.assertEqual(self.flags(), [True])

    def test_second_page_unmarks_the_first(self):
        self.client.get('/', HTTP_USER_AGENT=UA)
        self.client.get('/articles/', HTTP_USER_AGENT=UA)
        self.assertEqual(self.flags(), [False, False])
        self.client.get('/courses/', HTTP_USER_AGENT=UA)
        self.assertEqual(self.flags(), [False, False, False])
        self.assertEqual(VisitorSession.objects.get().page_count, 3)

    def test_leave_beacon_keeps_flags_consistent(self):
        self.client.get('/', HTTP_USER_AGENT=UA)
        self.client.get('/articles/', HTTP_USER_AGENT=UA)
        self.client.post('/t/leave/', HTTP_USER_AGENT=UA)
        self.assertEqual(self.flags(), [False, False])
        other = self.client_class()
        other.get('/', HTTP_USER_AGENT=UA)
        other.post('/t/leave/', HTTP_USER_AGENT=UA)
        self.assertEqual(self.flags()[-1], True)

    def test_dashboard_bounce_rate_matches_page_flags(self):
        self.client.get('/', HTTP_USER_AGENT=UA)
        self.client.get('/articles/', HTTP_USER_AGENT=UA)   # جلسة بصفحتين
        other = self.client_class()
        other.get('/', HTTP_USER_AGENT=UA)                   # ارتداد
        self.assertEqual(reports.traffic_report('today')['kpis']['bounce_rate'], 50)
        self.assertEqual(views.calculate_bounce_rate(), 50)
        pages = PageView.objects.filter(is_bounce=True).count()
        self.assertEqual(pages, VisitorSession.objects.filter(page_count__lte=1).count())

    def test_data_migration_repairs_inverted_flags(self):
        migration = importlib.import_module('analytics.migrations.0004_recompute_bounce_flags')
        single = make_session(page_count=1)
        multi = make_session(page_count=2)
        PageView.objects.filter(session=single).update(is_bounce=False)  # كما كتبها الكود القديم
        PageView.objects.filter(pk=PageView.objects.filter(session=multi).first().pk).update(is_bounce=True)
        migration.recompute_bounce_flags(apps, None)
        self.assertTrue(PageView.objects.get(session=single).is_bounce)
        self.assertFalse(PageView.objects.filter(session=multi, is_bounce=True).exists())


@override_settings(ALLOWED_HOSTS=['testserver'])
class PrefetchTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_prefetch_requests_are_not_tracked(self):
        for header in ({'HTTP_SEC_PURPOSE': 'prefetch'}, {'HTTP_SEC_PURPOSE': 'prefetch;prerender'},
                       {'HTTP_PURPOSE': 'prefetch'}):
            with self.subTest(header=header):
                resp = self.client.get('/articles/', HTTP_USER_AGENT=UA, **header)
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(VisitorSession.objects.count(), 0)
                self.assertEqual(PageView.objects.count(), 0)
        self.assertNotIn('kz_vid', self.client.cookies)  # ولا كوكي زائر
        self.client.get('/articles/', HTTP_USER_AGENT=UA)
        self.assertEqual(PageView.objects.count(), 1)


class TimeDeltaFixesTests(TestCase):
    def test_realtime_is_online_uses_total_seconds(self):
        s = make_session()
        rt = RealTimeVisitor.objects.create(session=s, current_page='http://testserver/')
        self.assertTrue(rt.is_online)
        # بعد يوم و10 ثوانٍ: .seconds كانت تعطي 10 فيبدو "متصلاً"
        RealTimeVisitor.objects.filter(pk=rt.pk).update(last_activity=timezone.now() - timedelta(days=1, seconds=10))
        rt.refresh_from_db()
        self.assertFalse(rt.is_online)

    def test_realtime_is_new_uses_total_seconds(self):
        s = make_session(when=timezone.now() - timedelta(days=1, seconds=10))
        RealTimeVisitor.objects.create(session=s, current_page='http://testserver/')
        self.assertFalse(views.get_realtime_visitors()[0]['is_new'])
        fresh = make_session()
        RealTimeVisitor.objects.create(session=fresh, current_page='http://testserver/x')
        flags = {v['session_id']: v['is_new'] for v in views.get_realtime_visitors()}
        self.assertTrue(flags[str(fresh.session_id)])


@override_settings(ALLOWED_HOSTS=['testserver'])
class LiveJsonCacheTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('live_admin', 'live@example.test', 'Pass-12345!')

    def setUp(self):
        cache.clear()
        self.client.force_login(self.admin)

    def test_shape(self):
        data = self.client.get('/analytics/live.json').json()
        for key in ('online', 'online_count', 'today', 'range', 'updated'):
            self.assertIn(key, data)
        self.assertEqual(data['range'], 'today')
        for key in ('online', 'sessions', 'unique', 'pageviews', 'bounce_rate'):
            self.assertIn(key, data['today'])

    def test_payload_cached_per_range_for_10_seconds(self):
        with mock.patch('analytics.reports.traffic_report', wraps=reports.traffic_report) as report:
            first = self.client.get('/analytics/live.json').json()
            make_session()
            RealTimeVisitor.objects.create(session=VisitorSession.objects.get(), current_page='http://testserver/')
            second = self.client.get('/analytics/live.json').json()
            self.assertEqual(report.call_count, 1)              # الثانية من الكاش
            self.assertEqual(first, second)
            # نطاق آخر = مفتاح كاش آخر
            week = self.client.get('/analytics/live.json?range=7d').json()
            self.assertEqual(week['range'], '7d')
            self.assertEqual(report.call_count, 2)
            self.assertEqual(week['today']['sessions'], 1)
        # بعد انتهاء الكاش يرى الواقع الجديد
        cache.clear()
        self.assertEqual(self.client.get('/analytics/live.json').json()['online_count'], 1)

    def test_cached_request_is_cheap(self):
        self.client.get('/analytics/live.json')
        with CaptureQueriesContext(connection) as ctx:
            self.client.get('/analytics/live.json')
        # الطلب المخزَّن لا يلمس جداول التحليلات إطلاقاً (ما تبقّى استعلامات الجلسة/المستخدم من SESSION_SAVE_EVERY_REQUEST)
        analytics_sql = [q['sql'] for q in ctx.captured_queries if 'analytics_' in q['sql']]
        self.assertEqual(analytics_sql, [])

    def test_invalid_range_falls_back(self):
        self.assertEqual(self.client.get('/analytics/live.json?range=zzz').status_code, 200)
