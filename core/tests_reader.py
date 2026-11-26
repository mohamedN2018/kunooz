"""القارئ (حساب عادي): يحفظ ويعجب ولا ينشر."""
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings

from .models import Category, Post, PostLike, SavedPost


@override_settings(ALLOWED_HOSTS=['*'])
class ReaderTests(TestCase):
    def setUp(self):
        cache.clear()
        self.reader = User.objects.create_user('reader', 'r@example.test', 'Pass-12345!x')
        author = User.objects.create_user('author', password='x')
        cat = Category.objects.create(name='مقالات', category_type='articles')
        self.post = Post.objects.create(title='مقال', slug='maqal', content='<p>نص</p>', category=cat,
                                        author=author, status='published')
        self.draft = Post.objects.create(title='مسودة', slug='draft-x', content='<p>x</p>', category=cat,
                                         author=author, status='draft')

    def toggle(self, kind, post=None, ajax=True):
        extra = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'} if ajax else {}
        return self.client.post(f'/post/{(post or self.post).id}/{kind}/toggle/', **extra)

    def test_new_account_cannot_publish(self):
        self.client.post('/register/', {'username': 'newbie', 'email': 'n@example.test',
                                        'password1': 'Zx-Long-Pass-91!', 'password2': 'Zx-Long-Pass-91!'})
        user = User.objects.get(username='newbie')
        self.assertFalse(user.profile.is_content_editor)
        self.client.force_login(user)
        self.assertNotEqual(self.client.get('/create-post/').status_code, 200)
        self.assertNotEqual(self.client.get('/my-posts/').status_code, 200)
        dash = self.client.get('/dashboard/').content.decode()
        self.assertNotIn('/create-post/', dash)
        self.assertIn('/saved/', dash)

    def test_save_and_like_toggle(self):
        self.client.force_login(self.reader)
        r = self.toggle('save').json()
        self.assertEqual((r['success'], r['active']), (True, True))
        self.assertTrue(SavedPost.objects.filter(user=self.reader, post=self.post).exists())
        r = self.toggle('like').json()
        self.assertEqual((r['active'], r['count']), (True, 1))
        r = self.toggle('like').json()
        self.assertEqual((r['active'], r['count']), (False, 0))
        self.assertFalse(PostLike.objects.exists())

    def test_non_ajax_post_redirects_back(self):
        self.client.force_login(self.reader)
        r = self.toggle('save', ajax=False)
        self.assertEqual(r.status_code, 302)
        self.assertTrue(SavedPost.objects.exists())

    def test_anonymous_and_get_and_hidden_posts_rejected(self):
        self.assertEqual(self.toggle('save').status_code, 302)          # login
        self.client.force_login(self.reader)
        self.assertEqual(self.client.get(f'/post/{self.post.id}/save/toggle/').status_code, 405)
        self.assertEqual(self.toggle('save', post=self.draft).status_code, 404)
        self.assertEqual(self.toggle('nope').status_code, 404)

    def test_saved_page_lists_only_own_live_posts(self):
        other = User.objects.create_user('other', password='x')
        SavedPost.objects.create(user=self.reader, post=self.post)
        SavedPost.objects.create(user=self.reader, post=self.draft)
        PostLike.objects.create(user=other, post=self.post)
        self.client.force_login(self.reader)
        html = self.client.get('/saved/').content.decode()
        self.assertIn('مقال', html)
        self.assertNotIn('مسودة</', html)
        liked = self.client.get('/saved/?tab=liked')
        self.assertEqual(liked.context['posts'], [])

    def test_post_page_shows_state_and_count(self):
        PostLike.objects.create(user=User.objects.create_user('x2', password='x'), post=self.post)
        self.client.force_login(self.reader)
        SavedPost.objects.create(user=self.reader, post=self.post)
        html = self.client.get('/post/maqal/').content.decode()
        self.assertIn('kz-react--save" aria-pressed="true"', html)
        self.assertIn('data-count>1<', html)
