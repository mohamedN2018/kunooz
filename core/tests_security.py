"""اختبارات انحدار لنتائج المراجعة الأمنية (ملكية المنشورات، حدود المحاولات، تزوير الترويسات، الإعلانات)."""
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import RequestFactory, TestCase, override_settings

from . import ratelimit
from .models import Category, Post, PostRevision, SiteSettings, sanitize_html


def make_editor(name):
    user = User.objects.create_user(name, password='Pass-12345!x')
    user.profile.is_content_editor = True
    user.profile.save()
    return user


@override_settings(ALLOWED_HOSTS=['*'])
class PostOwnershipTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = User.objects.create_superuser('boss', 'boss@example.test', 'Pass-12345!x')
        self.editor = make_editor('editor1')
        cat = Category.objects.create(name='مقالات', category_type='articles')
        self.post = Post.objects.create(title='أصلي', slug='original', content='<p>نص</p>', category=cat,
                                        author=self.owner, status='published')
        self.private = Post.objects.create(title='خاص', slug='private-x', content='<p>سر</p>', category=cat,
                                           author=self.owner, status='private')

    def test_editor_cannot_edit_or_preview_others_posts(self):
        self.client.force_login(self.editor)
        self.assertEqual(self.client.get(f'/edit-post/{self.post.id}/').status_code, 403)
        r = self.client.post(f'/edit-post/{self.post.id}/', {'title': 'Defaced', 'content': '<p>x</p>',
                                                             'category': self.post.category_id, 'publish_now': '1'})
        self.assertEqual(r.status_code, 403)
        self.post.refresh_from_db()
        self.assertEqual(self.post.title, 'أصلي')
        self.assertEqual(self.client.get(f'/preview-post/{self.private.id}/').status_code, 403)

    def test_editor_cannot_restore_revision_of_others_post(self):
        rev = PostRevision.snapshot(self.post, self.owner)
        self.client.force_login(self.editor)
        r = self.client.post(f'/edit-post/{self.post.id}/restore/{rev.id}/')
        self.assertEqual(r.status_code, 403)

    def test_staff_can_still_edit_any_post(self):
        staff = User.objects.create_user('staff1', password='Pass-12345!x', is_staff=True)
        staff.profile.is_content_editor = True
        staff.profile.save()
        self.client.force_login(staff)
        self.assertEqual(self.client.get(f'/edit-post/{self.post.id}/').status_code, 200)

    @override_settings(REQUIRE_EDITOR_REVIEW=True)
    def test_restore_revision_goes_back_to_review_when_editor_cannot_publish(self):
        mine = Post.objects.create(title='لي', slug='mine', content='<p>مراجَع</p>', category=self.post.category,
                                   author=self.editor, status='published')
        mine.content = '<p>غير مراجَع</p>'
        rev = PostRevision.snapshot(mine, self.editor)
        self.client.force_login(self.editor)
        self.client.post(f'/edit-post/{mine.id}/restore/{rev.id}/')
        mine.refresh_from_db()
        self.assertEqual(mine.status, 'review')


@override_settings(ALLOWED_HOSTS=['*'])
class ThrottleTests(TestCase):
    def setUp(self):
        cache.clear()
        User.objects.create_user('victim', 'victim@example.test', 'Right-Pass-1!')
        User.objects.create_user('attacker', 'att@example.test', 'Att-Pass-1!')

    def test_successful_login_does_not_reset_ip_counter(self):
        for _ in range(9):
            self.client.post('/login/', {'username': 'victim', 'password': 'wrong'})
        self.client.post('/login/', {'username': 'attacker', 'password': 'Att-Pass-1!'})
        self.client.logout()
        self.client.post('/login/', {'username': 'victim', 'password': 'wrong'})
        r = self.client.post('/login/', {'username': 'victim', 'password': 'wrong'})
        self.assertEqual(r.status_code, 429)

    def test_username_counter_survives_ip_rotation(self):
        for i in range(10):
            self.client.post('/login/', {'username': 'victim', 'password': 'wrong'}, REMOTE_ADDR=f'10.1.0.{i + 1}')
        r = self.client.post('/login/', {'username': 'victim', 'password': 'Right-Pass-1!'}, REMOTE_ADDR='10.1.0.99')
        self.assertEqual(r.status_code, 429)

    def test_spoofed_forwarded_for_prefix_is_ignored(self):
        rf = RequestFactory()
        req = rf.get('/', HTTP_X_FORWARDED_FOR='1.2.3.4, 9.9.9.9', REMOTE_ADDR='172.18.0.2')
        self.assertEqual(ratelimit.client_ip(req), '9.9.9.9')
        with self.settings(TRUSTED_PROXY_HOPS=2):
            self.assertEqual(ratelimit.client_ip(req), '1.2.3.4')
        self.assertEqual(ratelimit.client_ip(rf.get('/', REMOTE_ADDR='172.18.0.2')), '172.18.0.2')

    def test_availability_endpoints_are_rate_limited(self):
        codes = [self.client.get('/check-email/', {'email': f'a{i}@example.test'},
                                 HTTP_X_REQUESTED_WITH='XMLHttpRequest').status_code for i in range(35)]
        self.assertEqual(codes[0], 200)
        self.assertEqual(codes[-1], 429)

    def test_admin_login_is_rate_limited(self):
        codes = [self.client.post('/admin/login/', {'username': 'victim', 'password': 'wrong'}).status_code
                 for _ in range(12)]
        self.assertEqual(codes[-1], 429)

    def test_register_rejects_case_variant_email(self):
        r = self.client.post('/register/', {'username': 'newbie', 'email': 'VICTIM@example.test',
                                            'password1': 'Zx-Long-Pass-91!', 'password2': 'Zx-Long-Pass-91!'})
        self.assertFalse(User.objects.filter(username='newbie').exists(), r.status_code)

    def test_nul_byte_is_rejected_early(self):
        self.assertEqual(self.client.get('/search/?category=%00').status_code, 400)


class SanitizerClassTests(TestCase):
    def test_site_layout_classes_are_stripped_but_editor_classes_kept(self):
        out = sanitize_html('<p class="fixed inset-0 z-[300]">x</p><p class="jodit-foo">y</p>')
        self.assertNotIn('fixed', out)
        self.assertIn('jodit-foo', out)


@override_settings(ALLOWED_HOSTS=['*'])
class AdsOnSensitivePagesTests(TestCase):
    def setUp(self):
        cache.clear()
        site = SiteSettings.objects.first() or SiteSettings()
        site.ads_enabled = True
        site.adsense_client = 'ca-pub-0000000000000000'
        site.save()
        cache.clear()

    def test_adsense_loader_only_on_public_content_pages(self):
        self.assertIn('adsbygoogle.js', self.client.get('/').content.decode())
        for url in ('/login/', '/register/', '/password-reset/'):
            self.assertNotIn('adsbygoogle.js', self.client.get(url).content.decode(), url)
        admin = User.objects.create_superuser('root2', 'r@example.test', 'Pass-12345!x')
        self.client.force_login(admin)
        for url in ('/profile/', '/control/dashboard/', '/change-password/'):
            self.assertNotIn('adsbygoogle.js', self.client.get(url).content.decode(), url)
