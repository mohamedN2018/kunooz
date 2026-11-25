"""اختبارات الصفحات العامة بعد إعادة التصميم: المنشور، البحث، الصفحات الثابتة، صفحات الأخطاء."""
import re
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import AnonymousUser, User
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.template.loader import render_to_string
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from advertisements.models import Advertisement, AdPlacement
from analytics.models import PageView, VisitorSession
from core import views
from core.models import Category, Comment, Post, SiteSettings, Tag

PASSWORD = 'Pass-12345!'
SECRET_EMAIL = 'secret-commenter@example.test'
LONG_CONTENT = (
    '<h2>مقدمة</h2><p>نص عربي طويل.</p><h2>القسم الثاني</h2><p>English paragraph (mixed) مع عربي.</p>'
    '<h3>تفصيل</h3><ul><li>بند</li></ul><h2>الخاتمة</h2><p>نهاية.</p>'
)


@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class PublicBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('pp_admin', 'ppadmin@example.test', PASSWORD)
        cls.author = User.objects.create_user('pp_author', 'ppauthor@example.test', PASSWORD, first_name='سارة')
        cls.cats = {t: Category.objects.create(name=l, category_type=t) for t, l in Category.CATEGORY_TYPES}

    def setUp(self):
        cache.clear()

    def make_post(self, kind='articles', title='مقال تجريبي', **extra):
        extra.setdefault('status', Post.Status.PUBLISHED)
        extra.setdefault('content', LONG_CONTENT)
        extra.setdefault('author', self.author)
        return Post.objects.create(title=title, category=self.cats[kind], **extra)


# ======================================================================== صفحة المنشور
class PostDetailTests(PublicBase):
    def test_renders_core_structure(self):
        post = self.make_post(excerpt='ملخص قصير للمنشور', views=7)
        resp = self.client.get(post.get_absolute_url())
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, '<h1', count=1)
        self.assertContains(resp, 'data-article')
        self.assertContains(resp, 'kz-prose')
        self.assertContains(resp, 'data-toc')
        self.assertContains(resp, 'data-toc-list')
        self.assertContains(resp, 'data-read-progress')
        self.assertContains(resp, 'ملخص قصير للمنشور')
        self.assertContains(resp, 'دقيقة قراءة')
        self.assertContains(resp, 'data-scene="article"')
        self.assertContains(resp, 'data-scene-tone="articles"')
        # view-transition: أسماء مطابقة لبطاقة القائمة
        self.assertContains(resp, f'--vt-name:title-{post.pk}')
        # محتوى المنشور يصل مع dir=auto (bidi) ولا يُهرَّب
        self.assertContains(resp, '<h2 dir="auto">مقدمة</h2>', html=False)

    def test_meta_og_twitter_and_jsonld_preserved(self):
        post = self.make_post(seo_title='عنوان سيو', seo_description='وصف سيو', publish_date=timezone.now())
        body = self.client.get(post.get_absolute_url()).content.decode()
        self.assertIn('<title>عنوان سيو - كنوز</title>', body)
        for needle in ('property="og:type" content="article"', 'name="twitter:card"', 'rel="canonical"',
                       'property="article:published_time"', 'name="description" content="وصف سيو"'):
            self.assertIn(needle, body, needle)
        import json
        blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', body, re.S)
        types = [json.loads(b)['@type'] for b in blocks]
        self.assertIn('Article', types)
        self.assertIn('BreadcrumbList', types)
        self.assertEqual(body.count('<h1'), 1)

    def test_breadcrumb_and_share_use_absolute_url(self):
        post = self.make_post()
        body = self.client.get(post.get_absolute_url()).content.decode()
        self.assertIn('aria-label="مسار التنقل"', body)
        self.assertIn(f'href="{reverse("articles")}"', body)
        self.assertIn(f'data-copy="https://{settings.MAIN_DOMAIN}{post.get_absolute_url()}"', body)
        self.assertNotIn('onclick=', body)

    # ---------- التعليقات
    def test_comment_form_markup(self):
        post = self.make_post()
        body = self.client.get(post.get_absolute_url()).content.decode()
        self.assertIn('id="comments"', body)
        self.assertIn('name="comment_form" value="1"', body)
        self.assertRegex(body, r'class="kz-hp"[^>]*aria-hidden="true"')
        self.assertRegex(body, r'<input type="text" id="id_website" name="website" tabindex="-1" autocomplete="off">')
        for field in ('name', 'email', 'content'):
            self.assertRegex(body, rf'<label for="id_{field}"', field)
            self.assertRegex(body, rf'id="id_{field}"', field)
        self.assertIn('data-counter', body)
        self.assertIn('data-counter-for="id_content"', body)
        self.assertIn('csrfmiddlewaretoken', body)

    def test_comment_list_never_leaks_email(self):
        post = self.make_post()
        Comment.objects.create(post=post, name='زائر كريم', email=SECRET_EMAIL, content='تعليق **ظاهر**\nسطر ثان', is_approved=True)
        Comment.objects.create(post=post, name='غير معتمد', email='hidden@example.test', content='نص-غير-معتمد-سري', is_approved=False)
        resp = self.client.get(post.get_absolute_url())
        self.assertContains(resp, 'زائر كريم')
        self.assertContains(resp, 'id="comment-')
        self.assertNotContains(resp, SECRET_EMAIL)
        self.assertNotContains(resp, 'hidden@example.test')
        self.assertNotContains(resp, 'نص-غير-معتمد-سري')
        self.assertContains(resp, 'kz-badge kz-num">1<')

    def test_comment_content_is_escaped(self):
        post = self.make_post()
        Comment.objects.create(post=post, name='<b>اسم</b>', email='x@example.test',
                               content='<script>alert(1)</script>', is_approved=True)
        resp = self.client.get(post.get_absolute_url())
        self.assertNotContains(resp, '<script>alert(1)</script>')
        self.assertContains(resp, '&lt;script&gt;alert(1)&lt;/script&gt;')
        self.assertNotContains(resp, '<b>اسم</b>')

    def test_long_comment_author_name_renders(self):
        post = self.make_post()
        Comment.objects.create(post=post, name='ن' * 100, email='x@example.test', content='x' * 1500, is_approved=True)
        self.assertEqual(self.client.get(post.get_absolute_url()).status_code, 200)

    def test_comment_submission_flow_and_errors(self):
        post = self.make_post()
        url = post.get_absolute_url()
        resp = self.client.post(url, {'comment_form': '1', 'name': 'ليلى', 'email': 'laila@example.test', 'content': 'شكراً', 'website': ''})
        self.assertRedirects(resp, url)
        self.assertEqual(Comment.objects.filter(post=post).count(), 1)
        self.assertFalse(Comment.objects.get(post=post).is_approved)
        # أخطاء: الصفحة تعرضها مربوطة بالحقول
        resp = self.client.post(url, {'comment_form': '1', 'name': '', 'email': 'not-an-email', 'content': '', 'website': ''})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'class="kz-error"', count=3)
        # honeypot: يُتجاهل بصمت
        resp = self.client.post(url, {'comment_form': '1', 'name': 'بوت', 'email': 'b@example.test', 'content': 'spam', 'website': 'http://spam'})
        self.assertRedirects(resp, url)
        self.assertEqual(Comment.objects.filter(post=post).count(), 1)

    def test_comments_disabled_state(self):
        SiteSettings.objects.create(allow_comments=False)
        cache.clear()
        post = self.make_post()
        resp = self.client.get(post.get_absolute_url())
        self.assertContains(resp, 'التعليقات مغلقة على هذا المنشور')
        self.assertNotContains(resp, 'name="comment_form"')
        self.assertNotContains(resp, 'id="id_website"')

    # ---------- الرابط الخارجي والعدّاد
    def test_countdown_delay_variants(self):
        for delay, expected in ((None, '0'), (0, '0'), (30, '30'), (5, '5')):
            with self.subTest(delay=delay):
                post = self.make_post(title=f'منشور {delay}', link='https://example.test/go', link_delay=delay, slug=f'cd-{delay}')
                body = self.client.get(post.get_absolute_url()).content.decode()
                self.assertIn(f'data-countdown data-seconds="{expected}"', body)
                self.assertIn('data-url="https://example.test/go"', body)
                self.assertIn('data-countdown-go', body)
                self.assertIn('<noscript>', body)

    def test_no_link_no_countdown(self):
        post = self.make_post()
        self.assertNotContains(self.client.get(post.get_absolute_url()), 'data-countdown-go')

    # ---------- مواعيد التقديم
    def test_deadline_box(self):
        soon = self.make_post('grants', 'منحة', deadline=timezone.localdate() + timedelta(days=2), slug='soon')
        self.assertContains(self.client.get(soon.get_absolute_url()), 'متبقٍ يومان')
        today = self.make_post('grants', 'اليوم', deadline=timezone.localdate(), slug='today')
        self.assertContains(self.client.get(today.get_absolute_url()), 'اليوم آخر يوم للتقديم')
        gone = self.make_post('grants', 'منتهية', deadline=timezone.localdate() - timedelta(days=1), slug='gone')
        self.assertContains(self.client.get(gone.get_absolute_url()), 'انتهى موعد التقديم')
        far = self.make_post('grants', 'بعيدة', deadline=timezone.localdate() + timedelta(days=40), slug='far')
        self.assertContains(self.client.get(far.get_absolute_url()), 'متبقٍ 40 يوم')

    # ---------- المعاينة
    def test_draft_preview_banner_and_noindex(self):
        draft = self.make_post(title='مسودة سرية', status=Post.Status.DRAFT)
        self.client.force_login(self.admin)
        resp = self.client.get(f'/preview-post/{draft.id}/')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'هذه معاينة')
        self.assertContains(resp, 'name="robots" content="noindex, nofollow"')
        self.assertEqual(resp['X-Robots-Tag'], 'noindex, nofollow')
        self.assertNotContains(resp, 'name="comment_form"')     # لا نموذج تعليق في المعاينة
        self.assertNotContains(self.client.get(f'/preview-post/{draft.id}/'), 'data-ad-id')

    def test_preview_requires_login_and_published_page_has_no_banner(self):
        draft = self.make_post(status=Post.Status.DRAFT)
        self.assertEqual(self.client.get(f'/preview-post/{draft.id}/').status_code, 302)
        live = self.make_post(title='منشور حي', slug='live-1')
        self.assertNotContains(self.client.get(live.get_absolute_url()), 'هذه معاينة')

    # ---------- حالات حدّية للمحتوى
    def test_english_only_title(self):
        post = self.make_post(title='Intro to Django REST Framework', slug='intro-drf', content='<p>Plain English body.</p>')
        resp = self.client.get(post.get_absolute_url())
        self.assertEqual(resp.status_code, 200)
        self.assertRegex(resp.content.decode(), r'<h1[^>]*dir="auto"[^>]*>Intro to Django REST Framework</h1>')
        self.assertNotContains(resp, 'data-toc-list></ol>\n    <li')   # لا يكسر القالب

    def test_post_without_image_and_with_unknown_category_icon(self):
        self.cats['articles'].icon = 'fa-nonexistent-thing'
        self.cats['articles'].save()
        post = self.make_post(title='بلا صورة')
        resp = self.client.get(post.get_absolute_url())
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, '<figure class="vt-media')
        self.assertNotContains(resp, 'og:image')
        self.assertContains(resp, 'name="twitter:card" content="summary"')

    def test_post_with_image_has_dimensions_and_lcp_hints(self):
        import io
        from PIL import Image
        buf = io.BytesIO()
        Image.new('RGB', (800, 450), 'navy').save(buf, 'JPEG')
        post = self.make_post(title='مع صورة', slug='with-img')
        post.featured_image.save('f.jpg', ContentFile(buf.getvalue()), save=True)
        body = self.client.get(post.get_absolute_url()).content.decode()
        self.assertRegex(body, r'<img src="[^"]+" alt="" width="1200" height="675" fetchpriority="high"')
        self.assertIn(f'style="--vt-name:post-{post.pk}"', body)
        self.assertIn('property="og:image"', body)

    def test_tags_similar_posts_and_author_without_account(self):
        post = self.make_post(title='أصلي', slug='orig')
        post.tags.add(Tag.objects.create(name='بايثون'))
        for i in range(3):
            self.make_post(title=f'مشابه {i}', slug=f'sim-{i}')
        resp = self.client.get(post.get_absolute_url())
        self.assertContains(resp, 'rel="tag"')
        self.assertContains(resp, '#بايثون')
        self.assertContains(resp, 'منشورات مشابهة')
        self.assertContains(resp, '<article class="kz-card kz-card-hover kz-post-card"', count=3)   # 3 مقالات مشابهة
        Post.objects.filter(pk=post.pk).update(author=None)
        self.assertEqual(self.client.get(post.get_absolute_url()).status_code, 200)
        self.assertContains(self.client.get(post.get_absolute_url()), 'كاتب سابق')

    # ---------- الإعلانات
    def _enable_ads(self):
        SiteSettings.objects.create(ads_enabled=True)
        now = timezone.now()
        for code in ('post_top', 'post_bottom'):
            placement = AdPlacement.objects.get(code=code)     # الأماكن الافتراضية تُنشأ بالهجرة 0004
            ad = Advertisement.objects.create(title=f'إعلان {code}', placement=placement, ad_type='text',
                                              link='https://example.test/', start_date=now, end_date=now + timedelta(days=2))
            Advertisement.objects.filter(pk=ad.pk).update(start_date=now - timedelta(days=1))
        cache.clear()

    def test_ad_slots_present_when_enabled_and_hidden_otherwise(self):
        post = self.make_post(title='إعلانات', slug='ads-1')
        self.assertNotContains(self.client.get(post.get_absolute_url()), 'data-slot="post_top"')
        self._enable_ads()
        body = self.client.get(post.get_absolute_url()).content.decode()
        self.assertIn('data-slot="post_top"', body)
        self.assertIn('data-slot="post_bottom"', body)
        self.assertEqual(body.count('data-ad-id='), 2)
        # الإعلان العلوي قبل المحتوى والسفلي بعده
        self.assertLess(body.index('data-slot="post_top"'), body.index('data-article'))
        self.assertGreater(body.index('data-slot="post_bottom"'), body.index('data-article'))

    def test_ads_never_in_preview(self):
        self._enable_ads()
        draft = self.make_post(status=Post.Status.DRAFT, slug='draft-ads')
        self.client.force_login(self.admin)
        body = self.client.get(f'/preview-post/{draft.id}/').content.decode()
        self.assertNotIn('data-slot="post_top"', body)
        self.assertNotIn('data-slot="post_bottom"', body)

    def test_no_inline_js_or_physical_direction_classes(self):
        post = self.make_post(link='https://example.test/x', slug='clean')
        body = self.client.get(post.get_absolute_url()).content.decode()
        main = body[body.index('<main'):body.index('</main>')]
        self.assertNotRegex(main, r'\son(click|change|submit|load)=')
        self.assertNotRegex(main, r'class="[^"]*\b(ml|mr|pl|pr|text-left|text-right)-')
        self.assertNotIn('fas fa-', main)


# ======================================================================== البحث (صفحة النتائج)
class SearchPageTests(PublicBase):
    def test_empty_state_with_popular_terms(self):
        resp = self.client.get('/search/')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, '<h1', count=1)
        self.assertContains(resp, 'name="q"')
        self.assertContains(resp, 'data-scene="search"')
        self.assertContains(resp, 'عمليات بحث شائعة')
        self.assertContains(resp, '/search/?q=')
        self.assertNotContains(resp, 'data-autosubmit')   # لا فرز قبل البحث

    def test_results_form_filters_sort_and_chips(self):
        self.make_post('articles', 'بايثون للجميع', slug='py-1')
        self.make_post('courses', 'كورس بايثون', slug='py-2')
        resp = self.client.get('/search/', {'q': 'بايثون', 'category': 'courses', 'sort': 'date'})
        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode()
        self.assertIn('<input type="hidden" name="category" value="courses">', body)
        self.assertIn('data-autosubmit', body)
        self.assertRegex(body, r'<noscript><button type="submit"')
        self.assertIn('for="search-sort"', body)
        self.assertIn('for="search-q"', body)
        self.assertRegex(body, r'<option value="date" selected>')
        # رقاقات القسم: روابط تحفظ q وتصفّي القسم، والنشط aria-current
        self.assertRegex(body, r'href="\?[^"]*category=articles[^"]*"[^>]*data-section="articles"')
        self.assertRegex(body, r'data-section="courses" aria-current="true"')
        self.assertIn('q=%D8%A8%D8%A7%D9%8A%D8%AB%D9%88%D9%86', body)
        self.assertEqual([p.title for p in resp.context['results']], ['كورس بايثون'])
        self.assertContains(resp, '<mark>بايثون</mark>')
        self.assertContains(resp, 'noindex, follow')

    def test_no_results_state(self):
        resp = self.client.get('/search/', {'q': 'لا-شيء-إطلاقاً'})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'لا توجد نتائج مطابقة')
        self.assertContains(resp, 'نصائح للبحث')
        self.assertNotContains(resp, '<article class="kz-card kz-card-hover kz-post-card"')

    def test_query_is_escaped_everywhere(self):
        payload = '"><svg onload=alert(1)>'
        resp = self.client.get('/search/', {'q': payload})
        self.assertNotContains(resp, '<svg onload=alert(1)>')
        self.assertContains(resp, '&quot;&gt;&lt;svg onload=alert(1)&gt;')

    def test_pagination_component_preserves_params(self):
        for i in range(13):
            self.make_post('articles', f'بحث {i}', slug=f'pg-{i}')
        resp = self.client.get('/search/', {'q': 'بحث', 'sort': 'title'})
        self.assertContains(resp, 'kz-pager')
        self.assertRegex(resp.content.decode(), r'href="\?[^"]*sort=title[^"]*page=2|href="\?[^"]*page=2[^"]*sort=title')


# ======================================================================== الصفحات الثابتة
class StaticPagesTests(PublicBase):
    def test_all_render_with_one_h1_and_no_ads(self):
        for name in ('about', 'privacy', 'terms', 'contact', 'advertise'):
            with self.subTest(page=name):
                resp = self.client.get(reverse(name))
                self.assertEqual(resp.status_code, 200)
                self.assertContains(resp, '<h1', count=1)
                self.assertContains(resp, 'name="description"')
                self.assertNotContains(resp, 'data-slot="header_banner"')

    def test_meta_descriptions_preserved(self):
        self.assertContains(self.client.get(reverse('terms')), 'شروط استخدام')
        self.assertContains(self.client.get(reverse('privacy')), 'كيف يجمع')
        self.assertContains(self.client.get(reverse('advertise')), 'أعلن على')
        self.assertContains(self.client.get(reverse('contact')), 'راسل فريق')
        self.assertContains(self.client.get(reverse('about')), 'تعرّف على')

    def test_ads_disabled_on_static_pages_even_when_enabled(self):
        SiteSettings.objects.create(ads_enabled=True)
        placement = AdPlacement.objects.get(code='header_banner')
        now = timezone.now()
        ad = Advertisement.objects.create(title='x', placement=placement, ad_type='text', link='https://example.test/',
                                          start_date=now, end_date=now + timedelta(days=1))
        Advertisement.objects.filter(pk=ad.pk).update(start_date=now - timedelta(days=1))
        cache.clear()
        self.assertContains(self.client.get('/'), 'data-slot="header_banner"')          # الرئيسية فيها إعلان
        for name in ('about', 'privacy', 'terms', 'contact', 'advertise'):
            self.assertNotContains(self.client.get(reverse(name)), 'data-slot="header_banner"', msg_prefix=name)

    def test_about_stats_and_custom_content(self):
        self.make_post('articles', 'م1', slug='a1')
        self.make_post('courses', 'ك1', slug='c1')
        resp = self.client.get(reverse('about'))
        self.assertContains(resp, 'class="kz-card kz-stat"', count=4)
        self.assertContains(resp, 'data-count-to="1"', count=2)
        SiteSettings.objects.create(about_content='نص مخصص\nسطر <b>x</b>', contact_email='boss@example.test')
        cache.clear()
        resp = self.client.get(reverse('about'))
        self.assertContains(resp, 'نص مخصص')
        self.assertContains(resp, '&lt;b&gt;x&lt;/b&gt;')
        self.assertContains(resp, 'mailto:boss@example.test')

    def test_legal_pages_toc_and_custom_text(self):
        for name in ('privacy', 'terms'):
            resp = self.client.get(reverse(name))
            self.assertContains(resp, 'data-toc')
            self.assertContains(resp, 'آخر تحديث')
            self.assertContains(resp, '<h2>', msg_prefix=name)
        SiteSettings.objects.create(privacy_content='سياسة مخصصة <i>x</i>', terms_content='شروط مخصصة')
        cache.clear()
        self.assertContains(self.client.get(reverse('privacy')), 'سياسة مخصصة &lt;i&gt;x&lt;/i&gt;')
        self.assertContains(self.client.get(reverse('terms')), 'شروط مخصصة')

    def test_contact_form_fields_and_honeypot(self):
        resp = self.client.get(reverse('contact'))
        body = resp.content.decode()
        for name in ('name', 'email', 'subject', 'message', 'website'):
            self.assertRegex(body, rf'name="{name}"', name)
        for name in ('name', 'email', 'subject', 'message'):
            self.assertRegex(body, rf'<label for="id_{name}"', name)
        self.assertRegex(body, r'class="kz-hp" aria-hidden="true"')
        self.assertRegex(body, r'name="website"[^>]*tabindex="-1"|tabindex="-1"[^>]*name="website"')
        self.assertIn('data-counter-for="id_message"', body)
        self.assertIn('csrfmiddlewaretoken', body)

    def test_contact_validation_errors_are_shown(self):
        resp = self.client.post(reverse('contact'), {'name': '', 'email': 'bad', 'subject': '', 'message': '', 'website': ''})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'class="kz-error"', count=4)

    def test_advertise_real_kpis_and_placements(self):
        now = timezone.now()
        import uuid
        v1, v2 = uuid.uuid4(), uuid.uuid4()
        for visitor in (v1, v1, v2):
            VisitorSession.objects.create(ip_address='1.2.3.0', user_agent='UA', device_type='desktop', browser='Chrome',
                                          os='Windows', landing_page='http://t/', visitor_id=visitor)
        AdPlacement.objects.all().delete()
        AdPlacement.objects.create(name='بانر الرأس', code='hdr', placement_type='header', width=728, height=90, description='أعلى الصفحة')
        AdPlacement.objects.create(name='مخفي', code='off', placement_type='header', active=False)
        self.make_post(slug='adv-1')
        resp = self.client.get(reverse('advertise'))
        self.assertContains(resp, 'class="kz-card kz-stat"', count=4)
        self.assertEqual(resp.context['monthly_visits'], 3)
        self.assertEqual(resp.context['monthly_unique'], 2)
        self.assertContains(resp, 'data-count-to="3"')
        self.assertContains(resp, 'بانر الرأس')
        self.assertContains(resp, '728×90')
        self.assertNotContains(resp, 'مخفي')
        self.assertContains(resp, '<th scope="col">')
        self.assertContains(resp, 'data-label="المكان"')

    def test_advertise_without_placements_or_email(self):
        AdPlacement.objects.all().delete()
        resp = self.client.get(reverse('advertise'))
        self.assertContains(resp, 'سيتم إعلان الأماكن قريباً')
        self.assertContains(resp, reverse('contact'))
        SiteSettings.objects.create(contact_email='ads@example.test')
        cache.clear()
        self.assertContains(self.client.get(reverse('advertise')), 'mailto:ads@example.test?subject=')


# ======================================================================== صفحات الأخطاء
class ErrorPagesTests(PublicBase):
    def request(self):
        request = RequestFactory().get('/x/')
        request.user = AnonymousUser()
        request.session = {}
        return request

    def test_404_via_site(self):
        resp = self.client.get('/no/such/page/')
        self.assertEqual(resp.status_code, 404)
        self.assertContains(resp, 'الصفحة غير موجودة', status_code=404)
        self.assertContains(resp, 'name="q"', status_code=404)          # نموذج البحث
        self.assertContains(resp, 'noindex', status_code=404)
        self.assertContains(resp, 'data-scene="notfound"', status_code=404)
        self.assertContains(resp, '<h1', count=1, status_code=404)

    def test_403_and_400_handlers_use_error_layout(self):
        resp = views.handler403(self.request(), Exception())
        self.assertEqual(resp.status_code, 403)
        body = resp.content.decode()
        self.assertIn('ليس لديك صلاحية للوصول لهذه الصفحة', body)
        self.assertIn('data-scene="notfound"', body)
        self.assertIn('noindex', body)
        self.assertIn(reverse('login'), body)       # الزائر يُعرض عليه تسجيل الدخول
        resp = views.handler400(self.request(), Exception())
        self.assertEqual(resp.status_code, 400)
        self.assertIn('طلب غير صالح', resp.content.decode())

    def test_403_for_logged_in_user_has_no_login_button(self):
        request = self.request()
        request.user = self.author
        body = views.handler403(request, Exception()).content.decode()
        self.assertNotIn(f'href="{reverse("login")}" class="kz-btn kz-btn-primary"', body)

    def test_500_is_standalone(self):
        resp = views.handler500(RequestFactory().get('/boom/'))
        self.assertEqual(resp.status_code, 500)
        body = resp.content.decode()
        self.assertIn('حدث خطأ غير متوقع', body)
        self.assertIn('<svg', body)
        self.assertIn('prefers-color-scheme', body)
        self.assertIn('Tahoma', body)
        self.assertNotIn('vite', body.lower())
        self.assertNotIn('/static/', body)
        self.assertNotRegex(body, r'(href|src)=["\']https?://')
        self.assertNotRegex(body, r'@import|url\(')
        self.assertNotRegex(body, r'<script')
        # لا تعتمد على base.html: يُرندر بلا context ولا request
        self.assertIn('<!DOCTYPE html>', render_to_string('errors/500.html'))

    def test_maintenance_is_standalone_and_shows_contact_email(self):
        SiteSettings.objects.create(maintenance_mode=True, contact_email='help@example.test', site_name='كنوز')
        cache.clear()
        resp = self.client.get('/')
        self.assertEqual(resp.status_code, 503)
        self.assertEqual(resp['Retry-After'], '3600')
        body = resp.content.decode()
        self.assertIn('نعمل على تحسين الموقع', body)
        self.assertIn('mailto:help@example.test', body)
        self.assertIn('<svg', body)
        self.assertNotIn('/static/', body)
        self.assertNotIn('vite', body.lower())
        self.assertNotRegex(body, r'(href|src)=["\']https?://')
        self.assertNotRegex(body, r'<script')
        self.assertNotRegex(body, r'[\U0001F300-\U0001FAFF☀-➿]')   # بلا emoji

    def test_maintenance_without_contact_email_renders_without_mailto(self):
        body = render_to_string('errors/maintenance.html', {'url_media': {'site_name': 'كنوز', 'contact_email': ''}})
        self.assertNotIn('mailto:', body)
        body = render_to_string('errors/maintenance.html')
        self.assertIn('كنوز', body)
