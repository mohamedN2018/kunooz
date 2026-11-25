"""اختبارات صفحات الحساب ولوحة المستخدم والمحرر والبريد (إعادة تصميم الواجهة v2)."""
import io
import re
from datetime import timedelta
import shutil
import tempfile

from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from core.models import Category, Comment, Post, PostRevision, Tag

PASSWORD = 'Pass-12345!'
NEW_PASSWORD = 'Brand-New-98765x'


def png_upload(name='pic.png', size=(60, 40), color='red'):
    buf = io.BytesIO()
    Image.new('RGB', size, color).save(buf, 'PNG')
    return SimpleUploadedFile(name, buf.getvalue(), content_type='image/png')


@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class AccountBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('ac_admin', 'acadmin@example.test', PASSWORD)
        cls.staff = User.objects.create_user('ac_staff', 'acstaff@example.test', PASSWORD, is_staff=True)
        cls.editor = User.objects.create_user('ac_editor', 'aceditor@example.test', PASSWORD)
        cls.editor.profile.is_content_editor = True
        cls.editor.profile.save()
        cls.reader = User.objects.create_user('ac_reader', 'acreader@example.test', PASSWORD)
        cls.cat = Category.objects.create(name='مقالات الحساب', category_type='articles')
        cls.cat2 = Category.objects.create(name='كورسات الحساب', category_type='courses')

    def setUp(self):
        cache.clear()
        self.media = tempfile.mkdtemp()
        override = self.settings(MEDIA_ROOT=self.media)
        override.enable()
        self.addCleanup(override.disable)
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)

    def make_post(self, author=None, status=Post.Status.DRAFT, title='منشور اختبار', **extra):
        extra.setdefault('category', self.cat)
        extra.setdefault('content', '<p>نص المنشور</p>')
        if status == Post.Status.PUBLISHED:
            extra.setdefault('publish_date', timezone.now() - timedelta(hours=1))
        return Post.objects.create(title=title, author=author or self.editor, status=status, **extra)

    def post_data(self, **over):
        data = {'title': 'عنوان جديد للاختبار', 'category': self.cat.pk, 'content': '<p>محتوى كافٍ</p>',
                'excerpt': 'ملخص قصير', 'status': 'draft', 'link_delay': 30, 'tags_input': 'بايثون، جانغو'}
        data.update(over)
        return data


# ====================================================================== صفحات المصادقة
class AuthPagesRenderTests(AccountBase):
    def test_public_auth_pages_render(self):
        for name in ('login', 'register', 'password_reset', 'password_reset_done', 'password_reset_complete'):
            resp = self.client.get(reverse(name))
            self.assertEqual(resp.status_code, 200, name)
            self.assertContains(resp, '<h1', count=1, msg_prefix=name)

    def test_register_page_has_contract_hooks(self):
        resp = self.client.get(reverse('register'))
        self.assertContains(resp, 'data-check-username')
        self.assertContains(resp, 'data-check-email')
        self.assertContains(resp, 'data-availability-for="id_username"')
        self.assertContains(resp, 'data-availability-for="id_email"')
        self.assertContains(resp, 'data-strength')
        self.assertContains(resp, 'data-strength-bar')
        self.assertContains(resp, 'data-strength-text')
        self.assertContains(resp, 'data-toggle-password="#id_password1"')
        self.assertContains(resp, reverse('terms'))
        self.assertContains(resp, reverse('privacy'))
        self.assertContains(resp, 'autocomplete="new-password"')

    def test_password_toggle_buttons_have_aria_labels(self):
        html = self.client.get(reverse('register')).content.decode()
        buttons = re.findall(r'<button[^>]*data-toggle-password[^>]*>', html)
        self.assertEqual(len(buttons), 2)
        for tag in buttons:
            self.assertIn('aria-label=', tag)

    def test_logout_page_and_flow(self):
        self.client.login(username='ac_reader', password=PASSWORD)
        resp = self.client.get(reverse('logout'))
        self.assertContains(resp, 'method="post"')
        resp = self.client.post(reverse('logout'))
        self.assertRedirects(resp, reverse('home'), fetch_redirect_response=False)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_logout_requires_login(self):
        self.assertEqual(self.client.get(reverse('logout')).status_code, 302)

    def test_change_password_and_delete_account_pages_render(self):
        self.client.login(username='ac_reader', password=PASSWORD)
        resp = self.client.get(reverse('change_password'))
        self.assertContains(resp, 'data-strength')
        self.assertContains(resp, 'data-toggle-password="#id_old_password"')
        resp = self.client.get(reverse('delete_account'))
        self.assertContains(resp, 'كاتب سابق')
        self.assertContains(resp, 'name="password"')

    def test_register_success_template_is_gone(self):
        from django.template import TemplateDoesNotExist
        from django.template.loader import get_template
        with self.assertRaises(TemplateDoesNotExist):
            get_template('auth/register_success.html')


class RegisterFlowTests(AccountBase):
    def test_register_creates_user_profile_and_logs_in(self):
        resp = self.client.post(reverse('register'), {
            'username': 'ac_newbie', 'email': 'newbie@example.test', 'first_name': 'علي', 'last_name': 'حسن',
            'password1': NEW_PASSWORD, 'password2': NEW_PASSWORD})
        self.assertRedirects(resp, reverse('home'), fetch_redirect_response=False)
        user = User.objects.get(username='ac_newbie')
        self.assertEqual(user.profile.full_name, 'علي حسن')
        self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)

    def test_register_errors_render_inline(self):
        resp = self.client.post(reverse('register'), {
            'username': 'ac_reader', 'email': 'acreader@example.test', 'password1': 'x', 'password2': 'y'})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'kz-error')
        self.assertContains(resp, 'هذا البريد الإلكتروني مستخدم بالفعل')
        self.assertFalse(User.objects.filter(username='ac_reader', email='').exists())

    def test_availability_endpoints(self):
        ajax = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}
        self.assertEqual(self.client.get(reverse('check_username'), {'username': 'AC_READER'}, **ajax).json(), {'exists': True})
        self.assertEqual(self.client.get(reverse('check_username'), {'username': 'nobody_here'}, **ajax).json(), {'exists': False})
        self.assertEqual(self.client.get(reverse('check_email'), {'email': 'acreader@example.test'}, **ajax).json(), {'exists': True})
        self.assertEqual(self.client.get(reverse('check_email'), {'email': 'free@example.test'}, **ajax).json(), {'exists': False})
        self.assertIn('error', self.client.get(reverse('check_username'), {'username': 'x'}).json())

    def test_authenticated_user_is_redirected_from_register(self):
        self.client.login(username='ac_reader', password=PASSWORD)
        self.assertEqual(self.client.get(reverse('register')).status_code, 302)


class LoginFlowTests(AccountBase):
    def test_login_keeps_next_hidden_input(self):
        resp = self.client.get(reverse('login') + '?next=/dashboard/')
        self.assertContains(resp, '<input type="hidden" name="next" value="/dashboard/">', html=True)

    def test_login_redirects_to_next(self):
        resp = self.client.post(reverse('login'), {'username': 'ac_reader', 'password': PASSWORD, 'next': '/dashboard/'})
        self.assertRedirects(resp, '/dashboard/', fetch_redirect_response=False)

    def test_login_rejects_external_next(self):
        resp = self.client.post(reverse('login'), {'username': 'ac_reader', 'password': PASSWORD, 'next': 'https://evil.example/'})
        self.assertRedirects(resp, reverse('home'), fetch_redirect_response=False)

    def test_remember_me_checkbox_controls_session_expiry(self):
        self.client.post(reverse('login'), {'username': 'ac_reader', 'password': PASSWORD})
        self.assertTrue(self.client.session.get_expire_at_browser_close())
        self.client.logout()
        self.client.post(reverse('login'), {'username': 'ac_reader', 'password': PASSWORD, 'remember_me': 'on'})
        self.assertFalse(self.client.session.get_expire_at_browser_close())

    def test_failed_login_shows_alert_and_keeps_next(self):
        resp = self.client.post(reverse('login'), {'username': 'ac_reader', 'password': 'wrong', 'next': '/my-posts/'})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'role="alert"')
        self.assertContains(resp, 'value="/my-posts/"')

    def test_login_page_links_to_register_and_reset(self):
        resp = self.client.get(reverse('login'))
        self.assertContains(resp, reverse('register'))
        self.assertContains(resp, reverse('password_reset'))
        self.assertContains(resp, 'name="remember_me"')


class PasswordFlowTests(AccountBase):
    def test_change_password(self):
        self.client.login(username='ac_reader', password=PASSWORD)
        resp = self.client.post(reverse('change_password'), {
            'old_password': PASSWORD, 'new_password1': NEW_PASSWORD, 'new_password2': NEW_PASSWORD})
        self.assertRedirects(resp, reverse('profile'), fetch_redirect_response=False)
        self.reader.refresh_from_db()
        self.assertTrue(self.reader.check_password(NEW_PASSWORD))
        # الجلسة باقية بعد التغيير
        self.assertEqual(self.client.get(reverse('profile')).status_code, 200)

    def test_change_password_wrong_old_shows_error(self):
        self.client.login(username='ac_reader', password=PASSWORD)
        resp = self.client.post(reverse('change_password'), {
            'old_password': 'nope', 'new_password1': NEW_PASSWORD, 'new_password2': NEW_PASSWORD})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'kz-error')
        self.reader.refresh_from_db()
        self.assertTrue(self.reader.check_password(PASSWORD))

    def test_reset_confirm_invalid_and_valid_states(self):
        resp = self.client.get(reverse('password_reset_confirm', args=['bad', 'bad-token']))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'الرابط غير صالح')
        self.assertContains(resp, reverse('password_reset'))
        self.assertNotContains(resp, 'name="new_password1"')

        self.client.post(reverse('password_reset'), {'email': 'acreader@example.test'})
        link = re.search(r'https?://testserver(/reset/[^\s]+/)', mail.outbox[0].body).group(1)
        resp = self.client.get(link)
        self.assertContains(resp, 'name="new_password1"')
        self.assertContains(resp, 'data-strength')
        self.assertContains(resp, 'kz-input')   # النموذج منسّق بالكلاسات الدلالية

    def test_reset_confirm_mismatch_keeps_form(self):
        self.client.post(reverse('password_reset'), {'email': 'acreader@example.test'})
        link = re.search(r'https?://testserver(/reset/[^\s]+/)', mail.outbox[0].body).group(1)
        resp = self.client.post(link, {'new_password1': NEW_PASSWORD, 'new_password2': NEW_PASSWORD + 'x'})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'kz-error')

    def test_reset_done_page_mentions_expiry(self):
        resp = self.client.post(reverse('password_reset'), {'email': 'acreader@example.test'})
        self.assertContains(resp, 'الرابط صالح لمدة 3 أيام')


class PasswordResetEmailTests(AccountBase):
    def _send(self):
        self.client.post(reverse('password_reset'), {'email': 'acreader@example.test'})
        self.assertEqual(len(mail.outbox), 1)
        return mail.outbox[0]

    def test_html_email_contains_link_once_as_href_and_once_as_text(self):
        msg = self._send()
        html = msg.alternatives[0][0]
        link = re.search(r'https?://testserver/reset/[^\s"<]+/', msg.body).group(0)
        self.assertEqual(html.count('href="%s"' % link), 2)    # الزر + الرابط الاحتياطي
        self.assertEqual(msg.body.count(link), 1)              # النسخة النصية تحوي الرابط مرة واحدة
        self.assertEqual(len(re.findall(r'<a ', html)), 2)

    def test_html_email_is_rtl_table_based_and_client_safe(self):
        html = self._send().alternatives[0][0]
        self.assertIn('dir="rtl"', html)
        self.assertIn('<table', html)
        self.assertNotIn('<script', html)
        self.assertNotIn('fonts.googleapis', html)
        self.assertNotIn('@import', html)
        self.assertNotIn('fa-', html)
        self.assertLessEqual(len(html.splitlines()), 120)

    def test_expiry_note_is_computed_from_settings(self):
        self.assertIn('3 أيام', self._send().alternatives[0][0])
        mail.outbox.clear()
        cache.clear()
        with self.settings(PASSWORD_RESET_TIMEOUT=86400):
            self.assertIn('يوم واحد', self._send().alternatives[0][0])
        mail.outbox.clear()
        cache.clear()
        with self.settings(PASSWORD_RESET_TIMEOUT=86400 * 7):
            self.assertIn('7 أيام', self._send().alternatives[0][0])


class DeleteAccountTests(AccountBase):
    def test_wrong_password_keeps_account(self):
        self.client.login(username='ac_reader', password=PASSWORD)
        resp = self.client.post(reverse('delete_account'), {'password': 'wrong'})
        self.assertEqual(resp.status_code, 400)
        self.assertTrue(User.objects.filter(pk=self.reader.pk).exists())

    def test_delete_keeps_posts_as_former_author(self):
        post = self.make_post(author=self.editor, status=Post.Status.PUBLISHED)
        self.client.login(username='ac_editor', password=PASSWORD)
        resp = self.client.post(reverse('delete_account'), {'password': PASSWORD})
        self.assertRedirects(resp, reverse('home'), fetch_redirect_response=False)
        post.refresh_from_db()
        self.assertIsNone(post.author)
        self.assertEqual(post.author_name, 'كاتب سابق')


# ====================================================================== الملف الشخصي
class ProfileTests(AccountBase):
    def test_requires_login(self):
        self.assertEqual(self.client.get(reverse('profile')).status_code, 302)

    def test_profile_renders_tabs_without_fake_controls(self):
        self.make_post(status=Post.Status.PUBLISHED)
        self.client.login(username='ac_editor', password=PASSWORD)
        resp = self.client.get(reverse('profile') + '?tab=security')
        self.assertContains(resp, 'data-tabs')
        for tab in ('info', 'posts', 'activity', 'security'):
            self.assertContains(resp, 'id="tab-%s"' % tab)
            self.assertContains(resp, 'id="panel-%s"' % tab)
        self.assertContains(resp, reverse('delete_account'))
        self.assertContains(resp, reverse('change_password'))
        self.assertContains(resp, 'enctype="multipart/form-data"')
        for fake in ('divisibleby', 'الجلسات النشطة', 'تصدير', 'شارة'):
            self.assertNotContains(resp, fake)

    def test_profile_without_image_uses_initial_letter_not_missing_file(self):
        self.client.login(username='ac_reader', password=PASSWORD)
        html = self.client.get(reverse('profile')).content.decode()
        self.assertIn('kz-avatar', html)
        self.assertNotIn('default-avatar', html)
        self.assertNotIn('default_avatar', html)

    def test_regular_user_has_no_posts_tab(self):
        self.client.login(username='ac_reader', password=PASSWORD)
        self.assertNotContains(self.client.get(reverse('profile')), 'id="tab-posts"')

    def test_profile_update_with_image(self):
        self.client.login(username='ac_reader', password=PASSWORD)
        resp = self.client.post(reverse('profile'), {
            'full_name': 'اسم كامل', 'bio': 'نبذة', 'phone': '0100', 'birth_date': '1990-05-04',
            'profile_image': png_upload()})
        self.assertRedirects(resp, reverse('profile'), fetch_redirect_response=False)
        profile = self.reader.profile
        profile.refresh_from_db()
        self.assertEqual(profile.full_name, 'اسم كامل')
        self.assertEqual(str(profile.birth_date), '1990-05-04')
        self.assertTrue(profile.profile_image.name.startswith('profile_images/'))
        html = self.client.get(reverse('profile')).content.decode()
        self.assertIn(profile.profile_image.url, html)

    def test_profile_rejects_oversized_or_fake_image(self):
        self.client.login(username='ac_reader', password=PASSWORD)
        fake = SimpleUploadedFile('x.png', b'<?php echo 1; ?>', content_type='image/png')
        resp = self.client.post(reverse('profile'), {'full_name': 'س', 'profile_image': fake})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'kz-error')

    def test_clear_profile_image(self):
        self.client.login(username='ac_reader', password=PASSWORD)
        self.client.post(reverse('profile'), {'full_name': 'س', 'profile_image': png_upload()})
        self.client.post(reverse('profile'), {'full_name': 'س', 'profile_image-clear': 'on'})
        self.reader.profile.refresh_from_db()
        self.assertFalse(self.reader.profile.profile_image)

    def test_posts_tab_links_draft_to_preview_not_public(self):
        draft = self.make_post(status=Post.Status.DRAFT, title='مسودة خاصة جداً')
        self.client.login(username='ac_editor', password=PASSWORD)
        html = self.client.get(reverse('profile') + '?tab=posts').content.decode()
        self.assertIn(reverse('post_preview', args=[draft.pk]), html)
        self.assertNotIn(reverse('post_detail', args=[draft.slug]), html)


# ====================================================================== لوحة المستخدم
class UserAreaTests(AccountBase):
    def test_dashboard_renders_for_reader_and_editor(self):
        self.client.login(username='ac_reader', password=PASSWORD)
        resp = self.client.get(reverse('dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, reverse('courses'))
        self.client.login(username='ac_editor', password=PASSWORD)
        self.make_post(status=Post.Status.PUBLISHED, views=5)
        self.make_post(status=Post.Status.DRAFT, title='مسودة')
        resp = self.client.get(reverse('dashboard'))
        self.assertContains(resp, 'class="kz-card kz-stat"', count=4)
        self.assertEqual(resp.context['total_posts'], 2)
        self.assertEqual(resp.context['draft_posts'], 1)

    def test_dashboard_draft_links_go_to_preview(self):
        draft = self.make_post(status=Post.Status.DRAFT, title='مسودة اللوحة')
        self.client.login(username='ac_editor', password=PASSWORD)
        html = self.client.get(reverse('dashboard')).content.decode()
        self.assertIn(reverse('post_preview', args=[draft.pk]), html)
        self.assertNotIn(reverse('post_detail', args=[draft.slug]), html)

    def test_my_posts_filters_and_paginates(self):
        for i in range(14):
            self.make_post(status=Post.Status.PUBLISHED, title='منشور %d' % i)
        self.make_post(status=Post.Status.DRAFT, title='مسودة وحيدة')
        self.client.login(username='ac_editor', password=PASSWORD)
        resp = self.client.get(reverse('my_posts'))
        self.assertEqual(len(resp.context['posts']), 12)
        self.assertContains(resp, 'kz-pager')
        resp = self.client.get(reverse('my_posts'), {'status': 'draft'})
        self.assertEqual([p.title for p in resp.context['posts']], ['مسودة وحيدة'])
        self.assertEqual(resp.context['active_status'], 'draft')
        self.assertEqual(self.client.get(reverse('my_posts'), {'status': 'bogus'}).context['active_status'], '')

    def test_my_posts_row_actions_use_post_forms_with_confirm(self):
        draft = self.make_post(status=Post.Status.DRAFT)
        pub = self.make_post(status=Post.Status.PUBLISHED, title='منشور عام')
        self.client.login(username='ac_editor', password=PASSWORD)
        html = self.client.get(reverse('my_posts')).content.decode()
        self.assertIn('action="%s"' % reverse('delete_post', args=[draft.pk]), html)
        self.assertEqual(html.count('data-confirm='), 2)
        self.assertIn(reverse('post_preview', args=[draft.pk]), html)
        self.assertNotIn('href="%s"' % reverse('post_detail', args=[draft.slug]), html)
        self.assertIn('href="%s"' % reverse('post_detail', args=[pub.slug]), html)
        # الحذف بـ POST فقط
        self.assertEqual(self.client.get(reverse('delete_post', args=[draft.pk])).status_code, 403)
        resp = self.client.post(reverse('delete_post', args=[draft.pk]))
        self.assertRedirects(resp, reverse('my_posts'), fetch_redirect_response=False)
        self.assertFalse(Post.objects.filter(pk=draft.pk).exists())

    def test_my_posts_empty_state(self):
        self.client.login(username='ac_staff', password=PASSWORD)
        self.assertContains(self.client.get(reverse('my_posts')), 'لم تكتب أي منشور بعد')

    def test_my_comments_renders_with_stats_and_approve_form(self):
        post = self.make_post(author=self.staff, status=Post.Status.PUBLISHED)
        Comment.objects.create(post=post, name='قارئ', email='r@example.test', content='جميل', is_approved=True)
        pending = Comment.objects.create(post=post, name='آخر', email='o@example.test', content='قيد الانتظار')
        self.client.login(username='ac_staff', password=PASSWORD)
        resp = self.client.get(reverse('my_comments'))
        self.assertContains(resp, 'class="kz-card kz-stat"', count=3)
        self.assertContains(resp, reverse('control_comment_approve', args=[pending.pk]))
        self.assertContains(resp, 'قيد الانتظار')

    def test_my_comments_denied_for_plain_reader(self):
        self.client.login(username='ac_reader', password=PASSWORD)
        self.assertRedirects(self.client.get(reverse('my_comments')), reverse('dashboard'), fetch_redirect_response=False)

    def test_user_area_pages_are_noindex_and_have_one_h1(self):
        self.client.login(username='ac_editor', password=PASSWORD)
        for name in ('dashboard', 'my_posts', 'profile', 'my_comments', 'create_post'):
            resp = self.client.get(reverse(name))
            self.assertContains(resp, 'noindex', msg_prefix=name)
            self.assertContains(resp, '<h1', count=1, msg_prefix=name)


# ====================================================================== المحرر
class EditorTests(AccountBase):
    def setUp(self):
        super().setUp()
        self.client.login(username='ac_editor', password=PASSWORD)

    def test_create_page_keeps_every_contract(self):
        resp = self.client.get(reverse('create_post'))
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()
        self.assertIn('id="postForm"', html)
        self.assertIn('enctype="multipart/form-data"', html)
        self.assertIn('csrfmiddlewaretoken', html)
        for field in ('title', 'category', 'featured_image', 'image', 'status', 'publish_date', 'tags_input', 'deadline',
                      'excerpt', 'content', 'seo_title', 'seo_description', 'seo_keywords', 'link', 'link_delay'):
            self.assertIn('id="id_%s"' % field, html, field)
        self.assertIn('data-rich-editor', html)
        self.assertIn('vendor/jodit/jodit.min.js', html)
        self.assertIn('js/post-editor.js', html)
        self.assertIn('data-tabs', html)
        for tab in ('basic', 'content', 'seo', 'advanced'):
            self.assertIn('id="panel-%s"' % tab, html)
        self.assertIn('data-seo-preview-title', html)
        self.assertEqual(len(re.findall(r'data-counter-for="id_(?:title|excerpt|seo_title|seo_description)"', html)), 4)
        self.assertIn('id="preview-featured"', html)
        self.assertNotIn('blocks_data', html)
        self.assertNotIn(' onclick=', html)
        self.assertNotIn(' onsubmit=', html)

    def test_edit_and_create_share_one_partial(self):
        post = self.make_post()
        self.assertTemplateUsed(self.client.get(reverse('create_post')), 'posts/_editor_form.html')
        resp = self.client.get(reverse('edit_post', args=[post.pk]))
        self.assertTemplateUsed(resp, 'posts/_editor_form.html')
        self.assertContains(resp, 'id="revisions"')

    def test_buttons_present_for_publisher_on_create(self):
        html = self.client.get(reverse('create_post')).content.decode()
        for name in ('save_draft', 'submit_review', 'publish_now'):
            self.assertIn('name="%s"' % name, html)
        self.assertLess(html.index('name="save_draft"'), html.index('name="publish_now"'))   # الإرسال الضمني = مسودة

    def test_publish_button_hidden_when_review_required(self):
        with self.settings(REQUIRE_EDITOR_REVIEW=True):
            html = self.client.get(reverse('create_post')).content.decode()
        self.assertNotIn('name="publish_now"', html)
        self.assertIn('name="submit_review"', html)

    def test_create_save_draft(self):
        resp = self.client.post(reverse('create_post'), self.post_data(save_draft=''))
        post = Post.objects.get(title='عنوان جديد للاختبار')
        self.assertRedirects(resp, reverse('edit_post', args=[post.pk]), fetch_redirect_response=False)
        self.assertEqual(post.status, Post.Status.DRAFT)
        self.assertEqual(post.author, self.editor)
        self.assertEqual(sorted(post.tags.values_list('name', flat=True)), ['بايثون', 'جانغو'])

    def test_create_submit_review(self):
        self.client.post(reverse('create_post'), self.post_data(submit_review=''))
        self.assertEqual(Post.objects.get(title='عنوان جديد للاختبار').status, Post.Status.REVIEW)

    def test_create_publish_now(self):
        resp = self.client.post(reverse('create_post'), self.post_data(publish_now=''))
        post = Post.objects.get(title='عنوان جديد للاختبار')
        self.assertEqual(post.status, Post.Status.PUBLISHED)
        self.assertIsNotNone(post.publish_date)
        self.assertRedirects(resp, reverse('post_detail', args=[post.slug]), fetch_redirect_response=False)

    def test_publish_now_becomes_review_when_review_required(self):
        with self.settings(REQUIRE_EDITOR_REVIEW=True):
            self.client.post(reverse('create_post'), self.post_data(publish_now=''))
        self.assertEqual(Post.objects.get(title='عنوان جديد للاختبار').status, Post.Status.REVIEW)

    def test_create_with_images_and_validation_errors(self):
        resp = self.client.post(reverse('create_post'), self.post_data(save_draft='', featured_image=png_upload('f.png')))
        post = Post.objects.get(title='عنوان جديد للاختبار')
        self.assertTrue(post.featured_image.name.startswith('posts/featured/'))
        resp = self.client.post(reverse('create_post'), self.post_data(title='', save_draft=''))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'data-focus-field="id_title"')    # ملخص الأخطاء برابط للحقل
        self.assertContains(resp, 'role="alert"')
        self.assertEqual(Post.objects.filter(title='').count(), 0)

    def test_edit_save_changes_keeps_published(self):
        post = self.make_post(status=Post.Status.PUBLISHED)
        html = self.client.get(reverse('edit_post', args=[post.pk])).content.decode()
        self.assertIn('name="save_changes"', html)
        self.assertNotIn('name="publish_now"', html)
        resp = self.client.post(reverse('edit_post', args=[post.pk]), self.post_data(title='عنوان معدّل', status='published', save_changes=''))
        post.refresh_from_db()
        self.assertEqual(post.status, Post.Status.PUBLISHED)
        self.assertEqual(post.title, 'عنوان معدّل')
        self.assertRedirects(resp, reverse('post_detail', args=[post.slug]), fetch_redirect_response=False)
        self.assertEqual(PostRevision.objects.filter(post=post).count(), 1)

    def test_edit_each_submit_button(self):
        post = self.make_post(status=Post.Status.PUBLISHED)
        url = reverse('edit_post', args=[post.pk])
        self.client.post(url, self.post_data(save_draft=''))
        post.refresh_from_db()
        self.assertEqual(post.status, Post.Status.DRAFT)
        self.client.post(url, self.post_data(submit_review=''))
        post.refresh_from_db()
        self.assertEqual(post.status, Post.Status.REVIEW)
        self.client.post(url, self.post_data(publish_now=''))
        post.refresh_from_db()
        self.assertEqual(post.status, Post.Status.PUBLISHED)

    def test_edit_draft_preview_link_not_public(self):
        post = self.make_post(status=Post.Status.DRAFT)
        html = self.client.get(reverse('edit_post', args=[post.pk])).content.decode()
        self.assertIn(reverse('post_preview', args=[post.pk]), html)
        self.assertNotIn('href="%s"' % reverse('post_detail', args=[post.slug]), html)
        self.assertIn('name="publish_now"', html)
        self.assertNotIn('name="save_changes"', html)

    def test_revisions_listed_with_restore_post_forms(self):
        post = self.make_post(title='نسخة أولى')
        self.client.post(reverse('edit_post', args=[post.pk]), self.post_data(title='نسخة ثانية', save_draft=''))
        resp = self.client.get(reverse('edit_post', args=[post.pk]))
        rev = PostRevision.objects.get(post=post)
        html = resp.content.decode()
        self.assertIn('action="%s"' % reverse('restore_revision', args=[post.pk, rev.pk]), html)
        self.assertIn('data-confirm="استرجاع هذه النسخة', html)
        resp = self.client.post(reverse('restore_revision', args=[post.pk, rev.pk]))
        self.assertRedirects(resp, reverse('edit_post', args=[post.pk]), fetch_redirect_response=False)
        post.refresh_from_db()
        self.assertEqual(post.title, 'نسخة أولى')

    def test_reader_cannot_open_editor(self):
        self.client.logout()
        self.client.login(username='ac_reader', password=PASSWORD)
        self.assertEqual(self.client.get(reverse('create_post')).status_code, 302)

    def test_jodit_theme_follows_site_theme_contract(self):
        js = open('static/js/post-editor.js', encoding='utf-8').read()
        css = open('static/css/post-editor.css', encoding='utf-8').read()
        self.assertIn('window.initPostEditors', js)
        self.assertIn('joditEditor', js)
        self.assertIn('kz:theme', js)
        self.assertIn("classList.contains('dark')", js)
        self.assertNotIn('toolbarStickyOffset: 70', js)
        self.assertIn('--kz-surface', css)
