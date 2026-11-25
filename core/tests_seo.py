"""SEO: canonical/robots/og/JSON-LD موحّدة وثابتة بصرف النظر عن host الطلب أو بارامترات التصفية."""
import json
import re

from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase, override_settings

from .models import Category, Post


def _meta(html, name=None, prop=None):
    attr, val = ('name', name) if name else ('property', prop)
    m = re.search(r'<meta %s="%s" content="([^"]*)"' % (attr, re.escape(val)), html)
    return m.group(1) if m else None


def _canon(html):
    m = re.search(r'<link rel="canonical" href="([^"]*)"', html)
    return m.group(1) if m else None


@override_settings(ALLOWED_HOSTS=['*'])
class SeoHeadTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        u = User.objects.create_user('seo_author', password='x')
        cls.cat = Category.objects.create(name='برمجة', category_type='courses')
        cls.post = Post.objects.create(title='تعلم بايثون', slug='learn-python', content='<p>' + 'نص ' * 80 + '</p>', category=cls.cat, author=u, status='published')

    def test_canonical_uses_main_domain_not_request_host(self):
        r = self.client.get('/courses/', HTTP_HOST='10.0.0.5:8000')
        self.assertEqual(_canon(r.content.decode()), f'https://{settings.MAIN_DOMAIN}/courses/')
        self.assertEqual(_meta(r.content.decode(), prop='og:url'), f'https://{settings.MAIN_DOMAIN}/courses/')

    def test_pagination_gets_self_canonical(self):
        html = self.client.get('/courses/?page=2').content.decode()
        self.assertEqual(_canon(html), f'https://{settings.MAIN_DOMAIN}/courses/?page=2')
        self.assertIn('index, follow', _meta(html, name='robots'))

    def test_filter_and_sort_params_are_noindex(self):
        html = self.client.get('/courses/?sort=popular').content.decode()
        self.assertEqual(_meta(html, name='robots'), 'noindex, follow')
        self.assertEqual(html.count('name="robots"'), 1)

    def test_search_always_noindex_once(self):
        for url in ('/search/', '/search/?q=python'):
            html = self.client.get(url).content.decode()
            self.assertEqual(_meta(html, name='robots'), 'noindex, follow', url)
            self.assertEqual(html.count('name="robots"'), 1, url)

    def test_indexable_pages_allow_large_previews(self):
        for url in ('/', '/courses/', '/about/', '/post/learn-python/'):
            html = self.client.get(url).content.decode()
            self.assertIn('max-image-preview:large', _meta(html, name='robots'), url)

    def test_description_and_og_come_from_page_not_site(self):
        html = self.client.get('/courses/').content.decode()
        desc = _meta(html, name='description')
        self.assertTrue(desc and len(desc) <= 160)
        self.assertEqual(_meta(html, prop='og:description')[:40], desc[:40])
        self.assertEqual(_meta(html, name='twitter:title'), re.search(r'<title>([^<]*)</title>', html).group(1))

    def test_title_and_og_title_match_and_not_html_escaped_twice(self):
        html = self.client.get('/about/').content.decode()
        self.assertNotIn('&amp;amp;', html)
        self.assertEqual(_meta(html, prop='og:title'), re.search(r'<title>([^<]*)</title>', html).group(1))

    def test_post_has_article_and_breadcrumb_jsonld_with_main_domain(self):
        html = self.client.get('/post/learn-python/').content.decode()
        blocks = [json.loads(b) for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)]
        types = {b['@type'] for b in blocks}
        self.assertTrue({'Article', 'BreadcrumbList', 'Organization'} <= types, types)
        art = next(b for b in blocks if b['@type'] == 'Article')
        self.assertTrue(art['mainEntityOfPage']['@id'].startswith(f'https://{settings.MAIN_DOMAIN}/'))

    def test_listing_has_collection_jsonld(self):
        html = self.client.get('/courses/').content.decode()
        blocks = [json.loads(b) for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)]
        coll = next(b for b in blocks if b['@type'] == 'CollectionPage')
        urls = [i['url'] for i in coll['mainEntity']['itemListElement']]
        self.assertIn(f'https://{settings.MAIN_DOMAIN}/post/learn-python/', urls)

    def test_home_has_website_searchaction(self):
        html = self.client.get('/').content.decode()
        self.assertIn('SearchAction', html)

    def test_private_pages_not_indexable_and_blocked_in_robots(self):
        self.assertIn('noindex', _meta(self.client.get('/login/').content.decode(), name='robots'))
        robots = self.client.get('/robots.txt').content.decode()
        for path in ('/login/', '/register/', '/reset/', '/admin/', '/analytics/'):
            self.assertIn(f'Disallow: {path}', robots)
        self.assertIn(f'Sitemap: https://{settings.MAIN_DOMAIN}/sitemap.xml', robots)

    def test_sitemap_lists_post_and_sets_priorities(self):
        xml = self.client.get('/sitemap.xml').content.decode()
        self.assertIn('/post/learn-python/', xml)
        home = re.search(r'<loc>https://[^<]*/</loc>.*?<priority>([\d.]+)</priority>', xml)
        self.assertEqual(home.group(1), '1.0')
        self.assertIn('<priority>0.3</priority>', xml)

    def test_404_is_noindex_and_status_404(self):
        r = self.client.get('/no-such-page-xyz/')
        self.assertEqual(r.status_code, 404)
        self.assertIn('noindex', _meta(r.content.decode(), name='robots'))


@override_settings(ALLOWED_HOSTS=['*'])
class ReaderExperienceTests(TestCase):
    def test_post_has_font_size_tools_and_mobile_card_class(self):
        u = User.objects.create_user('rd', password='x')
        cat = Category.objects.create(name='مقالات', category_type='articles')
        Post.objects.create(title='قراءة', slug='reading', content='<p>' + 'نص ' * 50 + '</p>', category=cat, author=u, status='published')
        html = self.client.get('/post/reading/').content.decode()
        self.assertIn('data-reader-tools', html)
        self.assertIn('kz-article-card', html)
        self.assertEqual(html.count('data-font-step='), 3)
