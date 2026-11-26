from django.db import models
from django.db.models.functions import Coalesce
from django.contrib.auth.models import User
from django.core.cache import cache
from django.utils import timezone
from django.utils.text import slugify
from django.utils.html import strip_tags
from django.utils.translation import gettext_lazy as _
from django.urls import reverse
from django.conf import settings
from PIL import Image
import os
from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver
import datetime
import re
import logging
from django.core.exceptions import ValidationError

try:
    import bleach
    from bleach.css_sanitizer import CSSSanitizer
except ImportError:  # يجب تثبيت bleach[css] (موجودة في requirements.txt و Pipfile)
    bleach = None
    logging.getLogger(__name__).warning("bleach غير مثبتة؛ يتم استخدام تنظيف HTML أساسي فقط")


# وسوم HTML المسموحة في محتوى المنشورات (يُعرض بـ |safe لذا يجب تنظيفه من السكربتات)
ALLOWED_CONTENT_TAGS = {
    'p', 'br', 'hr', 'div', 'span', 'blockquote', 'pre', 'code',
    'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
    'strong', 'b', 'em', 'i', 'u', 's', 'sub', 'sup', 'small', 'mark',
    'ul', 'ol', 'li', 'dl', 'dt', 'dd',
    'a', 'img', 'figure', 'figcaption',
    'table', 'thead', 'tbody', 'tfoot', 'tr', 'th', 'td', 'caption', 'colgroup', 'col',
    'iframe',
}
ALLOWED_CONTENT_ATTRS = {
    '*': ['class', 'style', 'dir', 'lang', 'title'],
    'a': ['href', 'target', 'rel', 'name'],
    'img': ['src', 'alt', 'width', 'height', 'loading'],
    'td': ['colspan', 'rowspan', 'align'],
    'th': ['colspan', 'rowspan', 'align', 'scope'],
    'table': ['border', 'cellpadding', 'cellspacing'],
    'iframe': ['src', 'width', 'height', 'allow', 'allowfullscreen', 'frameborder'],
}
TRUSTED_IFRAME_PREFIXES = (
    'https://www.youtube.com/embed/', 'https://www.youtube-nocookie.com/embed/',
    'https://player.vimeo.com/video/',
)


# class من المحرر فقط (jodit*). كلاسات الموقع مثل fixed/inset-0 تسمح لكاتب بتغطية الصفحة بطبقة مزيفة.
_SAFE_CLASS_RE = re.compile(r'^(jodit[\w-]*)(\s+jodit[\w-]*)*$')


def _filter_attr(tag, name, value):
    if tag == 'iframe' and name == 'src':
        return value.startswith(TRUSTED_IFRAME_PREFIXES)
    if name == 'class':
        return bool(_SAFE_CLASS_RE.match(value.strip()))
    return name in ALLOWED_CONTENT_ATTRS.get(tag, []) or name in ALLOWED_CONTENT_ATTRS['*']


def sanitize_html(html):
    """يزيل السكربتات وخصائص on* وروابط javascript: مع الحفاظ على التنسيق."""
    if not html:
        return html
    if bleach is None:
        html = re.sub(r'(?is)<(script|style|object|embed)\b.*?</\1\s*>', '', html)
        html = re.sub(r'(?i)\s+on[a-z]+\s*=\s*(".*?"|\'.*?\'|[^\s>]+)', '', html)
        return re.sub(r'(?i)(href|src)\s*=\s*(["\']?)\s*javascript:', r'\1=\2#', html)
    return bleach.clean(
        html,
        tags=ALLOWED_CONTENT_TAGS,
        attributes=_filter_attr,
        protocols={'http', 'https', 'mailto', 'tel'},
        css_sanitizer=CSSSanitizer(),
        strip=True,
        strip_comments=True,
    )


class Category(models.Model):
    CATEGORY_TYPES = [
        ('courses', 'الكورسات'),
        ('articles', 'المقالات'),
        ('grants', 'المنح والتدريبات'),
        ('books', 'الكتب والملخصات'),
    ]
    
    name = models.CharField(max_length=100, verbose_name="الاسم")
    slug = models.SlugField(max_length=120, unique=True, allow_unicode=True, blank=True, verbose_name="الرابط",
                            help_text="يُولَّد تلقائياً من الاسم إن تُرك فارغاً")
    category_type = models.CharField(max_length=20, choices=CATEGORY_TYPES, verbose_name="نوع الفئة")
    description = models.TextField(blank=True, verbose_name="الوصف")
    icon = models.CharField(max_length=50, blank=True, verbose_name="الأيقونة")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")
    
    class Meta:
        verbose_name = 'القسم'
        verbose_name_plural = 'الأقسام'
        ordering = ['name']
    
    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_category_slug(self.name, exclude_pk=self.pk)
            update_fields = kwargs.get('update_fields')
            if update_fields is not None and 'slug' not in update_fields:
                kwargs['update_fields'] = [*update_fields, 'slug']
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        if not self.slug:  # صف قديم لم يُملأ رابطه بعد: نعود لصفحة القسم العام
            return reverse(self.category_type)
        return reverse('category_posts', kwargs={'slug': self.slug})


def unique_category_slug(name, exclude_pk=None, model=None):
    """slug فريد من الاسم (يدعم العربية)؛ عند التكرار يُضاف -2 و-3... (يُستخدم أيضاً في ترحيل البيانات)."""
    model = model or Category
    base = slugify(name, allow_unicode=True)[:100] or 'category'
    slug, i = base, 2
    while model.objects.filter(slug=slug).exclude(pk=exclude_pk).exists():
        slug = f"{base}-{i}"
        i += 1
    return slug


class Tag(models.Model):
    name = models.CharField(max_length=50, unique=True, verbose_name="الوسم")
    slug = models.SlugField(max_length=60, unique=True, allow_unicode=True, verbose_name="الرابط")

    class Meta:
        verbose_name = 'وسم'
        verbose_name_plural = 'الوسوم'
        ordering = ['name']

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name, allow_unicode=True)[:50] or "tag"
            slug, i = base, 1
            while Tag.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base}-{i}"
                i += 1
            self.slug = slug
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("tag_posts", kwargs={"slug": self.slug})


def live_post_q(prefix=''):
    """
    شرط "المنشور الظاهر للزوار" كـ Q قابل للاستخدام داخل filter= في التجميعات (Count/Sum).
    prefix مثل 'posts__' عند الاستعلام من جهة Category/Tag/User.
    """
    return (models.Q(**{f'{prefix}status': 'published'}) &
            (models.Q(**{f'{prefix}publish_date__isnull': True}) |
             models.Q(**{f'{prefix}publish_date__lte': timezone.now()})))


def live_post_count(prefix='posts__'):
    """تجميع عدد المنشورات الظاهرة فقط (بدون المسودات/المجدولة/الخاصة) لاستخدامه في annotate(post_count=...)."""
    return models.Count('posts', filter=live_post_q(prefix), distinct=True)


# كلمة التخمين القديمة لكل نوع فرعي (للمنشورات التي لم يُحدَّد نوعها بعد: عنوان أو كلمات مفتاحية تحتوي الكلمة)
SUBTYPE_FALLBACK_WORDS = {'book': 'كتاب', 'summary': 'ملخص', 'scholarship': 'منحة', 'training': 'تدريب'}


def subtype_q(subtype, prefix=''):
    """
    شرط Q لنوع فرعي: الحقل Post.subtype أولاً؛ وللصفوف التي نوعها فارغ فقط نعود لتخمين العنوان/الكلمات المفتاحية.
    قيمة غير معروفة → None (لا تصفية). prefix للاستعلام من علاقة مثل 'posts__'.
    """
    word = SUBTYPE_FALLBACK_WORDS.get(subtype)
    if not word:
        return None
    return (models.Q(**{f'{prefix}subtype': subtype}) |
            (models.Q(**{f'{prefix}subtype': ''}) &
             (models.Q(**{f'{prefix}title__icontains': word}) | models.Q(**{f'{prefix}seo_keywords__icontains': word}))))


class PostQuerySet(models.QuerySet):
    def of_subtype(self, subtype):
        """المنشورات من نوع فرعي (book|summary|scholarship|training) مع الاحتياط القديم للصفوف غير المحدَّدة."""
        q = subtype_q(subtype)
        return self.filter(q) if q is not None else self

    def live(self):
        """
        المنشورات الظاهرة للزوار: حالتها "منشور" وتاريخ نشرها حلّ.
        منشور بتاريخ مستقبلي = نشر مجدول، يظهر تلقائياً عند حلول التاريخ (بدون cron).
        """
        return self.filter(status=Post.Status.PUBLISHED).filter(
            models.Q(publish_date__isnull=True) | models.Q(publish_date__lte=timezone.now())
        )

    def with_comment_count(self):
        """
        يضيف approved_comments_count = عدد التعليقات المعتمدة فقط.
        subquery وليس Count عبر JOIN: لا يضاعف الصفوف مع join الوسوم ولا يُجبر GROUP BY على أعمدة المحتوى الكبيرة.
        """
        if 'approved_comments_count' in self.query.annotations:
            return self  # مضاف مسبقاً (مثلاً للترتيب بالأكثر تعليقاً)
        approved = (Comment.objects.filter(post=models.OuterRef('pk'), is_approved=True).order_by()
                    .values('post').annotate(c=models.Count('pk')).values('c'))
        return self.annotate(approved_comments_count=Coalesce(
            models.Subquery(approved, output_field=models.IntegerField()), 0))

    def with_card_data(self, legacy_comments=True):
        """
        كل ما تحتاجه بطاقة المنشور في القوائم دفعة واحدة (بلا N+1):
        الفئة والكاتب وملفه والوسوم وعدد التعليقات المعتمدة (approved_comments_count و comments_total).

        legacy_comments: القوالب الحالية تقرأ post.comments.count (استعلام لكل بطاقة، ويعدّ غير المعتمدة أيضاً).
        مع True نجلب التعليقات المعتمدة (id فقط) في استعلام واحد prefetch فيصير post.comments.count بلا استعلام
        ويعدّ المعتمدة فقط. بعد انتقال القوالب إلى post.approved_comments_count مرّر False لحذف هذا الاستعلام.
        """
        qs = (self.select_related('category', 'author', 'author__profile')
              .prefetch_related('tags').with_comment_count())
        if legacy_comments:
            qs = qs.prefetch_related(models.Prefetch(
                'comments', queryset=Comment.objects.filter(is_approved=True).only('id', 'post_id').order_by()))
        return qs


class Post(models.Model):
    objects = PostQuerySet.as_manager()

    class Status(models.TextChoices):
        DRAFT = 'draft', 'مسودة'
        REVIEW = 'review', 'قيد المراجعة'
        PUBLISHED = 'published', 'منشور'
        PRIVATE = 'private', 'خاص'
        ARCHIVED = 'archived', 'مؤرشف'

    # المعلومات الأساسية
    title = models.CharField(max_length=200, verbose_name="العنوان")
    slug = models.SlugField(max_length=250, unique=True, allow_unicode=True, verbose_name="الرابط")
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name='posts', verbose_name="الفئة")
    # SET_NULL: حذف حساب الكاتب لا يمسح منشوراته (تُعرض باسم «كاتب سابق»)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                               related_name='posts', verbose_name="المؤلف")

    # المحتوى
    # كان RichTextField من django-ckeditor (CKEditor 4 منتهي الدعم وبه ثغرات)؛ المحرر الآن Jodit في الواجهة
    content = models.TextField(verbose_name="المحتوى")
    
    # الصور (القديم والجديد معاً)
    image = models.ImageField(upload_to='posts/featured/%Y/%m/%d/', blank=True, verbose_name="الصورة القديمة")
    featured_image = models.ImageField(upload_to='posts/featured/%Y/%m/', blank=True, verbose_name="الصورة الرئيسية")
    thumbnail = models.ImageField(upload_to='posts/thumbnails/%Y/%m/', blank=True, verbose_name="الصورة المصغرة")

    excerpt = models.TextField(max_length=300, blank=True, verbose_name="الملخص")
    tags = models.ManyToManyField(Tag, blank=True, related_name='posts', verbose_name="الوسوم")
    deadline = models.DateField(blank=True, null=True, verbose_name="آخر موعد للتقديم",
                                help_text="للمنح والتدريبات: يظهر للزائر ويُستخدم في الترتيب")

    # النوع الفرعي: كتاب/ملخص (الكتب) أو منحة/تدريب (المنح). فارغ = غير محدد (تُستخدم الكلمات المفتاحية كاحتياط في التصفية)
    class Subtype(models.TextChoices):
        BOOK = 'book', 'كتاب'
        SUMMARY = 'summary', 'ملخص'
        SCHOLARSHIP = 'scholarship', 'منحة دراسية'
        TRAINING = 'training', 'تدريب'

    SUBTYPES_BY_SECTION = {
        'books': ('book', 'summary'),
        'grants': ('scholarship', 'training'),
    }
    subtype = models.CharField(max_length=12, blank=True, default='', choices=Subtype.choices, verbose_name="النوع الفرعي",
                               help_text="كتاب/ملخص للكتب، ومنحة/تدريب للمنح. يظهر كشارة على البطاقة ويُستخدم في التصفية")

    # الروابط
    link = models.URLField(blank=True, null=True, verbose_name="رابط خارجي")
    link_delay = models.IntegerField(default=30, blank=True, null=True, verbose_name="تأخير الرابط")

    # الإحصائيات
    views = models.PositiveIntegerField(default=0, verbose_name="المشاهدات")

    # حالة النشر
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT, verbose_name="الحالة")
    publish_date = models.DateTimeField(blank=True, null=True, verbose_name="تاريخ النشر")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="تاريخ التحديث")

    # SEO
    seo_title = models.CharField(max_length=200, blank=True, verbose_name="عنوان SEO")
    seo_description = models.TextField(max_length=300, blank=True, verbose_name="وصف SEO")
    seo_keywords = models.CharField(max_length=200, blank=True, verbose_name="كلمات مفتاحية SEO")

    class Meta:
        verbose_name = 'منشور'
        verbose_name_plural = 'المنشورات'
        ordering = ['-publish_date', '-created_at']
        indexes = [
            # كل قوائم الزوار: status='published' + publish_date <= الآن + ترتيب بتاريخ النشر
            models.Index(fields=['status', 'publish_date'], name='post_status_pubdate_idx'),
            # الترتيب بالأكثر مشاهدة (المميزة/الشائعة)
            models.Index(fields=['-views'], name='post_views_desc_idx'),
        ]

    def __str__(self):
        return self.title

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # أسماء ملفات الصور كما جاءت من قاعدة البيانات، لنعرف عند الحفظ إن تغيّرت (فنعيد توليد المصغرة).
        # __dict__ وليس getattr: الوصول إلى حقل مؤجَّل (defer/only) كان سيُشغّل استعلاماً إضافياً.
        self._initial_images = {name: self._raw_image_name(name) for name in ('featured_image', 'image')}

    def _raw_image_name(self, field_name):
        value = self.__dict__.get(field_name)
        if value is None:
            return None  # حقل مؤجَّل: لا نعرف قيمته الأصلية
        return getattr(value, 'name', value) or ''

    def _images_changed(self, update_fields=None):
        """هل تغيّرت الصورة الرئيسية/القديمة منذ التحميل (أو رُفع ملف جديد)؟"""
        deferred = self.get_deferred_fields()
        for name in ('featured_image', 'image'):
            if (update_fields is not None and name not in update_fields) or name in deferred:
                continue
            current = getattr(self, name)
            if not current._committed:
                return True  # ملف جديد لم يُحفظ بعد
            initial = self._initial_images.get(name)
            if initial is None:
                continue  # كان الحقل مؤجَّلاً ولم نعرف قيمته الأصلية
            if (current.name or '') != initial:
                return True
        return False

    def save(self, *args, **kwargs):
        # إنشاء slug تلقائياً إذا لم يكن موجوداً
        if not self.slug:
            base = slugify(self.title, allow_unicode=True) or "post"
            slug = base
            i = 1
            while Post.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base}-{i}"
                i += 1
            self.slug = slug
        
        # النوع الفرعي لا يصح إلا مع قسمه (كتاب/ملخص مع الكتب، منحة/تدريب مع المنح)
        if self.subtype and self.category_id and (kwargs.get('update_fields') is None or 'subtype' in kwargs['update_fields']):
            if self.subtype not in self.SUBTYPES_BY_SECTION.get(self.category.category_type, ()):
                self.subtype = ''

        # تنظيف المحتوى من HTML خطير (XSS) لأنه يُعرض بدون escaping
        self.content = sanitize_html(self.content)
        # الملخص نص عادي: يُزال أي وسم HTML منه (يُعرض في البحث والقوائم والـ SEO)
        self.excerpt = strip_tags(self.excerpt or '').strip()

        # نشر تلقائي
        if self.status == self.Status.PUBLISHED and not self.publish_date:
            self.publish_date = timezone.now()
        
        # يجب حسابه قبل الحفظ: بعد الحفظ يصبح الملف "committed" ويضيع الفرق
        images_changed = self._images_changed(kwargs.get('update_fields'))

        super().save(*args, **kwargs)

        # المصغرة تُولَّد عند غيابها، وتُعاد توليدها عند تغيير الصورة (كانت تبقى مصغرة الصورة القديمة)
        main_image = self.featured_image or self.image
        if main_image and (images_changed or not self.thumbnail):
            self.create_thumbnail()
        elif images_changed and not main_image and self.thumbnail:
            # حُذفت الصورة الرئيسية: لا نُبقي مصغرتها القديمة
            Post.objects.filter(pk=self.pk).update(thumbnail='')
            self.thumbnail = ''
        self._initial_images = {name: self._raw_image_name(name) for name in ('featured_image', 'image')}

    @staticmethod
    def _thumbnail_name_for(source_name):
        """
        اسم المصغرة النسبي من اسم الصورة الأصلية: posts/featured/2025/01/a.png -> posts/thumbnails/2025/01/a.png.
        يُستبدل أول مجلد 'posts/featured/' فقط (كان .replace يغيّر كل ظهور لكلمة featured في المسار كاملاً).
        """
        source_name = (source_name or '').replace('\\', '/')
        prefix = 'posts/featured/'
        if source_name.startswith(prefix):
            return 'posts/thumbnails/' + source_name[len(prefix):]
        return 'posts/thumbnails/' + os.path.basename(source_name)

    def create_thumbnail(self):
        """إنشاء صورة مصغرة من الصورة الرئيسية (أو القديمة إن لم توجد رئيسية)"""
        source = self.featured_image or self.image
        if not source:
            return

        try:
            thumb_name = self._thumbnail_name_for(source.name)
            thumb_path = os.path.join(settings.MEDIA_ROOT, *thumb_name.split('/'))
            os.makedirs(os.path.dirname(thumb_path), exist_ok=True)

            # with: يغلق ملف المصدر (على Windows كان يبقى مفتوحاً فيمنع الحذف/النقل لاحقاً)
            with Image.open(source.path) as image:
                image.thumbnail((400, 300), Image.Resampling.LANCZOS)
                if thumb_path.lower().endswith(('.jpg', '.jpeg')) and image.mode not in ('RGB', 'L'):
                    image = image.convert('RGB')  # JPEG لا يدعم الشفافية (RGBA/P)
                image.save(thumb_path)

            old_name = self.thumbnail.name if self.thumbnail else ''
            self.thumbnail.name = thumb_name
            Post.objects.filter(pk=self.pk).update(thumbnail=thumb_name)

            # حذف ملف المصغرة القديمة إن اختلف الاسم (وكان مساراً نسبياً صالحاً داخل MEDIA_ROOT)
            if old_name and old_name != thumb_name and ':' not in old_name and not old_name.startswith(('/', '\\')):
                root = os.path.abspath(settings.MEDIA_ROOT)
                old_path = os.path.abspath(os.path.join(root, *old_name.split('/')))
                if old_path.startswith(root + os.sep) and os.path.isfile(old_path):
                    try:
                        os.remove(old_path)
                    except OSError:
                        pass
        except Exception as e:
            logging.getLogger(__name__).warning("خطأ في إنشاء الصورة المصغرة للمنشور %s: %s", self.pk, e)

    def get_absolute_url(self):
        return reverse("post_detail", kwargs={"slug": self.slug})

    @property
    def deadline_passed(self):
        return bool(self.deadline) and self.deadline < timezone.localdate()

    @property
    def days_to_deadline(self):
        if not self.deadline:
            return None
        return (self.deadline - timezone.localdate()).days

    @property
    def is_scheduled(self):
        return self.status == self.Status.PUBLISHED and bool(self.publish_date) and self.publish_date > timezone.now()

    def increment_views(self):
        Post.objects.filter(pk=self.pk).update(views=models.F("views") + 1)

    @property
    def comments_total(self):
        """
        عدد التعليقات المعتمدة فقط. يستخدم التجميع approved_comments_count إن وُجد (قوائم with_comment_count)
        وإلا استعلاماً واحداً. القوالب القديمة تستخدم post.comments.count (يحسب غير المعتمدة أيضاً)؛
        الأصح استخدام هذه الخاصية أو approved_comments_count.
        """
        annotated = self.__dict__.get('approved_comments_count')
        if annotated is not None:
            return annotated
        return self.comments.filter(is_approved=True).count()

    @property
    def author_name(self):
        """اسم الكاتب للعرض؛ «كاتب سابق» إذا حُذف حسابه."""
        if self.author_id is None:
            return 'كاتب سابق'
        return self.author.get_full_name() or self.author.username

    @property
    def author_initial(self):
        """أول حرف من اسم الكاتب لصورة الأفاتار الحرفية."""
        if self.author_id is None:
            return "؟"
        return (self.author.first_name or self.author.username or "?")[:1].upper()

    @property
    def display_title(self):
        return self.seo_title or self.title

    @property
    def display_description(self):
        import html as _html
        import re as _re
        from django.utils.text import Truncator
        if self.seo_description or self.excerpt:
            return self.seo_description or self.excerpt
        # من المحتوى: الوسوم تُستبدل بمسافة (وإلا التصقت الكلمات بين الفقرات) ثم قص عند حدّ كلمة
        text = _html.unescape(_re.sub(r'<[^>]+>', ' ', self.content or ''))
        return Truncator(' '.join(text.split())).chars(160)
    
    @property
    def card_image(self):
        """
        صورة البطاقات: المصغرة إن كان مسارها سليماً، وإلا الصورة الرئيسية.
        (منشورات قديمة حُفظت مصغرتها بمسار Windows مطلق مثل C:\\Users\\... فتظهر مكسورة)
        """
        # المصغرة فقط إن كان ملفها موجوداً فعلاً (مسارات Windows قديمة أو ملفات ضاعت من الـ volume)
        from .images import file_exists
        if file_exists(self.thumbnail):
            return self.thumbnail
        return self.get_main_image

    @property
    def get_main_image(self):
        """الصورة الرئيسية (الأفضلية للجديدة ثم القديمة)، مع تخطي ملف مفقود من التخزين."""
        from .images import file_exists
        for f in (self.featured_image, self.image):
            if f and (not getattr(f, '_committed', True) or file_exists(f)):
                return f
        return None


class PostRevision(models.Model):
    """نسخة سابقة من المنشور تُحفظ تلقائياً قبل كل تعديل، ويمكن استرجاعها."""
    KEEP_LAST = 20

    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name='revisions', verbose_name="المنشور")
    title = models.CharField(max_length=200, verbose_name="العنوان")
    excerpt = models.TextField(blank=True, verbose_name="الملخص")
    content = models.TextField(verbose_name="المحتوى")
    status = models.CharField(max_length=10, verbose_name="الحالة")
    edited_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                  verbose_name="بواسطة")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="تاريخ النسخة")

    class Meta:
        verbose_name = 'نسخة سابقة'
        verbose_name_plural = 'النسخ السابقة'
        ordering = ['-created_at', '-id']

    def __str__(self):
        return f'{self.title} — {self.created_at:%Y-%m-%d %H:%M}'

    def get_status_display(self):
        return dict(Post.Status.choices).get(self.status, self.status)

    @classmethod
    def snapshot(cls, post, user=None):
        """يحفظ نسخة من حالة المنشور الحالية في قاعدة البيانات ويحذف ما زاد عن KEEP_LAST."""
        rev = cls.objects.create(
            post=post, title=post.title, excerpt=post.excerpt or '', content=post.content or '',
            status=post.status, edited_by=user if getattr(user, 'is_authenticated', False) else None,
        )
        old_ids = cls.objects.filter(post=post).values_list('id', flat=True)[cls.KEEP_LAST:]
        cls.objects.filter(id__in=list(old_ids)).delete()
        return rev


class Comment(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name='comments', verbose_name="المنشور")
    name = models.CharField(max_length=100, verbose_name="الاسم")
    email = models.EmailField(verbose_name="البريد الإلكتروني")
    content = models.TextField(verbose_name="المحتوى")
    is_approved = models.BooleanField(default=False, verbose_name="معتمد")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")
    
    class Meta:
        verbose_name = 'تعليق'
        verbose_name_plural = 'التعليقات'
        ordering = ['-created_at']
    
    def __str__(self):
        return f'تعليق بواسطة {self.name} على {self.post.title}'


# مفاتيح كاش معالجات السياق (context processors): تُقرأ في كل عرض صفحة فنخزّنها 60 ثانية
SITE_SETTINGS_CACHE_KEY = 'core:ctx:site_settings'
HERO_CACHE_KEY = 'core:ctx:hero'
CONTEXT_CACHE_SECONDS = 60


class SiteSettings(models.Model):
    site_name =models.CharField(max_length=200, default='موقع التعليم', verbose_name="اسم الموقع")
    site_description = models.TextField(blank=True, null=True, verbose_name="وصف الموقع")
    site_logo = models.ImageField(upload_to='site/', blank=True, null=True, verbose_name="شعار الموقع")
    
    # إعدادات المحتوى
    default_link_delay = models.IntegerField(default=30, help_text='التأخير الافتراضي بالثواني', verbose_name="تأخير الرابط الافتراضي")
    allow_comments = models.BooleanField(default=True, verbose_name="السماح بالتعليقات")
    require_comment_approval = models.BooleanField(default=True, verbose_name="يتطلب موافقة على التعليقات")
    
    # إعدادات النظام
    maintenance_mode = models.BooleanField(default=False, verbose_name="وضع الصيانة")
    contact_email = models.EmailField(default='contact@example.com', verbose_name="البريد الإلكتروني للتواصل")
    
    # وسائل التواصل الاجتماعي
    facebook_url = models.URLField(blank=True, null=True, verbose_name="رابط الفيسبوك")
    instagram_url = models.URLField(blank=True, null=True, verbose_name="رابط إنستغرام")
    youtube_url = models.URLField(blank=True, null=True, verbose_name="رابط يوتيوب")
    
    # الإعلانات
    ads_enabled = models.BooleanField(default=False, verbose_name="تفعيل الإعلانات في الموقع",
                                      help_text="مغلق افتراضياً. للمعاينة بدون تفعيل: افتح أي صفحة بـ ?ads_preview=1 وأنت مسجل كمشرف")
    adsense_client = models.CharField(max_length=40, blank=True, verbose_name="معرف Google AdSense",
                                      help_text="مثل ca-pub-1234567890123456 — يُحمَّل سكربت AdSense فقط عند تعبئته وتفعيل الإعلانات")
    ads_txt = models.TextField(blank=True, verbose_name="محتوى ads.txt",
                               help_text="يُعرض على /ads.txt — شبكة الإعلانات (مثل AdSense) تعطيك السطر المطلوب")

    # صفحات قانونية (فارغة = نص افتراضي يصف ما يجمعه الموقع فعلاً)
    about_content = models.TextField(blank=True, verbose_name="نص صفحة من نحن")
    privacy_content = models.TextField(blank=True, verbose_name="نص سياسة الخصوصية")
    terms_content = models.TextField(blank=True, verbose_name="نص شروط الاستخدام")

    # التواريخ
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="تاريخ التحديث")
    
    def __str__(self):
        return self.site_name

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        cache.delete('site_maintenance_mode')  # يطبق وضع الصيانة فوراً
        cache.delete('kz_ad_slots')
        cache.delete(SITE_SETTINGS_CACHE_KEY)  # إعدادات الموقع في معالج السياق

    class Meta:
        verbose_name = 'إعدادات الموقع'
        verbose_name_plural = 'إعدادات الموقع'

class heroSection(models.Model):
    title = models.CharField(max_length=200, verbose_name="العنوان")
    subtitle = models.CharField(max_length=300, blank=True, verbose_name="العنوان الفرعي")
    background_image = models.ImageField(upload_to='site/hero/', blank=True, null=True, verbose_name="صورة الخلفية")

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        cache.delete(HERO_CACHE_KEY)

    class Meta:
        verbose_name = 'hero قسم'
        verbose_name_plural = 'hero قسم'


class SystemLog(models.Model):
    """سجلات النظام"""
    LOG_TYPES = (
        ('info', 'معلومات'),
        ('warning', 'تحذير'),
        ('error', 'خطأ'),
        ('security', 'أمني'),
    )
    
    log_type = models.CharField(max_length=20, choices=LOG_TYPES, default='info', verbose_name="نوع السجل")
    message = models.TextField(verbose_name="الرسالة")
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="المستخدم")
    ip_address = models.GenericIPAddressField(null=True, blank=True, verbose_name="عنوان IP")
    user_agent = models.TextField(blank=True, null=True, verbose_name="معلومات المتصفح")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")
    
    def __str__(self):
        return f"{self.get_log_type_display()} - {self.message[:50]}"
    
    class Meta:
        ordering = ['-created_at']
        verbose_name = 'سجل النظام'
        verbose_name_plural = 'سجلات النظام'


class UserProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile', verbose_name="المستخدم")
    full_name = models.CharField(max_length=255, blank=True, verbose_name="الاسم الكامل")
    bio = models.TextField(blank=True, null=True, verbose_name="السيرة الذاتية")
    profile_image = models.ImageField(upload_to='profile_images/', blank=True, null=True, verbose_name="صورة الملف الشخصي")
    phone = models.CharField(max_length=20, blank=True, null=True, verbose_name="الهاتف")
    birth_date = models.DateField(blank=True, null=True, verbose_name="تاريخ الميلاد")
    
    # الصلاحيات
    is_content_editor = models.BooleanField(default=False, verbose_name='محرر محتوى')
    can_manage_comments = models.BooleanField(default=False, verbose_name='يمكنه إدارة التعليقات')
    can_manage_categories = models.BooleanField(default=False, verbose_name='يمكنه إدارة الأقسام')

    # الإحصائيات
    posts_count = models.IntegerField(default=0, verbose_name="عدد المنشورات")
    comments_count = models.IntegerField(default=0, verbose_name="عدد التعليقات")
    last_active = models.DateTimeField(auto_now=True, verbose_name="آخر نشاط")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="تاريخ التحديث")
    
    def __str__(self):
        return f'{self.user.username} Profile'
    
    class Meta:
        verbose_name = 'ملف المستخدم'
        verbose_name_plural = 'ملفات المستخدمين'

    def update_stats(self):
        """تحديث إحصائيات المستخدم"""
        self.posts_count = self.user.posts.count()
        self.comments_count = Comment.objects.filter(post__author=self.user).count()
        self.save(update_fields=['posts_count', 'comments_count'])




@receiver(post_delete, sender=SiteSettings)
def clear_site_settings_cache_on_delete(sender, **kwargs):
    # الحذف الجماعي (queryset.delete / الحذف المتسلسل) لا يستدعي model.delete()، فنعتمد الإشارة
    cache.delete_many(['site_maintenance_mode', 'kz_ad_slots', SITE_SETTINGS_CACHE_KEY])


@receiver(post_delete, sender=heroSection)
def clear_hero_cache_on_delete(sender, **kwargs):
    cache.delete(HERO_CACHE_KEY)


@receiver(models.signals.pre_save)
def normalize_image_uploads(sender, instance, **kwargs):
    """كل صورة مرفوعة في تطبيق core بصيغة لا تعرضها المتصفحات (BMP/TIFF/ICO/...) تتحوّل إلى PNG/JPEG."""
    if sender._meta.app_label != 'core':
        return
    from .images import normalize_upload
    for field in sender._meta.fields:
        if isinstance(field, models.ImageField):
            normalize_upload(getattr(instance, field.attname))


@receiver(post_save, sender=User)
def create_user_profile(sender, instance, created, **kwargs):
    if created:
        UserProfile.objects.create(user=instance)

@receiver(post_save, sender=User)
def save_user_profile(sender, instance, **kwargs):
    if hasattr(instance, 'profile'):
        instance.profile.save()

class SavedPost(models.Model):
    """منشور حفظه القارئ ليرجع إليه (قائمة «المحفوظات»)."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='saved_posts', verbose_name='المستخدم')
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name='saved_by', verbose_name='المنشور')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='تاريخ الحفظ')

    class Meta:
        verbose_name = 'منشور محفوظ'
        verbose_name_plural = 'المنشورات المحفوظة'
        ordering = ['-created_at']
        constraints = [models.UniqueConstraint(fields=['user', 'post'], name='unique_saved_post')]

    def __str__(self):
        return f'{self.user} ← {self.post}'


class PostLike(models.Model):
    """إعجاب القارئ بمنشور (يظهر عدده على المنشور وفي قائمة «أعجبني»)."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='liked_posts', verbose_name='المستخدم')
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name='likes', verbose_name='المنشور')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='تاريخ الإعجاب')

    class Meta:
        verbose_name = 'إعجاب'
        verbose_name_plural = 'الإعجابات'
        ordering = ['-created_at']
        constraints = [models.UniqueConstraint(fields=['user', 'post'], name='unique_post_like')]

    def __str__(self):
        return f'{self.user} ♥ {self.post}'
