"""اختبارات لوحة الطاقم الجديدة: النظرة العامة، إدارة المنشورات (فلاتر/إجراءات جماعية/حالة/موعد)، وتقويم الجدولة."""
from datetime import timedelta

from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from core.models import Category, Comment, Post

PASSWORD = 'Pass-12345!'
AJAX = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}


@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class AdminUIBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('u_admin', 'uadmin@example.test', PASSWORD)
        cls.staff = User.objects.create_user('u_staff', 'ustaff@example.test', PASSWORD, is_staff=True)
        cls.editor = User.objects.create_user('u_editor', 'ueditor@example.test', PASSWORD)
        cls.editor.profile.is_content_editor = True
        cls.editor.profile.save()
        cls.other_editor = User.objects.create_user('u_editor2', 'ueditor2@example.test', PASSWORD)
        cls.other_editor.profile.is_content_editor = True
        cls.other_editor.profile.save()
        cls.user = User.objects.create_user('u_user', 'uuser@example.test', PASSWORD)
        cls.cats = {t: Category.objects.create(name=l, category_type=t) for t, l in Category.CATEGORY_TYPES}

    def setUp(self):
        cache.clear()

    def mk(self, title='منشور', status=Post.Status.DRAFT, author=None, section='articles', **extra):
        return Post.objects.create(title=title, category=self.cats[section], author=author or self.editor,
                                   content='<p>نص</p>', status=status, **extra)

    def future(self, days=3, hour=10):
        return (timezone.localtime() + timedelta(days=days)).replace(hour=hour, minute=30, second=0, microsecond=0)


# ====================================================================== الصلاحيات على كل نقطة جديدة
class EndpointPermissionTests(AdminUIBase):
    def endpoints(self, post):
        return [
            ('post', reverse('staff_posts_bulk'), {'action': 'archive', 'post_ids': [post.pk]}),
            ('post', reverse('staff_post_status', args=[post.pk]), {'status': 'archived'}),
            ('post', reverse('staff_post_schedule', args=[post.pk]), {'publish_date': self.future().strftime('%Y-%m-%dT%H:%M')}),
        ]

    def test_anonymous_redirected_and_nothing_changes(self):
        post = self.mk()
        for _, url, data in self.endpoints(post):
            with self.subTest(url):
                r = self.client.post(url, data, **AJAX)
                self.assertEqual(r.status_code, 302)
                self.assertIn(reverse('login'), r['Location'])
        self.assertEqual(self.client.get(reverse('staff_schedule')).status_code, 302)
        post.refresh_from_db()
        self.assertEqual(post.status, 'draft')
        self.assertIsNone(post.publish_date)

    def test_plain_user_forbidden_json(self):
        post = self.mk()
        self.client.force_login(self.user)
        for _, url, data in self.endpoints(post):
            with self.subTest(url):
                r = self.client.post(url, data, **AJAX)
                self.assertEqual(r.status_code, 403)
                self.assertEqual(r.json()['success'], False)
        self.assertEqual(self.client.get(reverse('staff_schedule')).status_code, 302)
        post.refresh_from_db()
        self.assertEqual(post.status, 'draft')

    def test_get_not_allowed(self):
        post = self.mk()
        self.client.force_login(self.staff)
        for _, url, _data in self.endpoints(post):
            with self.subTest(url):
                self.assertEqual(self.client.get(url).status_code, 405)

    def test_editor_cannot_touch_others_posts(self):
        theirs = self.mk(author=self.other_editor, status=Post.Status.PUBLISHED)
        self.client.force_login(self.editor)
        r = self.client.post(reverse('staff_post_status', args=[theirs.pk]), {'status': 'archived'}, **AJAX)
        self.assertEqual(r.status_code, 404)
        self.assertFalse(r.json()['success'])
        r = self.client.post(reverse('staff_post_schedule', args=[theirs.pk]),
                             {'publish_date': self.future().strftime('%Y-%m-%dT%H:%M')}, **AJAX)
        self.assertEqual(r.status_code, 404)
        r = self.client.post(reverse('staff_posts_bulk'), {'action': 'delete', 'post_ids': [theirs.pk]}, **AJAX)
        self.assertEqual(r.json()['count'], 0)
        self.assertEqual(r.json()['skipped'], 1)
        theirs.refresh_from_db()
        self.assertEqual(theirs.status, 'published')

    def test_editor_can_manage_own_posts(self):
        mine = self.mk()
        self.client.force_login(self.editor)
        r = self.client.post(reverse('staff_post_status', args=[mine.pk]), {'status': 'review'}, **AJAX)
        self.assertTrue(r.json()['success'])
        mine.refresh_from_db()
        self.assertEqual(mine.status, 'review')

    @override_settings(REQUIRE_EDITOR_REVIEW=True)
    def test_editor_without_publish_right_cannot_publish(self):
        mine = self.mk()
        self.client.force_login(self.editor)
        r = self.client.post(reverse('staff_post_status', args=[mine.pk]), {'status': 'published'}, **AJAX)
        self.assertEqual(r.status_code, 403)
        r = self.client.post(reverse('staff_posts_bulk'), {'action': 'publish', 'post_ids': [mine.pk]}, **AJAX)
        self.assertEqual(r.status_code, 403)
        mine.refresh_from_db()
        self.assertEqual(mine.status, 'draft')

    def test_manage_posts_page_staff_only(self):
        self.client.force_login(self.editor)
        self.assertEqual(self.client.get(reverse('staff_manage_posts')).status_code, 302)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse('staff_manage_posts')).status_code, 200)

    def test_csrf_enforced(self):
        from django.test import Client
        post = self.mk()
        c = Client(enforce_csrf_checks=True)
        c.force_login(self.staff)
        r = c.post(reverse('staff_post_status', args=[post.pk]), {'status': 'archived'}, **AJAX)
        self.assertEqual(r.status_code, 403)
        post.refresh_from_db()
        self.assertEqual(post.status, 'draft')


# ====================================================================== الإجراءات الجماعية
class BulkActionTests(AdminUIBase):
    def test_bulk_publish_draft_archive_delete(self):
        posts = [self.mk(title=f'م{i}') for i in range(3)]
        ids = [p.pk for p in posts]
        self.client.force_login(self.staff)
        r = self.client.post(reverse('staff_posts_bulk'), {'action': 'publish', 'post_ids': ids[:2]}, **AJAX)
        data = r.json()
        self.assertTrue(data['success'])
        self.assertEqual(data['count'], 2)
        self.assertEqual(sorted(data['ids']), sorted(ids[:2]))
        self.assertEqual(data['posts'][str(ids[0])]['status_key'], 'published')
        self.assertEqual(Post.objects.filter(status='published', publish_date__isnull=False).count(), 2)

        self.client.post(reverse('staff_posts_bulk'), {'action': 'draft', 'post_ids': ids[:1]}, **AJAX)
        self.client.post(reverse('staff_posts_bulk'), {'action': 'archive', 'post_ids': ids[2:]}, **AJAX)
        self.assertEqual(Post.objects.get(pk=ids[0]).status, 'draft')
        self.assertEqual(Post.objects.get(pk=ids[2]).status, 'archived')

        r = self.client.post(reverse('staff_posts_bulk'), {'action': 'delete', 'post_ids': ids}, **AJAX)
        self.assertEqual(r.json()['count'], 3)
        self.assertFalse(Post.objects.filter(pk__in=ids).exists())

    def test_publish_keeps_future_date_scheduled(self):
        when = self.future(5)
        p = self.mk(publish_date=when, status=Post.Status.REVIEW)
        self.client.force_login(self.staff)
        r = self.client.post(reverse('staff_posts_bulk'), {'action': 'publish', 'post_ids': [p.pk]}, **AJAX)
        self.assertEqual(r.json()['posts'][str(p.pk)]['status_key'], 'scheduled')
        p.refresh_from_db()
        self.assertTrue(p.is_scheduled)

    def test_invalid_input(self):
        p = self.mk()
        self.client.force_login(self.staff)
        r = self.client.post(reverse('staff_posts_bulk'), {'action': 'explode', 'post_ids': [p.pk]}, **AJAX)
        self.assertEqual(r.status_code, 400)
        self.assertFalse(r.json()['success'])
        r = self.client.post(reverse('staff_posts_bulk'), {'action': 'archive'}, **AJAX)
        self.assertEqual(r.status_code, 400)

    def test_non_ajax_redirects_back_with_message(self):
        p = self.mk()
        self.client.force_login(self.staff)
        nxt = reverse('staff_manage_posts') + '?status=draft'
        r = self.client.post(reverse('staff_posts_bulk'), {'action': 'archive', 'post_ids': [p.pk], 'next': nxt})
        self.assertRedirects(r, nxt, fetch_redirect_response=False)
        r = self.client.post(reverse('staff_posts_bulk'), {'action': 'archive', 'post_ids': [p.pk], 'next': 'https://evil.example/'})
        self.assertEqual(r['Location'], reverse('staff_manage_posts'))


# ====================================================================== الحالة والموعد
class StatusAndScheduleTests(AdminUIBase):
    def test_quick_status_json_shape(self):
        p = self.mk()
        self.client.force_login(self.staff)
        r = self.client.post(reverse('staff_post_status', args=[p.pk]), {'status': 'published'}, **AJAX)
        self.assertEqual(r['Content-Type'], 'application/json')
        data = r.json()
        self.assertEqual(set(data), {'success', 'post', 'message'})
        self.assertEqual(set(data['post']), {'id', 'status', 'status_key', 'status_label', 'is_scheduled',
                                             'publish_date', 'publish_local', 'publish_display'})
        self.assertEqual(data['post']['status'], 'published')
        r = self.client.post(reverse('staff_post_status', args=[p.pk]), {'status': 'bogus'}, **AJAX)
        self.assertEqual(r.status_code, 400)
        self.assertFalse(r.json()['success'])

    def test_reschedule_future_ok_and_keeps_status(self):
        p = self.mk(status=Post.Status.PUBLISHED)
        when = self.future(4, 14)
        self.client.force_login(self.staff)
        r = self.client.post(reverse('staff_post_schedule', args=[p.pk]), {'publish_date': when.strftime('%Y-%m-%dT%H:%M')}, **AJAX)
        data = r.json()
        self.assertTrue(data['success'])
        self.assertTrue(data['post']['is_scheduled'])
        self.assertEqual(data['post']['publish_local'], when.strftime('%Y-%m-%dT%H:%M'))
        p.refresh_from_db()
        self.assertEqual(timezone.localtime(p.publish_date), when)
        self.assertEqual(p.status, 'published')

    def test_reschedule_by_day_keeps_time_of_day(self):
        when = self.future(2, 7)
        p = self.mk(status=Post.Status.PUBLISHED, publish_date=when)
        target = (when + timedelta(days=6)).date()
        self.client.force_login(self.staff)
        r = self.client.post(reverse('staff_post_schedule', args=[p.pk]), {'date': target.isoformat()}, **AJAX)
        self.assertTrue(r.json()['success'])
        p.refresh_from_db()
        local = timezone.localtime(p.publish_date)
        self.assertEqual(local.date(), target)
        self.assertEqual((local.hour, local.minute), (7, 30))

    def test_past_date_rejected(self):
        p = self.mk(status=Post.Status.PUBLISHED, publish_date=self.future(2))
        before = p.publish_date
        self.client.force_login(self.staff)
        past = timezone.localtime() - timedelta(days=1)
        r = self.client.post(reverse('staff_post_schedule', args=[p.pk]), {'publish_date': past.strftime('%Y-%m-%dT%H:%M')}, **AJAX)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()['success'], False)
        self.assertEqual(r.json()['code'], 'past')
        r = self.client.post(reverse('staff_post_schedule', args=[p.pk]), {'date': (timezone.localdate() - timedelta(days=3)).isoformat()}, **AJAX)
        self.assertEqual(r.status_code, 400)
        r = self.client.post(reverse('staff_post_schedule', args=[p.pk]), {'publish_date': 'not-a-date'}, **AJAX)
        self.assertEqual(r.status_code, 400)
        p.refresh_from_db()
        self.assertEqual(p.publish_date, before)

    @override_settings(REQUIRE_EDITOR_REVIEW=True)
    def test_editor_without_publish_right_cannot_move_published(self):
        p = self.mk(status=Post.Status.PUBLISHED, publish_date=self.future(2))
        self.client.force_login(self.editor)
        r = self.client.post(reverse('staff_post_schedule', args=[p.pk]), {'date': (timezone.localdate() + timedelta(days=9)).isoformat()}, **AJAX)
        self.assertEqual(r.status_code, 403)


# ====================================================================== الصفحات والفلاتر وعدد الاستعلامات
class PagesTests(AdminUIBase):
    def test_pages_render_for_staff(self):
        self.mk(status=Post.Status.PUBLISHED, publish_date=self.future(1))
        self.mk(status=Post.Status.REVIEW, deadline=timezone.localdate() + timedelta(days=2), section='grants')
        self.client.force_login(self.admin)
        for name in ('control_dashboard', 'staff_dashboard', 'content_dashboard', 'staff_manage_posts', 'staff_schedule', 'review_queue'):
            with self.subTest(name):
                r = self.client.get(reverse(name))
                self.assertEqual(r.status_code, 200)
                self.assertEqual(r.content.decode().count('<h1'), 1)
        self.client.force_login(self.staff)
        for name in ('control_dashboard', 'staff_manage_posts', 'staff_schedule'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_editor_schedule_shows_only_own(self):
        when = self.future(1)
        self.mk(title='منشوري المجدول', status=Post.Status.PUBLISHED, publish_date=when)
        self.mk(title='منشور غيري', status=Post.Status.PUBLISHED, publish_date=when, author=self.other_editor)
        self.client.force_login(self.editor)
        r = self.client.get(reverse('staff_schedule'), {'month': when.strftime('%Y-%m')})
        self.assertContains(r, 'منشوري المجدول')
        self.assertNotContains(r, 'منشور غيري')
        self.assertContains(r, 'Africa/Cairo')
        self.assertContains(r, 'draggable="true"')

    def test_schedule_bad_month_falls_back(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse('staff_schedule'), {'month': '2026-13'}).status_code, 200)
        self.assertEqual(self.client.get(reverse('staff_schedule'), {'month': 'x'}).status_code, 200)

    def test_dashboard_kpis_are_real(self):
        self.mk(status=Post.Status.PUBLISHED)
        self.mk(status=Post.Status.PUBLISHED, publish_date=self.future(2))
        self.mk(status=Post.Status.REVIEW)
        self.mk()
        Comment.objects.create(post=Post.objects.first(), name='ز', email='z@example.test', content='ت', is_approved=False)
        self.client.force_login(self.admin)
        r = self.client.get(reverse('control_dashboard'))
        kpi = r.context['kpi']
        self.assertEqual((kpi['all'], kpi['published'], kpi['scheduled'], kpi['review'], kpi['draft']), (4, 1, 1, 1, 1))
        self.assertEqual(r.context['kpi_pending_comments'], 1)
        self.assertEqual(len(r.context['attention_scheduled']), 1)
        self.assertEqual(len(r.context['attention_review']), 1)

    def test_filters_tabs_and_search(self):
        self.mk(title='بايثون للمبتدئين', status=Post.Status.PUBLISHED, section='courses')
        self.mk(title='منحة ألمانيا', status=Post.Status.PUBLISHED, publish_date=self.future(3), section='grants', author=self.other_editor)
        self.mk(title='مسودة مقال', section='articles')
        self.client.force_login(self.staff)
        url = reverse('staff_manage_posts')
        titles = lambda r: [p.title for p in r.context['posts']]
        self.assertEqual(titles(self.client.get(url, {'status': 'scheduled'})), ['منحة ألمانيا'])
        self.assertEqual(titles(self.client.get(url, {'status': 'published'})), ['بايثون للمبتدئين'])
        self.assertEqual(titles(self.client.get(url, {'section': 'articles'})), ['مسودة مقال'])
        self.assertEqual(titles(self.client.get(url, {'q': 'بايثون'})), ['بايثون للمبتدئين'])
        self.assertEqual(titles(self.client.get(url, {'author': self.other_editor.pk})), ['منحة ألمانيا'])
        self.assertEqual(titles(self.client.get(url, {'category': self.cats['courses'].pk})), ['بايثون للمبتدئين'])
        self.assertEqual(titles(self.client.get(url, {'sort': 'title'}))[0], 'بايثون للمبتدئين')
        r = self.client.get(url, {'section': 'grants'})
        self.assertEqual(r.context['counts']['all'], 1)
        self.assertEqual(r.context['counts']['scheduled'], 1)
        # قيم غير صالحة تُتجاهل
        r = self.client.get(url, {'status': 'evil', 'sort': 'x', 'section': 'y', 'author': 'z'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.context['posts']), 3)
        body = r.content.decode()
        self.assertIn('data-select-all', body)
        self.assertIn('name="post_ids"', body)
        self.assertNotIn('onclick=', body)

    def test_query_count_does_not_grow_with_posts(self):
        self.client.force_login(self.admin)
        def count(name, **params):
            with CaptureQueriesContext(connection) as ctx:
                self.assertEqual(self.client.get(reverse(name), params).status_code, 200)
            return len(ctx.captured_queries)

        def add(n):
            for i in range(n):
                self.mk(title=f'م{i}', status=Post.Status.PUBLISHED, publish_date=self.future(i % 6 + 1),
                        deadline=timezone.localdate() + timedelta(days=i % 5), section='grants')
                self.mk(title=f'ر{i}', status=Post.Status.REVIEW)

        add(3)
        month = self.future(1).strftime('%Y-%m')
        for n in ('control_dashboard', 'staff_manage_posts'):
            count(n)  # تسخين الكاش (إعدادات الموقع…) حتى لا يُحسب في الأساس
        count('staff_schedule', month=month)
        base = {n: count(n) for n in ('control_dashboard', 'staff_manage_posts')}
        base_sched = count('staff_schedule', month=month)
        add(12)
        for n, q in base.items():
            with self.subTest(n):
                self.assertEqual(count(n), q)
        self.assertEqual(count('staff_schedule', month=month), base_sched)
