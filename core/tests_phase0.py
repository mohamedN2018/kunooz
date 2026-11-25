"""اختبارات الإصلاحات العاجلة (المرحلة 0): كل اختبار هنا يمسك عطلاً حقيقياً وُجد في مراجعة المشروع."""
import re
from datetime import timedelta

from django.contrib import admin
from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from advertisements.models import Advertisement, AdPlacement
from analytics.models import PageView, RealTimeVisitor, VisitorSession
from core.models import Category, Comment, Post, SiteSettings

PASSWORD = 'Pass-12345!'


class Phase0Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('p0_admin', 'p0admin@example.test', PASSWORD)
        cls.user = User.objects.create_user('p0_user', 'p0user@example.test', PASSWORD)
        cls.cats = {t: Category.objects.create(name=l, category_type=t) for t, l in Category.CATEGORY_TYPES}
        cls.post = Post.objects.create(
            title='مقال تجريبي', category=cls.cats['articles'], author=cls.user,
            content='<p>نص</p>', status=Post.Status.PUBLISHED,
        )

    def setUp(self):
        cache.clear()


@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class PasswordResetFlowTests(Phase0Base):
    """كانت الخطوة الأولى ترمي NoReverseMatch (500) فلا يصل أي إيميل."""

    def _request_reset(self, email):
        return self.client.post(reverse('password_reset'), {'email': email})

    def test_full_flow_changes_password(self):
        resp = self._request_reset('p0user@example.test')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        body = mail.outbox[0].body
        match = re.search(r'https?://testserver(/reset/[^\s]+/)', body)
        self.assertIsNotNone(match, body)
        link = match.group(1)

        self.assertEqual(self.client.get(link).status_code, 200)
        resp = self.client.post(link, {'new_password1': 'Brand-New-98765x', 'new_password2': 'Brand-New-98765x'})
        self.assertRedirects(resp, reverse('password_reset_complete'))
        self.assertEqual(self.client.get(reverse('password_reset_complete')).status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('Brand-New-98765x'))

    def test_unknown_email_gets_same_response_and_no_mail(self):
        known = self._request_reset('p0user@example.test')
        mail.outbox.clear()
        unknown = self._request_reset('nobody@example.test')
        self.assertEqual(unknown.status_code, known.status_code)
        self.assertEqual(len(mail.outbox), 0)
        self.assertTemplateUsed(unknown, 'auth/password_reset_done.html')

    def test_done_page_renders(self):
        # كانت ترمي NoReverseMatch لأن 'contact' غير معرّف
        self.assertEqual(self.client.get(reverse('password_reset_done')).status_code, 200)

    def test_rate_limited(self):
        for _ in range(5):
            self._request_reset('p0user@example.test')
        self.assertEqual(self._request_reset('p0user@example.test').status_code, 429)

    def test_email_failure_does_not_leak_exception(self):
        from unittest import mock
        with mock.patch('core.views.send_mail', side_effect=RuntimeError('smtp-secret-host')):
            resp = self._request_reset('p0user@example.test')
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, 'smtp-secret-host')

    def test_reset_links_are_not_tracked_by_analytics(self):
        self.client.get(reverse('password_reset_done'))
        self.assertFalse(PageView.objects.filter(url__contains='reset').exists())


@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class DeleteAccountTests(Phase0Base):
    def test_get_renders(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse('delete_account')).status_code, 200)

    def test_wrong_password_keeps_account(self):
        self.client.force_login(self.user)
        resp = self.client.post(reverse('delete_account'), {'password': 'wrong'})
        self.assertEqual(resp.status_code, 400)
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())

    def test_delete_keeps_posts_as_former_author(self):
        self.client.force_login(self.user)
        resp = self.client.post(reverse('delete_account'), {'password': PASSWORD})
        self.assertRedirects(resp, reverse('home'))
        self.assertFalse(User.objects.filter(pk=self.user.pk).exists())
        self.post.refresh_from_db()
        self.assertIsNone(self.post.author_id)
        self.assertEqual(self.post.author_name, 'كاتب سابق')
        page = self.client.get(self.post.get_absolute_url())
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'كاتب سابق')
        self.assertEqual(self.client.get('/feed/').status_code, 200)

    def test_last_superuser_cannot_delete_self(self):
        self.client.force_login(self.admin)
        resp = self.client.post(reverse('delete_account'), {'password': PASSWORD})
        self.assertEqual(resp.status_code, 400)
        self.assertTrue(User.objects.filter(pk=self.admin.pk).exists())

    def test_category_with_posts_is_protected(self):
        from django.db.models import ProtectedError
        with self.assertRaises(ProtectedError):
            self.cats['articles'].delete()


@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class XssAndPrivacyTests(Phase0Base):
    def test_grants_type_param_is_not_reflected(self):
        resp = self.client.get('/grants/', {'type': "';alert(1);'"})
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, 'alert(1)')

    def test_search_excerpt_is_escaped_and_stripped(self):
        post = Post.objects.create(
            title='عنوان بحث', category=self.cats['articles'], author=self.user, status=Post.Status.PUBLISHED,
            content='<p>x</p>', excerpt='مقدمة <script>alert(9)</script> نهاية',
        )
        self.assertNotIn('<script>', post.excerpt)
        # حتى لو دخلت قيمة خام بدون save() (UPDATE مباشر) يجب أن تُهرَّب
        Post.objects.filter(pk=post.pk).update(excerpt='<img src=x onerror=alert(1)>مقدمة')
        resp = self.client.get('/search/', {'q': 'عنوان'})
        self.assertNotContains(resp, '<img src=x')

    def test_commenter_email_not_public(self):
        Comment.objects.create(post=self.post, name='زائر', email='secret-visitor@example.test',
                               content='تعليق', is_approved=True)
        resp = self.client.get(self.post.get_absolute_url())
        self.assertContains(resp, 'تعليق')
        self.assertNotContains(resp, 'secret-visitor@example.test')


@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class ContactAndLegalPagesTests(Phase0Base):
    def test_pages_render(self):
        for name in ('contact', 'terms', 'privacy', 'about'):
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_contact_sends_mail_to_site_email(self):
        SiteSettings.objects.create(contact_email='inbox@example.test')
        resp = self.client.post(reverse('contact'), {
            'name': 'زائر', 'email': 'v@example.test', 'subject': 'استفسار', 'message': 'مرحبا', 'website': ''})
        self.assertRedirects(resp, reverse('contact'))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['inbox@example.test'])

    def test_honeypot_silently_drops(self):
        self.client.post(reverse('contact'), {
            'name': 'bot', 'email': 'b@example.test', 'subject': 's', 'message': 'm', 'website': 'http://spam'})
        self.assertEqual(len(mail.outbox), 0)

    def test_contact_rate_limited(self):
        data = {'name': 'a', 'email': 'a@example.test', 'subject': 's', 'message': 'm', 'website': ''}
        for _ in range(5):
            self.client.post(reverse('contact'), data)
        self.assertEqual(self.client.post(reverse('contact'), data).status_code, 429)

    def test_terms_in_sitemap(self):
        self.assertContains(self.client.get('/sitemap.xml'), '/terms/')

    def test_login_and_register_link_to_real_legal_pages(self):
        for url in ('/login/', '/register/'):
            html = self.client.get(url).content.decode()
            self.assertIn('href="/terms/"', html)
            self.assertIn('href="/privacy/"', html)


@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class AdCounterAbuseTests(Phase0Base):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        now = timezone.now()
        cls.placement = AdPlacement.objects.create(name='p', code='p0_slot', placement_type='sidebar')
        cls.ad = Advertisement.objects.create(
            title='إعلان', placement=cls.placement, ad_type='text', link='https://example.test/',
            start_date=now, end_date=now + timedelta(days=2))
        Advertisement.objects.filter(pk=cls.ad.pk).update(start_date=now - timedelta(days=1))

    def test_impression_is_post_only(self):
        self.assertEqual(self.client.get(f'/ads/impression/{self.ad.id}/').status_code, 405)

    def test_impression_counted_once_per_visitor(self):
        for _ in range(5):
            self.client.post(f'/ads/impression/{self.ad.id}/', HTTP_USER_AGENT='Mozilla/5.0 Chrome/120')
        self.ad.refresh_from_db()
        self.assertEqual(self.ad.impressions, 1)

    def test_click_counted_once_per_window(self):
        for _ in range(4):
            self.client.get(f'/ads/click/{self.ad.id}/', HTTP_USER_AGENT='Mozilla/5.0 Chrome/120')
        self.ad.refresh_from_db()
        self.assertEqual(self.ad.clicks, 1)

    def test_unknown_ad_is_404_not_500(self):
        self.assertEqual(self.client.post('/ads/impression/999999/').status_code, 404)
        self.assertEqual(self.client.get('/ads/click/999999/').status_code, 404)

    def test_public_feed_does_not_expose_html_code(self):
        Advertisement.objects.filter(pk=self.ad.pk).update(ad_type='html', html_code='<script>steal()</script>')
        body = self.client.get('/ads/api/feed/').content.decode()
        self.assertNotIn('steal()', body)

    def test_clean_with_missing_dates_is_validation_error_not_typeerror(self):
        from django.core.exceptions import ValidationError
        ad = Advertisement(title='x', placement=self.placement, ad_type='text', link='https://e.test/')
        with self.assertRaises(ValidationError):
            ad.full_clean()


@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class AdminPagesTests(Phase0Base):
    """كل changelist/add/change في الـ admin يجب أن يفتح (كانت صفحتا analytics تقعان عند وجود بيانات)."""

    def test_every_registered_model_admin_pages_open(self):
        session = VisitorSession.objects.create(ip_address='1.2.3.0')
        PageView.objects.create(session=session, url='/x/', title='x', time_spent=timedelta(seconds=5))
        RealTimeVisitor.objects.create(session=session, current_page='/x/', time_on_page=timedelta(seconds=5))
        SiteSettings.objects.create()
        self.client.force_login(self.admin)
        for model, model_admin in admin.site._registry.items():
            meta = model._meta
            if meta.app_label not in ('core', 'analytics', 'advertisements'):
                continue
            with self.subTest(model=meta.label):
                url = reverse(f'admin:{meta.app_label}_{meta.model_name}_changelist')
                resp = self.client.get(url)
                self.assertEqual(resp.status_code, 200, url)
                obj = model.objects.first()
                if obj is not None:
                    change = reverse(f'admin:{meta.app_label}_{meta.model_name}_change', args=[obj.pk])
                    self.assertEqual(self.client.get(change).status_code, 200, change)

    def test_arabic_slug_passes_model_validation(self):
        post = Post(title='مقال', slug='مقال-عربي-1', category=self.cats['articles'], author=self.user, content='x')
        post.full_clean()  # كان يفشل لأن SlugField بدون allow_unicode


@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class SiteSettingsFormTests(Phase0Base):
    def test_save_settings_roundtrip(self):
        SiteSettings.objects.create(site_name='قديم', contact_email='old@example.test')
        self.client.force_login(self.admin)
        page = self.client.get(reverse('control_settings'))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'name="site_name"')
        self.assertContains(page, 'name="contact_email"')
        resp = self.client.post(reverse('control_settings'), {
            'site_name': 'كنوز', 'contact_email': 'new@example.test', 'default_link_delay': 30,
            'allow_comments': 'on', 'require_comment_approval': 'on',
        })
        self.assertRedirects(resp, reverse('control_settings'))
        site = SiteSettings.objects.first()
        self.assertEqual((site.site_name, site.contact_email), ('كنوز', 'new@example.test'))


@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class SmokeAllNamedUrlsTests(Phase0Base):
    """GET على كل مسارات الموقع كزائر وكمدير: لا 500 ولا قوالب ناقصة."""

    PUBLIC = ['/', '/courses/', '/articles/', '/grants/', '/books/', '/search/?q=تجربة', '/about/', '/privacy/',
              '/terms/', '/contact/', '/advertise/', '/login/', '/register/', '/password-reset/',
              '/password-reset/done/', '/reset/done/', '/robots.txt', '/ads.txt', '/sitemap.xml', '/feed/', '/health']
    STAFF = ['/profile/', '/dashboard/', '/change-password/', '/delete-account/', '/create-post/', '/my-posts/',
             '/my-posts/comments/', '/content/dashboard/', '/staff/dashboard/', '/staff/posts/', '/staff/review/',
             '/control/dashboard/', '/control/settings/', '/control/users/', '/control/logs/', '/control/comments/',
             '/analytics/dashboard/', '/analytics/dashboard/simple/', '/analytics/dashboard/advanced/',
             '/analytics/countries/', '/analytics/time/', '/analytics/pages/', '/analytics/devices/',
             '/analytics/realtime/', '/analytics/visitors/', '/analytics/live.json', '/ads/report/']

    def test_public_urls(self):
        for url in self.PUBLIC:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_staff_urls(self):
        SiteSettings.objects.create()
        self.client.force_login(self.admin)
        urls = self.STAFF + [f'/edit-post/{self.post.id}/', f'/preview-post/{self.post.id}/']
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_reverse_every_template_url_name(self):
        """كل {% url 'name' %} في القوالب يجب أن يكون له مسار (كان 'contact' و'password_reset_complete' ناقصين)."""
        import glob
        import os
        from django.conf import settings
        from django.urls import NoReverseMatch
        names = set()
        for path in glob.glob(os.path.join(settings.BASE_DIR, 'templates', '**', '*.html'), recursive=True):
            with open(path, encoding='utf-8') as fh:
                names.update(re.findall(r"""\{%\s*url\s+['"]([\w:\-]+)['"]""", fh.read()))
        missing = []
        for name in sorted(names):
            if name.startswith('admin:') or name.startswith('blog'):
                continue
            try:
                reverse(name)
            except NoReverseMatch as exc:
                # أسماء بمعاملات تُرجع NoReverseMatch أيضاً؛ نميّز "غير معرّف" عن "ينقصه معامل"
                if 'is not a valid view function or pattern name' in str(exc):
                    missing.append(name)
        self.assertEqual(missing, [])


class UploadSizeTests(TestCase):
    def test_oversized_image_rejected(self):
        from django import forms
        from django.core.files.uploadedfile import SimpleUploadedFile
        from core.forms import check_image_size, MAX_UPLOAD_IMAGE_BYTES
        big = SimpleUploadedFile('big.jpg', b'0' * (MAX_UPLOAD_IMAGE_BYTES + 1), content_type='image/jpeg')
        with self.assertRaises(forms.ValidationError):
            check_image_size(big)
        ok = SimpleUploadedFile('ok.jpg', b'0' * 1024, content_type='image/jpeg')
        self.assertIs(check_image_size(ok), ok)
        self.assertIsNone(check_image_size(None))
