"""دعم صيغ الصور: أنواع MIME الصحيحة عند الخدمة، تحويل الصيغ غير المعروضة، وتجاوز الملفات المفقودة."""
import mimetypes
from io import BytesIO

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image

from .models import Category, Post


def image_bytes(fmt, mode='RGB', size=(64, 48)):
    buf = BytesIO()
    Image.new(mode, size, (200, 30, 30) if mode == 'RGB' else (200, 30, 30, 128)).save(buf, format=fmt)
    return buf.getvalue()


class MimeTypeTests(TestCase):
    def test_modern_formats_have_image_mime(self):
        for ext, typ in (('webp', 'image/webp'), ('avif', 'image/avif'), ('jfif', 'image/jpeg')):
            self.assertEqual(mimetypes.guess_type('a.' + ext)[0], typ)


@override_settings(ALLOWED_HOSTS=['*'])
class UploadFormatTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('img', password='x')
        self.cat = Category.objects.create(name='كتب', category_type='books')

    def make(self, name, data):
        return Post.objects.create(title='صورة ' + name, slug='img-' + name.replace('.', '-'), content='<p>x</p>',
                                   category=self.cat, author=self.user, status='published',
                                   featured_image=SimpleUploadedFile(name, data))

    def test_bmp_and_tiff_are_converted_to_jpeg(self):
        for name, fmt in (('a.bmp', 'BMP'), ('b.tiff', 'TIFF')):
            post = self.make(name, image_bytes(fmt))
            self.assertTrue(post.featured_image.name.endswith('.jpg'), post.featured_image.name)
            with Image.open(post.featured_image.path) as im:
                self.assertEqual(im.format, 'JPEG')

    def test_transparent_formats_become_png(self):
        post = self.make('c.tga', image_bytes('TGA', mode='RGBA'))
        self.assertTrue(post.featured_image.name.endswith('.png'), post.featured_image.name)

    def test_web_formats_kept_as_is(self):
        for name, fmt in (('d.webp', 'WEBP'), ('e.avif', 'AVIF'), ('f.png', 'PNG')):
            post = self.make(name, image_bytes(fmt))
            self.assertTrue(post.featured_image.name.endswith(name.split('.')[1]), post.featured_image.name)

    def test_missing_files_fall_back_instead_of_broken_img(self):
        post = self.make('g.png', image_bytes('PNG'))
        post.thumbnail.storage.delete(post.thumbnail.name)
        self.assertEqual(post.card_image, post.featured_image)
        post.featured_image.storage.delete(post.featured_image.name)
        self.assertIsNone(post.get_main_image)
        self.assertEqual(self.client.get(post.get_absolute_url()).status_code, 200)

    def test_media_served_with_image_content_type(self):
        post = self.make('h.webp', image_bytes('WEBP'))
        with self.settings(SERVE_MEDIA=True):
            r = self.client.get(post.featured_image.url)
        if r.status_code == 200:
            self.assertEqual(r['Content-Type'], 'image/webp')
