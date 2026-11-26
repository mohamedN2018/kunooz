from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import login, authenticate, logout, update_session_auth_hash
from django.core.paginator import Paginator, EmptyPage, PageNotAnInteger
from django.db.models import Q, Count, Sum, Min
from django.core.cache import cache
from django.utils import timezone
from django.http import JsonResponse, HttpResponseForbidden, HttpResponse, Http404
from django.contrib import messages
from django.db import connection, transaction
import django
from django.contrib.auth.models import User
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from django.utils.encoding import force_bytes, force_str
from django.utils.html import strip_tags
from django.utils.text import Truncator
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET
from django.conf import settings
from django.urls import reverse

from .models import *
from .forms import *
from . import ratelimit
from . import search as search_utils
from .requestinfo import is_bot_request, is_prefetch
import hashlib
import json
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

# ======== دوال المساعدة ========
from .reader import reaction_state  # noqa: E402
from .models import PostLike, SavedPost  # noqa: E402


def is_content_editor(user):
    """التحقق من أن المستخدم محرر محتوى"""
    return user.is_authenticated and (
        user.is_staff or 
        (hasattr(user, 'profile') and user.profile.is_content_editor)
    )

def get_search_suggestions(query):
    """الحصول على اقتراحات البحث"""
    if len(query) < 2:
        return []

    # المنشورات المنشورة فقط حتى لا تظهر عناوين المسودات للزوار (مطابقة عربية متسامحة على أول 3 أحرف)
    title_q = search_utils.title_matches_q(query[:3])
    if title_q is None:
        return []
    suggestions = Post.objects.live().filter(title_q).values_list('title', flat=True).distinct()[:5]

    return list(suggestions)


def get_section_category(category_type):
    """
    أول فئة من النوع المطلوب أو None.
    كان get_object_or_404 يُرجع 404 لصفحة القسم كاملة إذا لم توجد فئة،
    ويُرجع خطأ 500 (MultipleObjectsReturned) إذا وُجدت أكثر من فئة من نفس النوع.
    """
    return Category.objects.filter(category_type=category_type).order_by('id').first()


@require_GET
def health(request):
    """لفحص Dokploy/Docker (كان يطلب /health كل 30 ثانية ويحصل على 404). يتحقق من قاعدة البيانات."""
    from django.db import connection
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
    except Exception:
        return JsonResponse({'status': 'error', 'db': False}, status=503)
    return JsonResponse({'status': 'ok', 'db': True, 'version': settings.APP_VERSION})


def robots_txt(request):
    lines = [
        "User-agent: *",
        "Disallow: /admin/",
        "Disallow: /control/",
        "Disallow: /staff/",
        "Disallow: /analytics/",
        "Disallow: /ads/",
        "Disallow: /dashboard/",
        "Disallow: /profile/",
        "Disallow: /my-posts/",
        "Disallow: /create-post/",
        "Disallow: /edit-post/",
        "Disallow: /autocomplete_search/",
        "Disallow: /preview-post/",
        "Disallow: /editor/",
        "Disallow: /content/",
        "Disallow: /login/",
        "Disallow: /register/",
        "Disallow: /password-reset",
        "Disallow: /reset/",
        "Disallow: /logout/",
        "Disallow: /change-password/",
        "Disallow: /delete-account/",
        "Disallow: /t/",
        "",
        f"Sitemap: https://{settings.MAIN_DOMAIN}/sitemap.xml",
    ]
    return HttpResponse("\n".join(lines) + "\n", content_type="text/plain")

# ======== الصفحات الرئيسية ========
def home(request):
    """الصفحة الرئيسية"""
    published = Post.objects.live()

    def latest(category_type):
        # with_card_data: الكاتب وملفه والوسوم وعدد التعليقات المعتمدة بدفعات ثابتة (بلا N+1 لكل بطاقة)
        return list(published.filter(category__category_type=category_type).with_card_data()
                    .order_by('-publish_date')[:6])

    # الأعداد الحقيقية لكل قسم (القالب كان يعرض عدد الشريحة المحدودة بـ 6 فيظهر "6+" دائماً كحد أقصى)
    counts = dict(
        published.values_list('category__category_type').annotate(n=Count('id')).values_list('category__category_type', 'n')
    )

    # url_media و hero_sections يأتيان من context processors
    return render(request, 'home.html', {
        'courses_posts': latest('courses'),
        'articles_posts': latest('articles'),
        'grants_posts': latest('grants'),
        'books_posts': latest('books'),
        'section_counts': {key: counts.get(key, 0) for key, _ in Category.CATEGORY_TYPES},
    })


# ======== صفحات الأقسام (قائمة موحّدة: templates/sections/_section_base.html) ========
SECTION_PAGE_SIZE = 12


def _paginate(request, posts_qs):
    """12 بطاقة للصفحة بدفعات ثابتة الاستعلامات (الفئة/الكاتب/الوسوم/عدد التعليقات المعتمدة)."""
    return Paginator(posts_qs.with_card_data(), SECTION_PAGE_SIZE).get_page(request.GET.get('page'))


def _pick(value, allowed, default=''):
    """قيمة معامل GET من قائمة بيضاء؛ غيرها → الافتراضي (لا نعيد قيماً خاماً إلى القالب)."""
    return value if value in allowed else default


def _base_numbers(posts_qs):
    """أرقام حقيقية لمجموعة منشورات ظاهرة: العدد والمشاهدات والكتّاب (استعلام واحد)."""
    agg = posts_qs.order_by().aggregate(n=Count('id'), views=Sum('views'), authors=Count('author', distinct=True))
    return {key: agg[key] or 0 for key in ('n', 'views', 'authors')}


def _stat(label, value, icon):
    return {'label': label, 'value': value, 'icon': icon}


def articles(request):
    """صفحة المقالات"""
    category = get_section_category('articles')
    base = Post.objects.live().filter(category__category_type='articles')
    posts_list = base.select_related('category', 'author').order_by('-publish_date')

    # إحصائيات حقيقية (على المنشورات الظاهرة فقط: المجدولة/المسودات لا تُحسب للزوار)
    nums = _base_numbers(base)
    total_comments = Comment.objects.filter(post__in=base.order_by().values('pk'), is_approved=True).count()

    # المقالات المميزة: الأكثر مشاهدة (100+)
    featured_posts = list(posts_list.filter(views__gte=100).with_card_data()[:2])

    # التصفية
    category_filter = request.GET.get('category', '')
    sort_by = _pick(request.GET.get('sort'), ('newest', 'popular', 'commented'), 'newest')

    if category_filter:
        posts_list = posts_list.filter(category__name=category_filter)

    if sort_by == 'popular':
        posts_list = posts_list.order_by('-views')
    elif sort_by == 'commented':
        # التعليقات المعتمدة فقط (كان Count('comments') يحسب غير المعتمدة أيضاً)
        posts_list = posts_list.with_comment_count().order_by('-approved_comments_count', '-publish_date')

    posts = _paginate(request, posts_list)

    # التصنيفات المتاحة (عدد المنشورات الظاهرة فقط)
    available_categories = Category.objects.filter(
        category_type='articles'
    ).annotate(post_count=live_post_count()).order_by('-post_count')

    return render(request, 'articles.html', {
        'section': 'articles',
        'category': category,
        'posts': posts,
        'title': 'المقالات',
        'stats': [
            _stat('مقال منشور', nums['n'], 'articles'),
            _stat('كاتب', nums['authors'], 'users'),
            _stat('مشاهدة', nums['views'], 'eye'),
            _stat('تعليق معتمد', total_comments, 'message'),
        ],
        'total_posts': nums['n'],
        'total_authors': nums['authors'],
        'total_views': nums['views'],
        'total_comments': total_comments,
        'featured_posts': featured_posts,
        'available_categories': available_categories,
        'current_category_filter': category_filter,
        'current_sort': sort_by,
        'active_filters': bool(category_filter),
        'show_author': True,
    })


def books(request):
    """صفحة الكتب والملخصات"""
    category = get_section_category('books')
    base = Post.objects.live().filter(category__category_type='books')
    posts_list = base.select_related('category', 'author').order_by('-publish_date')

    # إحصائيات حقيقية: النوع من الحقل Post.subtype (ومن تخمين العنوان للصفوف غير المحدَّدة)
    nums = _base_numbers(base)
    total_books = base.of_subtype('book').count()
    total_summaries = base.of_subtype('summary').count()

    # التصفية
    book_type = _pick(request.GET.get('type'), ('book', 'summary'))
    book_category = request.GET.get('category', '')
    sort_by = _pick(request.GET.get('sort'), ('newest', 'downloads', 'popular'), 'newest')

    if book_type:
        posts_list = posts_list.of_subtype(book_type)
    if book_category:
        posts_list = posts_list.filter(category__name=book_category)

    if sort_by in ('downloads', 'popular'):  # لا يوجد عدّاد تنزيلات: المشاهدات هي المقياس الفعلي
        posts_list = posts_list.order_by('-views')

    posts = _paginate(request, posts_list)

    # الأكثر مشاهدة (بيانات حقيقية فقط: ما له مشاهدات)
    recommended_books = list(base.filter(views__gt=0).select_related('category', 'author')
                             .with_card_data().order_by('-views')[:2])

    # التصنيفات المتاحة (عدد المنشورات الظاهرة فقط)
    available_categories = Category.objects.filter(
        category_type='books'
    ).annotate(post_count=live_post_count()).order_by('-post_count')

    return render(request, 'books.html', {
        'section': 'books',
        'category': category,
        'posts': posts,
        'title': 'الكتب والملخصات',
        'stats': [
            _stat('كتاب', total_books, 'book'),
            _stat('ملخص', total_summaries, 'file-text'),
            _stat('كاتب', nums['authors'], 'users'),
            _stat('مشاهدة', nums['views'], 'eye'),
        ],
        'total_books': total_books,
        'total_summaries': total_summaries,
        'total_downloads': nums['views'],  # اسم قديم: القيمة هي المشاهدات
        'total_views': nums['views'],
        'total_authors': nums['authors'],
        'recommended_books': recommended_books,
        'available_categories': available_categories,
        'current_type': book_type,
        'current_category': book_category,
        'current_sort': sort_by,
        'active_filters': bool(book_type or book_category),
    })


def courses(request):
    """صفحة الكورسات"""
    category = get_section_category('courses')
    base = Post.objects.live().filter(category__category_type='courses')
    posts_list = base.select_related('category', 'author').order_by('-publish_date')
    nums = _base_numbers(base)

    # التصفية
    course_category = request.GET.get('category', '')
    sort_by = _pick(request.GET.get('sort'), ('newest', 'popular', 'commented'), 'newest')

    # ?category=abc كان يُسبب خطأ 500 لأن المعرف ليس رقماً
    if course_category.isdigit():
        posts_list = posts_list.filter(category__id=course_category)
    else:
        course_category = ''

    if sort_by == 'popular':
        posts_list = posts_list.order_by('-views')
    elif sort_by == 'commented':
        posts_list = posts_list.with_comment_count().order_by('-approved_comments_count', '-publish_date')

    posts = _paginate(request, posts_list)

    # التصنيفات المتاحة (عدد المنشورات الظاهرة فقط)
    categories = Category.objects.filter(
        category_type='courses'
    ).annotate(post_count=live_post_count()).order_by('-post_count')
    topics = sum(1 for c in categories if c.post_count)

    return render(request, 'courses.html', {
        'section': 'courses',
        'category': category,
        'posts': posts,
        'title': 'الكورسات',
        'stats': [
            _stat('كورس متاح', nums['n'], 'courses'),
            _stat('تصنيف', topics, 'folder'),
            _stat('ناشر', nums['authors'], 'users'),
            _stat('مشاهدة', nums['views'], 'eye'),
        ],
        'categories': categories,
        'current_category': course_category,
        'current_sort': sort_by,
        'active_filters': bool(course_category),
    })


def grants(request):
    """صفحة المنح والتدريبات"""
    category = get_section_category('grants')
    base = Post.objects.live().filter(category__category_type='grants')
    posts_list = base.select_related('category', 'author').order_by('-publish_date')
    today = timezone.localdate()
    soon_limit = today + timezone.timedelta(days=30)

    # فرص مميزة: وسمها المحرر بكلمة «مميز» أو «ممولة» في الكلمات المفتاحية
    featured_grants = list(posts_list.filter(
        Q(seo_keywords__icontains='مميز') | Q(seo_keywords__icontains='ممولة')
    ).with_card_data()[:2])

    # إحصاءات حقيقية للقسم كله (استعلام واحد): المتاحة، الموعد خلال 30 يوماً، منح، تدريبات
    open_q = Q(deadline__isnull=True) | Q(deadline__gte=today)
    agg = base.order_by().aggregate(
        open=Count('id', filter=open_q),
        soon=Count('id', filter=Q(deadline__gte=today, deadline__lte=soon_limit)),
        scholarships=Count('id', filter=subtype_q('scholarship')),
        trainings=Count('id', filter=subtype_q('training')),
    )

    # التصفية
    grant_type = _pick(request.GET.get('type'), ('scholarship', 'training'))  # قائمة بيضاء
    sort_by = _pick(request.GET.get('sort'), ('deadline', 'newest', 'funding', 'popular'), 'deadline')

    if grant_type:
        posts_list = posts_list.of_subtype(grant_type)

    if sort_by == 'newest':
        posts_list = posts_list.order_by('-publish_date')
    elif sort_by == 'funding':
        posts_list = posts_list.filter(seo_keywords__icontains='ممولة').order_by('-publish_date')
    elif sort_by == 'popular':
        posts_list = posts_list.order_by('-views')
    else:  # deadline
        # الفرص المفتوحة الأقرب موعداً أولاً، ثم بدون موعد، ثم المنتهية
        from django.db.models import Case, When, IntegerField
        posts_list = posts_list.annotate(_dl_group=Case(
            When(deadline__gte=today, then=0), When(deadline__isnull=True, then=1), default=2,
            output_field=IntegerField(),
        )).order_by('_dl_group', 'deadline', '-publish_date')

    posts = _paginate(request, posts_list)

    return render(request, 'grants.html', {
        'section': 'grants',
        'category': category,
        'posts': posts,
        'title': 'المنح والتدريبات',
        'stats': [
            _stat('فرصة متاحة', agg['open'], 'grants'),
            _stat('موعدها خلال 30 يوماً', agg['soon'], 'hourglass'),
            _stat('منحة دراسية', agg['scholarships'], 'graduation'),
            _stat('تدريب', agg['trainings'], 'target'),
        ],
        'featured_grants': featured_grants,
        'upcoming_deadlines': agg['soon'],
        'current_type': grant_type,
        'current_sort': sort_by,
        'active_filters': bool(grant_type),
    })


# ======== صفحات الفئة والكاتب والوسم (نفس هيكل القائمة) ========
def category_posts(request, slug):
    """منشورات فئة واحدة: /category/<slug>/ (404 لفئة غير موجودة)."""
    category = get_object_or_404(Category, slug=slug)
    base = Post.objects.live().filter(category=category)
    posts_list = base.select_related('category', 'author').order_by('-publish_date', '-id')
    nums = _base_numbers(base)

    sort_by = _pick(request.GET.get('sort'), ('newest', 'popular', 'commented'), 'newest')
    if sort_by == 'popular':
        posts_list = posts_list.order_by('-views')
    elif sort_by == 'commented':
        posts_list = posts_list.with_comment_count().order_by('-approved_comments_count', '-publish_date')

    siblings = Category.objects.filter(category_type=category.category_type).annotate(
        post_count=live_post_count()).order_by('-post_count', 'name')

    return render(request, 'category_posts.html', {
        'section': category.category_type,
        'section_label': category.get_category_type_display(),
        'category': category,
        'posts': _paginate(request, posts_list),
        'title': category.name,
        'stats': [
            _stat('منشور', nums['n'], 'file-text'),
            _stat('كاتب', nums['authors'], 'users'),
            _stat('مشاهدة', nums['views'], 'eye'),
        ],
        'siblings': siblings,
        'current_sort': sort_by,
        'active_filters': False,
        'show_author': True,
    })


def author_posts(request, id):
    """صفحة الكاتب العامة: /author/<id>/ — لا تظهر إلا لمن له منشور ظاهر (لا نكشف وجود حسابات بلا نشر)."""
    author = get_object_or_404(User.objects.select_related('profile'), pk=id, is_active=True)
    base = Post.objects.live().filter(author=author)
    nums = _base_numbers(base)
    if not nums['n']:
        raise Http404('لا منشورات لهذا الكاتب')

    posts_list = base.select_related('category', 'author').order_by('-publish_date', '-id')
    sort_by = _pick(request.GET.get('sort'), ('newest', 'popular'), 'newest')
    if sort_by == 'popular':
        posts_list = posts_list.order_by('-views')
    sections = base.order_by().values('category__category_type').distinct().count()

    return render(request, 'author_posts.html', {
        'section': '',
        'author': author,
        'author_name': author.get_full_name() or author.username,  # نفس منطق Post.author_name
        'author_initial': (author.first_name or author.username or '?')[:1].upper(),
        'posts': _paginate(request, posts_list),
        'title': author.get_full_name() or author.username,
        'stats': [
            _stat('منشور', nums['n'], 'file-text'),
            _stat('مشاهدة', nums['views'], 'eye'),
            _stat('قسم', sections, 'folder'),
        ],
        'current_sort': sort_by,
        'active_filters': False,
    })


# ======== تفاصيل المنشور ========
VIEW_COUNT_WINDOW_SECONDS = 12 * 3600  # مشاهدة واحدة لكل زائر/منشور كل 12 ساعة


def should_count_view(request, post):
    """
    هل تُحتسب هذه الزيارة مشاهدة جديدة للمنشور؟ (كان UPDATE يُنفَّذ مع كل GET، فتتضخم العدّادات بالتحديث والبوتات).
    لا تُحتسب: غير GET، الجلب المسبق للمتصفح، البوتات، طاقم الموقع وكاتب المنشور،
    وأي زيارة مكررة لنفس الزائر (IP + User-Agent) لنفس المنشور خلال 12 ساعة.
    الـ cache الافتراضي لكل عملية (تقريبي)، ودقيق مع Redis.
    """
    if request.method != 'GET' or is_prefetch(request) or is_bot_request(request):
        return False
    user = request.user
    if user.is_authenticated and (user.is_staff or post.author_id == user.id):
        return False
    ident = hashlib.sha256(ratelimit.client_ip(request).encode()).hexdigest()[:24]
    # cache.add ذري: تنجح لأول طلب فقط خلال النافذة
    return cache.add('postview:%s:%s' % (post.pk, ident), 1, VIEW_COUNT_WINDOW_SECONDS)


def post_detail(request, slug):
    """عرض منشور معين"""
    post = get_object_or_404(Post.objects.live().select_related('author', 'author__profile', 'category').prefetch_related('tags'), slug=slug)

    # زيادة عدد المشاهدات (مرة لكل زائر كل 12 ساعة، بدون بوتات ولا جلب مسبق)
    if should_count_view(request, post):
        post.increment_views()
        post.views += 1  # ليظهر الرقم محدَّثاً في نفس الصفحة

    # المنشورات القديمة حُفظت قبل إضافة التنظيف؛ ننظفها عند العرض أيضاً
    post.content = sanitize_html(post.content)
    
    # الحصول على التعليقات المعتمدة فقط
    comments = post.comments.filter(is_approved=True)
    
    # معالجة نموذج التعليق
    site = SiteSettings.objects.first()
    comments_enabled = site.allow_comments if site else True
    if request.method == 'POST' and 'comment_form' in request.POST and not comments_enabled:
        messages.error(request, 'التعليقات مغلقة حالياً.')
        return redirect('post_detail', slug=post.slug)
    if request.method == 'POST' and 'comment_form' in request.POST:
        comment_form = CommentForm(request.POST)
        ip = ratelimit.client_ip(request)
        # حقل مخفي للبوتات (honeypot) + حد للتعليقات لكل IP
        if request.POST.get('website'):
            return redirect('post_detail', slug=post.slug)
        if ratelimit.is_limited('comment', ip, COMMENT_MAX_PER_HOUR):
            messages.error(request, 'أرسلت تعليقات كثيرة. حاول لاحقاً.')
            return redirect('post_detail', slug=post.slug)
        if comment_form.is_valid():
            ratelimit.hit('comment', ip, 3600)
            comment = comment_form.save(commit=False)
            comment.post = post
            
            # إذا كان المستخدم مسجل دخول، استخدام معلوماته
            if request.user.is_authenticated:
                comment.name = f"{request.user.first_name} {request.user.last_name}".strip()
                if not comment.name:
                    comment.name = request.user.username
                comment.email = request.user.email
            
            # إعدادات الموقع (كانت معرفة في لوحة التحكم دون أي تأثير)
            comment.is_approved = not (site.require_comment_approval if site else True)
            comment.save()
            if comment.is_approved:
                messages.success(request, 'تم نشر تعليقك، شكراً لك.')
            else:
                messages.success(request, 'تم إرسال تعليقك بنجاح، سيظهر بعد المراجعة.')
            return redirect('post_detail', slug=post.slug)
    else:
        comment_form = CommentForm()
    
    # الحصول على المنشورات المشابهة
    similar_posts = Post.objects.live().filter(
        category=post.category,
    ).exclude(id=post.id).with_card_data().order_by('-publish_date')[:4]

    return render(request, 'post_detail.html', {
        'post': post,
        'comments': comments,
        'comment_form': comment_form,
        'similar_posts': similar_posts,
        'comments_enabled': comments_enabled,
        'reaction': reaction_state(request.user, post),
    })


@login_required
def post_preview(request, id):
    """معاينة منشور غير منشور (مسودة/مجدول/خاص) — للكاتب أو المحرر أو الـ staff فقط، وغير قابلة للأرشفة."""
    post = get_object_or_404(Post.objects.select_related('author', 'author__profile', 'category'), id=id)
    if not (request.user.is_staff or post.author_id == request.user.id):
        return HttpResponseForbidden("ليس لديك صلاحية لمعاينة هذا المنشور")
    post.content = sanitize_html(post.content)
    messages.info(request, f'معاينة — حالة المنشور: {post.get_status_display()}' + (' (مجدول)' if post.is_scheduled else ''))
    response = render(request, 'post_detail.html', {
        'post': post,
        'comments': post.comments.none(),
        'comment_form': CommentForm(),
        'similar_posts': [],
        'is_preview': True,
    })
    response['X-Robots-Tag'] = 'noindex, nofollow'
    response['Cache-Control'] = 'private, no-store'
    return response


# ======== إنشاء وتعديل المنشورات ========
def can_publish(user):
    """
    من يحق له النشر مباشرة. السلوك القديم (كل محرر ينشر) يبقى افتراضياً؛
    REQUIRE_EDITOR_REVIEW=True يجعل محرر المحتوى غير الـ staff يرسل للمراجعة فقط.
    """
    if user.is_staff or user.is_superuser:
        return True
    return not getattr(settings, 'REQUIRE_EDITOR_REVIEW', False)


def apply_submit_action(request, post):
    """يحدد حالة المنشور حسب الزر المضغوط في نموذج الإنشاء/التعديل."""
    if 'save_draft' in request.POST:
        post.status = Post.Status.DRAFT
    elif 'submit_review' in request.POST:
        post.status = Post.Status.REVIEW
    elif 'publish_now' in request.POST:
        if can_publish(request.user):
            post.status = Post.Status.PUBLISHED
            if not post.publish_date:
                post.publish_date = timezone.now()
        else:
            post.status = Post.Status.REVIEW
            messages.info(request, 'أُرسل المنشور للمراجعة، وسيُنشر بعد موافقة المشرف.')
    elif post.status == Post.Status.PUBLISHED and not can_publish(request.user):
        post.status = Post.Status.REVIEW

@login_required
@user_passes_test(is_content_editor)
def create_post(request):
    """إنشاء منشور جديد"""
    if request.method == 'POST':
        form = PostForm(request.POST, request.FILES)
        
        if form.is_valid():
            try:
                with transaction.atomic():
                    post = form.save(commit=False)
                    post.author = request.user
                    
                    # تحديد الحالة من الزر المضغوط
                    apply_submit_action(request, post)
                    
                    # حفظ المنشور
                    post.save()
                    form.save_tags(post)
                    
                    messages.success(request, f'تم {"نشر" if post.status == Post.Status.PUBLISHED else "حفظ"} المنشور "{post.title}" بنجاح!')
                    
                    # إعادة التوجيه
                    if post.status == Post.Status.PUBLISHED:
                        return redirect('post_detail', slug=post.slug)
                    else:
                        return redirect('edit_post', id=post.id)
                        
            except Exception as e:
                messages.error(request, f'حدث خطأ أثناء حفظ المنشور: {str(e)}')
        else:
            messages.error(request, 'يرجى تصحيح الأخطاء في النموذج')
    else:
        # تهيئة القيم الافتراضية
        initial_data = {
            'link_delay': 30,
            'status': Post.Status.DRAFT,
        }
        
        form = PostForm(initial=initial_data)
    
    categories = Category.objects.all().order_by('name')
    
    return render(request, 'create_post.html', {
        'form': form,
        'categories': categories,
        'can_publish': can_publish(request.user),
        'post_statuses': Post.Status.choices
    })


@login_required
@user_passes_test(is_content_editor)
def edit_post(request, id):
    """تعديل منشور موجود"""
    post = get_object_or_404(Post, id=id)
    categories = Category.objects.all()

    # التحقق من صلاحية المستخدم
    # المحرر غير الـ staff يعدّل منشوراته فقط (الشرط السابق كان صحيحاً دائماً لأي محرر)
    if not (request.user.is_staff or post.author_id == request.user.id):
        return HttpResponseForbidden("ليس لديك صلاحية لتعديل هذا المنشور")
    
    if request.method == 'POST':
        form = PostForm(request.POST, request.FILES, instance=post)
        if form.is_valid():
            try:
                with transaction.atomic():
                    # حفظ نسخة من الحالة السابقة قبل التعديل (لإمكانية الاسترجاع)
                    PostRevision.snapshot(Post.objects.get(pk=post.pk), request.user)
                    post = form.save(commit=False)
                    
                    # معالجة حالة النشر
                    apply_submit_action(request, post)
                    
                    # حفظ التغييرات
                    post.save()
                    form.save_tags(post)
                    
                    messages.success(request, f'تم تحديث المنشور "{post.title}" بنجاح!')
                    
                    # إعادة التوجيه حسب الحالة
                    if post.status == Post.Status.PUBLISHED:
                        return redirect('post_detail', slug=post.slug)
                    else:
                        return redirect('edit_post', id=post.id)
                        
            except Exception as e:
                messages.error(request, f'حدث خطأ أثناء تحديث المنشور: {str(e)}')
    else:
        form = PostForm(instance=post)
    
    return render(request, 'edit_post.html', {
        'form': form,
        'post': post,
        'can_publish': can_publish(request.user),
        'post_statuses': Post.Status.choices,
        'categories': categories,
        'revisions': post.revisions.select_related('edited_by')[:PostRevision.KEEP_LAST],
    })


@login_required
@user_passes_test(is_content_editor)
def restore_revision(request, id, revision_id):
    """استرجاع نسخة سابقة (POST فقط). الحالة الحالية تُحفظ كنسخة أولاً فلا يضيع شيء."""
    if request.method != 'POST':
        return HttpResponseForbidden()
    post = get_object_or_404(Post, id=id)
    if not (request.user.is_staff or post.author_id == request.user.id):
        return HttpResponseForbidden("ليس لديك صلاحية لتعديل هذا المنشور")
    revision = get_object_or_404(PostRevision, id=revision_id, post=post)
    with transaction.atomic():
        PostRevision.snapshot(post, request.user)
        post.title, post.excerpt, post.content = revision.title, revision.excerpt, revision.content
        # نسخة قديمة لم تُراجع لا تُنشر مباشرة عند من لا يملك حق النشر
        if post.status == 'published' and not can_publish(request.user):
            post.status = 'review'
        post.save()
    messages.success(request, f'تم استرجاع نسخة {revision.created_at:%Y-%m-%d %H:%M}. النسخة السابقة محفوظة في السجل.')
    return redirect('edit_post', id=post.id)

@login_required
@user_passes_test(is_content_editor)
def delete_post(request, id):
    if request.method != 'POST':
        return HttpResponseForbidden()

    post = get_object_or_404(Post, id=id, author=request.user)
    title = post.title
    post.delete()
    messages.success(request, f'تم حذف المنشور «{title}».')
    return redirect('my_posts')

# ======== الوسوم ========
def tag_posts(request, slug):
    tag = get_object_or_404(Tag, slug=slug)
    posts = Post.objects.live().filter(tags=tag).order_by('-publish_date', '-id')
    return render(request, 'tag_posts.html', {
        'tag': tag, 'posts': _paginate(request, posts), 'section': '', 'title': f'وسم: {tag.name}',
        'active_filters': False, 'show_author': True,
    })


# ======== قائمة المراجعة ========
@user_passes_test(lambda u: u.is_staff)
def review_queue(request):
    posts = Post.objects.filter(status=Post.Status.REVIEW).with_card_data().order_by('created_at')
    page_obj = Paginator(posts, 20).get_page(request.GET.get('page'))
    return render(request, 'staff/review_queue.html', {'posts': page_obj, 'title': 'منشورات بانتظار المراجعة'})


@user_passes_test(lambda u: u.is_staff)
def approve_post(request, id):
    if request.method != 'POST':
        return HttpResponseForbidden()
    post = get_object_or_404(Post, id=id, status=Post.Status.REVIEW)
    post.status = Post.Status.PUBLISHED
    post.save()
    messages.success(request, f'تم نشر "{post.title}"' + (' (مجدول)' if post.is_scheduled else ''))
    return redirect('review_queue')


# ======== البحث ========
def search(request):
    """صفحة البحث"""
    query = request.GET.get('q', '').strip()
    category_filter = request.GET.get('category', '')
    sort_by = request.GET.get('sort', 'relevance')
    
    # التصفح بالقسم بدون كلمة بحث (روابط Category.get_absolute_url = /search/?category=articles) يعرض منشورات القسم
    if query or category_filter:
        # مطابقة عربية متسامحة (أ/إ/آ/ا، ة/ه، ى/ي، التشكيل) — انظر core/search.py. كل كلمة يجب أن تظهر في أي حقل نصي.
        regexes = search_utils.term_regexes(query)
        base = Post.objects.live()
        if regexes:
            base = base.filter(search_utils.post_matches_q(regexes))
        elif query:
            base = base.none()   # استعلام كله رموز تحكم/تشكيل: لا نتائج بدل إرجاع كل شيء

        # إحصائيات الأقسام لاستعلام البحث بغض النظر عن فلتر القسم (لتظهر الأعداد على الرقائق)، باستعلام واحد
        search_stats = search_utils.section_stats(base)

        # تطبيق فلتر الفئة إذا موجود
        results = base.filter(category__category_type=category_filter) if category_filter else base
        if category_filter:
            search_stats['total'] = search_stats.get(category_filter, 0)

        # تطبيق الترتيب
        if sort_by == 'date':
            results = results.order_by('-publish_date')
        elif sort_by == 'title':
            results = results.order_by('title')
        elif sort_by == 'popularity':
            results = results.order_by('-views')
        elif regexes:  # relevance: تطابق العنوان أولاً ثم الأحدث
            results = results.annotate(relevance=search_utils.relevance_score(regexes)).order_by('-relevance', '-publish_date')
        else:  # relevance بدون كلمات (تصفح قسم)
            results = results.order_by('-publish_date')

    else:
        results = Post.objects.none()
        search_stats = {
            'total': 0,
            'courses': 0,
            'articles': 0,
            'grants': 0,
            'books': 0,
        }
    
    # الترقيم (بطاقات النتائج: الفئة والكاتب والوسوم وعدد التعليقات بدفعات ثابتة)
    paginator = Paginator(results.with_card_data(), 12)
    page = request.GET.get('page', 1)

    try:
        page_obj = paginator.page(page)
    except PageNotAnInteger:
        page_obj = paginator.page(1)
    except EmptyPage:
        page_obj = paginator.page(paginator.num_pages)

    # الفئات المتاحة للفلترة
    available_categories = Category.objects.filter(
        category_type__in=['courses', 'articles', 'grants', 'books']
    ).order_by('category_type').distinct()
    
    return render(request, 'search/search_results.html', {
        'query': query,
        'results': page_obj,
        'search_stats': search_stats,
        'category_filter': category_filter,
        'sort_by': sort_by,
        'available_categories': available_categories,
        'suggestions': get_search_suggestions(query) if query else [],
        'paginator': paginator,
        'popular_terms': ['Python', 'تعلم الآلة', 'منح دراسية', 'برمجة', 'تعليم مجاني', 'كورسات أونلاين'],
    })


def autocomplete_search(request):
    """الإكمال التلقائي للبحث"""
    term = request.GET.get('term', '').strip()
    results = []

    regexes = search_utils.term_regexes(term)
    if regexes:
        # مطابقة عربية متسامحة؛ العنوان أولاً. only(): لا نحمّل المحتوى الكامل لمجرد بناء الرابط.
        posts = (Post.objects.live().filter(search_utils.post_matches_q(regexes))
                 .annotate(relevance=search_utils.relevance_score(regexes))
                 .order_by('-relevance', '-publish_date').only('title', 'slug')[:10])

        for post in posts:
            results.append({
                'title': post.title,
                'url': post.get_absolute_url(),
            })

        category_q = search_utils.title_matches_q(term, fields=('name',))
        for cat in Category.objects.filter(category_q)[:5]:
            results.append({
                'title': cat.name,
                'url': cat.get_absolute_url(),
            })

    return JsonResponse(results, safe=False)


# ======== المصادقة والمستخدمين ========
LOGIN_MAX_ATTEMPTS = 10
LOGIN_WINDOW_SECONDS = 15 * 60
COMMENT_MAX_PER_HOUR = 10


def login_view(request):
    """تسجيل الدخول"""
    if request.user.is_authenticated:
        messages.info(request, 'أنت مسجل الدخول بالفعل!')
        return redirect('home')
    
    ip = ratelimit.client_ip(request)
    target = 'u:' + (request.POST.get('username') or '').strip().lower()[:150]
    if request.method == 'POST' and (ratelimit.is_limited('login', ip, LOGIN_MAX_ATTEMPTS)
                                     or ratelimit.is_limited('login', target, LOGIN_MAX_ATTEMPTS)):
        messages.error(request, 'محاولات دخول كثيرة. حاول مرة أخرى بعد 15 دقيقة.')
        return render(request, 'auth/login.html', {'form': LoginForm()}, status=429)

    if request.method == 'POST':
        form = LoginForm(request, data=request.POST)
        if not form.is_valid():
            ratelimit.hit('login', ip, LOGIN_WINDOW_SECONDS)
            ratelimit.hit('login', target, LOGIN_WINDOW_SECONDS)
        if form.is_valid():
            username = form.cleaned_data.get('username')
            password = form.cleaned_data.get('password')
            remember_me = form.cleaned_data.get('remember_me', False)
            
            user = authenticate(request, username=username, password=password)
            
            if user is not None:
                login(request, user)
                # لا نصفّر عدّاد الـ IP: كان يسمح بتخمين لا نهائي بتسجيل دخول صحيح بين المحاولات
                ratelimit.reset('login', target)
                
                if not remember_me:
                    request.session.set_expiry(0)
                else:
                    request.session.set_expiry(1209600)
                
                messages.success(request, f'مرحباً بك {user.username}!')

                # منع إعادة التوجيه لمواقع خارجية (?next=https://evil.example)
                next_url = request.POST.get('next') or request.GET.get('next')
                if not next_url or not url_has_allowed_host_and_scheme(
                    next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
                ):
                    next_url = 'home'
                return redirect(next_url)
            else:
                messages.error(request, 'اسم المستخدم أو كلمة المرور غير صحيحة!')
        else:
            messages.error(request, 'يرجى تصحيح الأخطاء أدناه.')
    else:
        form = LoginForm()
    
    return render(request, 'auth/login.html', {'form': form})


def register(request):
    """التسجيل"""
    if request.user.is_authenticated:
        messages.info(request, 'أنت مسجل الدخول بالفعل!')
        return redirect('home')
    
    if request.method == 'POST':
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            
            profile, created = UserProfile.objects.get_or_create(
                user=user,
                defaults={
                    "full_name": f"{form.cleaned_data.get('first_name','')} {form.cleaned_data.get('last_name','')}".strip()
                }
            )

            if not created and not profile.full_name:   # الإشارة post_save أنشأت الملف قبل get_or_create
                profile.full_name = f"{form.cleaned_data.get('first_name','')} {form.cleaned_data.get('last_name','')}".strip()
                profile.save(update_fields=['full_name'])
            user.profile = profile   # signal save_user_profile يحفظ user.profile المخزّن؛ لا نتركه نسخة قديمة تمحو الاسم

            login(request, user)
            messages.success(request, f'مرحباً بك {user.username}!')
            return redirect('home')
        else:
            messages.error(request, 'يرجى تصحيح الأخطاء أدناه.')
    else:
        form = RegisterForm()

    return render(request, 'auth/register.html', {'form': form})


@login_required
def logout_view(request):
    """تسجيل الخروج"""
    if request.method == 'POST':
        logout(request)
        messages.success(request, 'تم تسجيل خروجك بنجاح!')
        return redirect('home')
    
    return render(request, 'auth/logout.html')

@login_required
def profile(request):
    """الملف الشخصي"""
    try:
        user_profile = UserProfile.objects.get(user=request.user)
    except UserProfile.DoesNotExist:
        user_profile = UserProfile.objects.create(user=request.user)
    
    # جلب مقالات المستخدم مع الترقيم
    user_posts = Post.objects.filter(author=request.user).order_by('-created_at')
    
    # الترقيم (with_card_data: الفئة والوسوم وعدد التعليقات بدفعات ثابتة بدل استعلامات لكل بطاقة)
    paginator = Paginator(user_posts.with_card_data(), 9)  # 9 مقالات لكل صفحة
    page_number = request.GET.get('page')
    posts_page = paginator.get_page(page_number)
    
    # إحصائيات المستخدم
    published_posts_count = request.user.posts.filter(status='published').count()
    draft_posts_count = request.user.posts.filter(status='draft').count()
    total_posts = user_posts.count()
    total_views = user_posts.aggregate(total_views=Sum('views'))['total_views'] or 0
    comments_count = Comment.objects.filter(post__author=request.user).count()
    
    # حساب الأيام النشطة
    days_active = (timezone.now() - request.user.date_joined).days
    days_active = max(days_active, 1)  # على الأقل يوم واحد
    
    # حساب متوسط المشاهدات لكل مقال
    avg_views_per_post = total_views / total_posts if total_posts > 0 else 0
    
    # حساب نسبة التعليقات للإنجازات
    comments_width = min((comments_count / 10) * 100, 100) if comments_count > 0 else 0
    
    # النشاط الأخير
    recent_activities = []
    
    # إضافة المنشورات الجديدة كنشاط
    recent_posts = user_posts.select_related('category')[:5]  # القالب أدناه يقرأ post.category.name
    for post in recent_posts:
        recent_activities.append({
            'message': f'أنشأت منشوراً: «{Truncator(post.title).chars(45)}»',
            'details': f'في {post.category.name}',
            'time': post.created_at,
            'icon': 'articles',
            'url': reverse('edit_post', args=[post.id]),
        })
    
    # إضافة التعليقات كنشاط
    recent_comments = Comment.objects.filter(post__author=request.user).select_related('post').order_by('-created_at')[:3]
    for comment in recent_comments:
        recent_activities.append({
            'message': f'تعليق جديد على «{Truncator(comment.post.title).chars(40)}»',
            'details': f'بواسطة {comment.name}',
            'time': comment.created_at,
            'icon': 'message',
            'url': reverse('my_comments') if is_content_editor(request.user) else '',
        })
    
    # إضافة المشاهدات كنشاط
    popular_posts = user_posts.order_by('-views')[:2]
    for post in popular_posts:
        if post.views > 0:
            recent_activities.append({
                'message': f'«{Truncator(post.title).chars(40)}» حصل على {post.views} مشاهدة',
                'details': f'آخر تحديث: {post.updated_at.strftime("%Y-%m-%d")}',
                'time': post.updated_at,
                'icon': 'eye',
                'url': reverse('edit_post', args=[post.id]),
            })
    
    # ترتيب النشاط حسب الوقت
    recent_activities.sort(key=lambda x: x['time'], reverse=True)
    
    if request.method == 'POST':
        form = UserProfileForm(request.POST, request.FILES, instance=user_profile)
        if form.is_valid():
            form.save()
            messages.success(request, 'تم تحديث الملف الشخصي بنجاح!')
            return redirect('profile')
        else:
            messages.error(request, 'يرجى تصحيح الأخطاء أدناه.')
    else:
        form = UserProfileForm(instance=user_profile)
    
    completion = [user_profile.full_name, user_profile.bio, user_profile.profile_image, user_profile.phone, user_profile.birth_date]
    profile_completion = round(100 * sum(1 for v in completion if v) / len(completion))

    return render(request, 'auth/profile.html', {
        'title': 'ملفي الشخصي',
        'is_editor': is_content_editor(request.user),
        'profile_completion': profile_completion,
        'user': request.user,
        'profile': user_profile,
        'form': form,
        'posts': posts_page,  # المنشورات مع الترقيم
        'total_posts': total_posts,
        'published_posts_count': published_posts_count,
        'draft_posts_count': draft_posts_count,
        'total_views': total_views,
        'comments_count': comments_count,
        'days_active': days_active,
        'avg_views_per_post': round(avg_views_per_post, 1),
        'comments_width': comments_width,
        'recent_activities': recent_activities[:5],  # آخر 5 نشاطات
        'recent_comments_count': recent_comments.count(),
    })

@login_required
def change_password(request):
    """تغيير كلمة المرور"""
    if request.method == 'POST':
        form = ChangePasswordForm(request.user, request.POST)
        if form.is_valid():
            user = form.save()
            update_session_auth_hash(request, user)
            messages.success(request, 'تم تغيير كلمة المرور بنجاح!')
            return redirect('profile')
        else:
            messages.error(request, 'يرجى تصحيح الأخطاء أدناه.')
    else:
        form = ChangePasswordForm(request.user)
    
    return render(request, 'auth/change_password.html', {'form': form})

def password_reset_confirm(request, uidb64, token):
    if request.user.is_authenticated:
        messages.info(request, 'أنت مسجل الدخول بالفعل!')
        return redirect('home')

    try:
        uid = force_str(urlsafe_base64_decode(uidb64))
        user = User.objects.get(pk=uid)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        user = None

    if user is not None and default_token_generator.check_token(user, token):
        if request.method == 'POST':
            form = CustomSetPasswordForm(user, request.POST)
            if form.is_valid():
                form.save()
                messages.success(request, 'تم تعيين كلمة المرور الجديدة بنجاح!')
                return redirect('password_reset_complete')
            else:
                messages.error(request, 'يرجى تصحيح الأخطاء أدناه.')
        else:
            form = CustomSetPasswordForm(user)

        return render(request, 'auth/password_reset_confirm.html', {
            'form': form,
            'validlink': True
        })
    else:
        messages.error(request, 'رابط إعادة التعيين غير صالح أو منتهي الصلاحية!')
        return render(request, 'auth/password_reset_confirm.html', {'validlink': False})


# ======== استعادة كلمة المرور ========
RESET_MAX_PER_HOUR = 5


def password_reset_expiry_days():
    """صلاحية رابط الاستعادة بالأيام (من settings.PASSWORD_RESET_TIMEOUT، الافتراضي 3 أيام)."""
    return max(1, round(settings.PASSWORD_RESET_TIMEOUT / 86400))


def password_reset_request(request):
    """طلب إعادة تعيين كلمة المرور.

    الرد واحد سواء وُجد حساب بهذا البريد أم لا (منعاً لكشف الحسابات المسجلة)،
    ومحدود بعدد الطلبات لكل IP.
    """
    if request.user.is_authenticated:
        messages.info(request, 'أنت مسجل الدخول بالفعل!')
        return redirect('home')

    if request.method == 'POST':
        ip = ratelimit.client_ip(request)
        if ratelimit.is_limited('pwreset', ip, RESET_MAX_PER_HOUR):
            messages.error(request, 'محاولات كثيرة. حاول مرة أخرى بعد قليل.')
            return render(request, 'auth/password_reset.html',
                          {'form': CustomPasswordResetForm()}, status=429)

        form = CustomPasswordResetForm(request.POST)
        if form.is_valid():
            ratelimit.hit('pwreset', ip, 3600)
            email = form.cleaned_data['email']
            for user in User.objects.filter(email__iexact=email, is_active=True):
                uid = urlsafe_base64_encode(force_bytes(user.pk))
                token = default_token_generator.make_token(user)
                reset_path = reverse('password_reset_confirm', kwargs={'uidb64': uid, 'token': token})
                reset_url = request.build_absolute_uri(reset_path)
                context = {
                    'email': user.email,
                    'username': user.username,
                    'reset_url': reset_url,
                    'domain': request.get_host(),
                    'site_name': 'كنوز',
                    'user': user,
                    'expiry_days': password_reset_expiry_days(),
                }
                html_message = render_to_string('emails/password_reset_email.html', context)
                try:
                    send_mail(
                        subject='إعادة تعيين كلمة المرور - كنوز',
                        message=strip_tags(html_message),
                        from_email=settings.DEFAULT_FROM_EMAIL,
                        recipient_list=[user.email],
                        html_message=html_message,
                        fail_silently=False,
                    )
                except Exception:
                    logger.exception('password reset email failed (user id=%s)', user.pk)
            # نفس الرد دائماً — لا نكشف إن كان البريد مسجلاً
            return render(request, 'auth/password_reset_done.html', {'email': email, 'expiry_days': password_reset_expiry_days()})
        messages.error(request, 'يرجى إدخال بريد إلكتروني صحيح.')
    else:
        form = CustomPasswordResetForm()

    return render(request, 'auth/password_reset.html', {'form': form})


def password_reset_complete(request):
    """اكتمال إعادة تعيين كلمة المرور"""
    return render(request, 'auth/password_reset_complete.html')


# ======== لوحات التحكم ========
@login_required
def dashboard(request):
    """لوحة تحكم المستخدم"""
    user = request.user
    posts = Post.objects.filter(author=user).with_card_data().order_by('-created_at')[:10]

    total_posts = Post.objects.filter(author=user).count()
    published_posts = Post.objects.filter(author=user, status='published').count()
    draft_posts = Post.objects.filter(author=user, status='draft').count()
    total_views = Post.objects.filter(author=user).aggregate(total_views=Sum('views'))['total_views'] or 0
    
    return render(request, 'dashboard.html', {
        'user': user,
        'posts': posts,
        'total_posts': total_posts,
        'published_posts': published_posts,
        'draft_posts': draft_posts,
        'review_posts': Post.objects.filter(author=user, status='review').count(),
        'comments_total': Comment.objects.filter(post__author=user).count(),
        'total_views': total_views,
        'is_editor': is_content_editor(user),
        'saved_count': SavedPost.objects.filter(user=user, post__in=Post.objects.live()).count(),
        'liked_count': PostLike.objects.filter(user=user, post__in=Post.objects.live()).count(),
        'recent_saved': Post.objects.live().filter(saved_by__user=user).with_card_data().order_by('-saved_by__created_at')[:3],
    })


def can_view_my_posts(user):
    # محرر، أو كاتب قديم له منشورات (قبل قصر النشر على المحررين) يرى منشوراته فقط
    return is_content_editor(user) or (user.is_authenticated and Post.objects.filter(author=user).exists())


@login_required
@user_passes_test(can_view_my_posts)
def my_posts(request):
    """صفحة منشورات المستخدم الشخصية"""
    posts = Post.objects.filter(author=request.user).order_by('-created_at')

    # فلتر الحالة (?status=draft|review|published|archived|private)
    status = request.GET.get('status', '')
    if status not in dict(Post.Status.choices):
        status = ''
    listed = posts.filter(status=status) if status else posts

    # الترقيم (with_card_data: بلا N+1 على الفئة والوسوم والتعليقات)
    paginator = Paginator(listed.with_card_data(), 12)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    return render(request, 'my_posts.html', {
        'posts': page_obj,
        'title': 'منشوراتي',
        'active_status': status,
        'total_posts': posts.count(),
        'published_posts': posts.filter(status='published').count(),
        'draft_posts': posts.filter(status='draft').count(),
        'review_posts': posts.filter(status='review').count(),
        'archived_posts': posts.filter(status='archived').count(),
    })

@login_required
def content_dashboard(request):
    """لوحة تحكم المحتوى"""
    user = request.user
    is_staff_or_editor = user.is_staff or (hasattr(user, 'profile') and user.profile.is_content_editor)
    
    if not is_staff_or_editor:
        return redirect('dashboard')
    
    if user.is_superuser or user.is_staff:
        total_posts = Post.objects.count()
        published_posts = Post.objects.filter(status='published').count()
        draft_posts = Post.objects.filter(status='draft').count()
        recent_posts = Post.objects.all().with_card_data().order_by('-created_at')[:5]
        new_comments = Comment.objects.filter(is_approved=False).count()
    else:
        total_posts = Post.objects.filter(author=user).count()
        published_posts = Post.objects.filter(author=user, status='published').count()
        draft_posts = Post.objects.filter(author=user, status='draft').count()
        recent_posts = Post.objects.filter(author=user).with_card_data().order_by('-created_at')[:5]
        new_comments = Comment.objects.filter(
            post__author=user,
            is_approved=False
        ).count()
    
    if user.is_superuser or user.is_staff:
        total_views = Post.objects.aggregate(total_views=Sum('views'))['total_views'] or 0
        posts_by_type = {
            'courses': Post.objects.filter(category__category_type='courses').count(),
            'articles': Post.objects.filter(category__category_type='articles').count(),
            'grants': Post.objects.filter(category__category_type='grants').count(),
            'books': Post.objects.filter(category__category_type='books').count(),
        }
    else:
        total_views = Post.objects.filter(author=user).aggregate(total_views=Sum('views'))['total_views'] or 0
        posts_by_type = {
            'courses': Post.objects.filter(author=user, category__category_type='courses').count(),
            'articles': Post.objects.filter(author=user, category__category_type='articles').count(),
            'grants': Post.objects.filter(author=user, category__category_type='grants').count(),
            'books': Post.objects.filter(author=user, category__category_type='books').count(),
        }
    
    return render(request, 'content_dashboard.html', {
        'title': 'لوحة تحكم المحتوى',
        'pending_count': new_comments,
        'total_posts': total_posts,
        'published_posts': published_posts,
        'draft_posts': draft_posts,
        'recent_posts': recent_posts,
        'new_comments': new_comments,
        'review_posts': Post.objects.filter(status=Post.Status.REVIEW).count(),
        'total_views': total_views,
        'posts_by_type': posts_by_type,
        'is_staff': user.is_staff,
        'is_superuser': user.is_superuser,
        **(staff_overview(user) if user.is_staff else {}),
    })


@login_required
def admin_dashboard(request):
    """لوحة تحكم الإدارة"""
    user = request.user
    
    if not user.is_staff and not (hasattr(user, 'profile') and user.profile.is_content_editor):
        return redirect('dashboard')
    
    if user.is_superuser:
        template_name = 'admin_dashboard.html'
        is_superuser = True
    elif user.is_staff:
        template_name = 'staff_dashboard.html'
        is_superuser = False
    else:
        template_name = 'content_dashboard.html'
        is_superuser = False
    
    if user.is_superuser:
        total_posts = Post.objects.count()
        total_comments = Comment.objects.count()
        total_users = User.objects.count()
        total_views = Post.objects.aggregate(total_views=Sum('views'))['total_views'] or 0
        
        recent_posts = Post.objects.all().with_card_data().order_by('-created_at')[:10]
        new_comments = Comment.objects.filter(is_approved=False).select_related('post').order_by('-created_at')[:10]

    elif user.is_staff:
        total_posts = Post.objects.count()
        total_comments = Comment.objects.count()
        total_users = User.objects.count()
        total_views = Post.objects.aggregate(total_views=Sum('views'))['total_views'] or 0
        
        recent_posts = Post.objects.all().with_card_data().order_by('-created_at')[:10]
        new_comments = Comment.objects.filter(is_approved=False).select_related('post').order_by('-created_at')[:10]

    else:
        total_posts = Post.objects.filter(author=user).count()
        total_comments = Comment.objects.filter(post__author=user).count()
        total_users = 0
        total_views = Post.objects.filter(author=user).aggregate(total_views=Sum('views'))['total_views'] or 0
        
        recent_posts = Post.objects.filter(author=user).with_card_data().order_by('-created_at')[:10]
        new_comments = Comment.objects.filter(
            post__author=user,
            is_approved=False
        ).select_related('post').order_by('-created_at')[:10]
    
    # المحرر العادي يرى أرقامه هو فقط (كانت هذه الأعداد للموقع كله بينما total_posts/total_comments له وحده،
    # فتخرج نسب غير منطقية مثل 3000% منشور)
    if user.is_staff or user.is_superuser:
        published_posts = Post.objects.filter(status='published').count()
        approved_comments = Comment.objects.filter(is_approved=True).count()
    else:
        published_posts = Post.objects.filter(author=user, status='published').count()
        approved_comments = Comment.objects.filter(post__author=user, is_approved=True).count()
    published_percentage = (published_posts / total_posts * 100) if total_posts > 0 else 0

    approved_comments_percentage= (approved_comments / total_comments * 100) if total_comments > 0 else 0
    
    if user.is_superuser:
        active_editors = UserProfile.objects.filter(is_content_editor=True).count()
        non_editor_users = total_users - active_editors
        active_editors_percentage = (active_editors / total_users * 100) if total_users > 0 else 0
        
        today = timezone.localdate()
        # مشاهدات صفحات اليوم فعلاً (من تحليلات الزيارات، بتوقيت القاهرة؛ بدون بوتات/طاقم الموقع).
        # كان الرقم القديم مجموع مشاهدات المنشورات التي نُشرت اليوم، وهو شيء مختلف (يبقى متاحاً أدناه).
        from analytics.models import PageView
        day_start = timezone.make_aware(datetime.combine(today, datetime.min.time()))
        views_today = PageView.objects.filter(timestamp__gte=day_start).count()
        views_of_posts_published_today = (
            Post.objects.filter(publish_date__date=today).aggregate(Sum('views'))['views__sum'] or 0)

        posts_by_type = {
            'courses': Post.objects.filter(category__category_type='courses').count(),
            'articles': Post.objects.filter(category__category_type='articles').count(),
            'grants': Post.objects.filter(category__category_type='grants').count(),
            'books': Post.objects.filter(category__category_type='books').count(),
        }
        
        # عمر الموقع من أول منشور فعلي (كان تاريخ 2024-01-01 ثابتاً في الكود)
        first_post_at = Post.objects.aggregate(first=Min('created_at'))['first']
        days_since_start = max((timezone.now() - first_post_at).days, 1) if first_post_at else 1
        average_views_per_day = total_views / days_since_start

        admin_context = {
            'active_editors': active_editors,
            'non_editor_users': non_editor_users,
            'active_editors_percentage': round(active_editors_percentage, 1),
            'views_today': views_today,
            'views_of_posts_published_today': views_of_posts_published_today,
            'posts_by_type': posts_by_type,
            'average_views_per_day': round(average_views_per_day, 1),
            'posts_today': Post.objects.filter(created_at__date=today).count(),
            'comments_today': Comment.objects.filter(created_at__date=today).count(),
            'users_today': User.objects.filter(date_joined__date=today).count(),
            'average_views_per_post': round(total_views / total_posts, 0) if total_posts > 0 else 0,
        }
    else:
        admin_context = {}
    
    # عدد التعليقات المعلّقة الفعلي (new_comments هنا قائمة مقتطعة لأحدث 10 فقط)
    pending_qs = Comment.objects.filter(is_approved=False)
    if not user.is_staff:
        pending_qs = pending_qs.filter(post__author=user)
    if user.is_staff:
        admin_context.update(staff_overview(user))
    return render(request, template_name, {
        'pending_count': pending_qs.count(),
        'total_posts': total_posts,
        'total_comments': total_comments,
        'total_users': total_users,
        'total_views': total_views,
        'recent_posts': recent_posts,
        'new_comments': new_comments,
        'published_posts': published_posts,
        'published_percentage': round(published_percentage, 1),
        'approved_comments': approved_comments,
        'approved_comments_percentage': round(approved_comments_percentage, 1),
        'user': user,
        'is_superuser': is_superuser,
        'system_info': {
            'django_version': django.get_version(),
            'db_vendor': {'postgresql': 'PostgreSQL', 'sqlite': 'SQLite'}.get(connection.vendor, connection.vendor),
        },
        **admin_context,
    })


# ======== إدارة التعليقات ========
@staff_member_required
def manage_comments(request):
    """إدارة جميع التعليقات"""
    comments = Comment.objects.all().select_related('post').order_by('-created_at')
    
    paginator = Paginator(comments, 20)
    page = request.GET.get('page', 1)
    
    try:
        comments_page = paginator.page(page)
    except PageNotAnInteger:
        comments_page = paginator.page(1)
    except EmptyPage:
        comments_page = paginator.page(paginator.num_pages)
    
    return render(request, 'admin/manage_comments.html', {
        'comments': comments_page,
        'title': 'إدارة التعليقات',
        'total_comments': comments.count(),
        'approved_comments': Comment.objects.filter(is_approved=True).count(),
        'pending_comments': Comment.objects.filter(is_approved=False).count(),
    })


@staff_member_required
def approve_comment(request, comment_id):
    """قبول تعليق معين"""
    if request.method == 'POST':
        comment = get_object_or_404(Comment, id=comment_id)
        comment.is_approved = True
        comment.save()
        
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'success': True, 'message': 'تم قبول التعليق بنجاح'})
        
        messages.success(request, 'تم قبول التعليق بنجاح')
        return redirect('control_comments')
    
    return JsonResponse({'success': False, 'message': 'طريقة الطلب غير صحيحة'})


@staff_member_required
def reject_comment(request, comment_id):
    """رفض وحذف تعليق"""
    if request.method == 'POST':
        comment = get_object_or_404(Comment, id=comment_id)
        comment.delete()
        
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'success': True, 'message': 'تم رفض التعليق بنجاح'})
        
        messages.success(request, 'تم رفض التعليق بنجاح')
        return redirect('control_comments')
    
    return JsonResponse({'success': False, 'message': 'طريقة الطلب غير صحيحة'})


@staff_member_required
def bulk_approve_comments(request):
    """قبول مجموعة من التعليقات دفعة واحدة"""
    if request.method == 'POST':
        comment_ids = request.POST.getlist('comment_ids')
        
        if comment_ids:
            Comment.objects.filter(id__in=comment_ids).update(is_approved=True)
            messages.success(request, f'تم قبول {len(comment_ids)} تعليق')
        else:
            messages.warning(request, 'لم يتم تحديد أي تعليق')

        return redirect('control_comments')

    return redirect('control_comments')


@staff_member_required
def bulk_delete_comments(request):
    """حذف مجموعة من التعليقات دفعة واحدة"""
    if request.method == 'POST':
        comment_ids = request.POST.getlist('comment_ids')
        
        if comment_ids:
            deleted_count, _ = Comment.objects.filter(id__in=comment_ids).delete()
            messages.success(request, f'تم حذف {deleted_count} تعليق')
        else:
            messages.warning(request, 'لم يتم تحديد أي تعليق')

        return redirect('control_comments')

    return redirect('control_comments')


@login_required
def view_comments_on_my_posts(request):
    """عرض التعليقات على منشورات المستخدم"""
    user = request.user
    
    if user.is_staff or (hasattr(user, 'profile') and user.profile.is_content_editor):
        if user.is_superuser:
            comments = Comment.objects.all().select_related('post')
        elif user.is_staff:
            comments = Comment.objects.filter(
                Q(post__author=user) | Q(is_approved=False)
            ).select_related('post')
        else:
            comments = Comment.objects.filter(post__author=user).select_related('post')
    else:
        messages.error(request, 'ليس لديك صلاحية لعرض التعليقات')
        return redirect('dashboard')
    
    paginator = Paginator(comments.order_by('-created_at'), 20)
    page = request.GET.get('page', 1)
    
    try:
        comments_page = paginator.page(page)
    except PageNotAnInteger:
        comments_page = paginator.page(1)
    except EmptyPage:
        comments_page = paginator.page(paginator.num_pages)
    
    return render(request, 'my_comments.html', {
        'comments': comments_page,
        'title': 'التعليقات على منشوراتي',
        'total_comments': comments.count(),
        'approved_comments': comments.filter(is_approved=True).count(),
        'pending_comments': comments.filter(is_approved=False).count(),
    })


# ======== إدارة المستخدمين والإعدادات ========
@user_passes_test(lambda u: u.is_superuser)
def admin_settings(request):
    """إعدادات الأدمن المتقدمة"""
    try:
        site_settings = SiteSettings.objects.first()
    except SiteSettings.DoesNotExist:
        site_settings = SiteSettings.objects.create()
    
    if site_settings is None:
        site_settings = SiteSettings.objects.create()

    if request.method == 'POST':
        form = SiteSettingsForm(request.POST, request.FILES, instance=site_settings)
        if form.is_valid():
            form.save()
            messages.success(request, 'تم حفظ الإعدادات بنجاح')
            return redirect('control_settings')
    else:
        form = SiteSettingsForm(instance=site_settings)
    
    return render(request, 'admin/admin_settings.html', {
        'form': form,
        'title': 'إعدادات الموقع المتقدمة',
        'site_settings': site_settings,
    })


@user_passes_test(lambda u: u.is_superuser)
def manage_users(request):
    """إدارة المستخدمين"""
    users = User.objects.all().select_related('profile').order_by('-date_joined')
    
    paginator = Paginator(users, 20)
    page = request.GET.get('page', 1)
    
    try:
        users_page = paginator.page(page)
    except PageNotAnInteger:
        users_page = paginator.page(1)
    except EmptyPage:
        users_page = paginator.page(paginator.num_pages)
    
    return render(request, 'admin/manage_users.html', {
        'users': users_page,
        'title': 'إدارة المستخدمين',
        'total_users': users.count(),
        'staff_users': users.filter(is_staff=True).count(),
        'superusers': users.filter(is_superuser=True).count(),
        'content_editors': UserProfile.objects.filter(is_content_editor=True).count(),
    })


@user_passes_test(lambda u: u.is_superuser)
def system_logs(request):
    """عرض سجلات النظام"""
    all_logs = SystemLog.objects.all()
    logs = all_logs.order_by('-created_at')[:100]

    return render(request, 'admin/system_logs.html', {
        'logs': logs,
        'title': 'سجلات النظام',
        'log_count': all_logs.count(),
        'error_count': all_logs.filter(log_type='error').count(),
        'warning_count': all_logs.filter(log_type='warning').count(),
        'info_count': all_logs.filter(log_type='info').count(),
    })


# ======== Staff فقط ========
@user_passes_test(lambda u: u.is_staff)
def staff_dashboard(request):
    """لوحة تحكم الـ Staff"""
    user = request.user
    
    total_posts = Post.objects.count()
    published_posts = Post.objects.filter(status='published').count()
    draft_posts = Post.objects.filter(status='draft').count()
    recent_posts = Post.objects.all().with_card_data().order_by('-created_at')[:5]
    new_comments = Comment.objects.filter(is_approved=False).count()
    total_views = Post.objects.aggregate(total_views=Sum('views'))['total_views'] or 0

    return render(request, 'staff/dashboard.html', {
        'title': 'لوحة تحكم Staff',
        'pending_count': new_comments,
        'total_posts': total_posts,
        'published_posts': published_posts,
        'draft_posts': draft_posts,
        'recent_posts': recent_posts,
        'new_comments': new_comments,
        'review_posts': Post.objects.filter(status=Post.Status.REVIEW).count(),
        'is_staff': True,
        'total_views': total_views,
        'user': user,
        **staff_overview(user),
    })


# staff_manage_posts انتقلت إلى core/staff_admin.py (فلاتر + إجراءات جماعية)
from .staff_admin import staff_manage_posts, staff_overview  # noqa: E402,F401


# ======== وظائف إضافية ========
@login_required
def delete_account(request):
    """حذف حساب المستخدم (POST + تأكيد كلمة المرور). منشورات الكاتب تبقى باسم «كاتب سابق»."""
    scope, ident = 'delacct', request.user.pk
    if request.method == 'POST':
        if ratelimit.is_limited(scope, ident, 5):
            messages.error(request, 'محاولات كثيرة. حاول مرة أخرى بعد قليل.')
            return render(request, 'auth/delete_account.html', status=429)
        password = request.POST.get('password', '')
        if request.user.check_password(password):
            if request.user.is_superuser and not User.objects.filter(is_superuser=True, is_active=True).exclude(pk=request.user.pk).exists():
                messages.error(request, 'لا يمكن حذف آخر حساب مدير للموقع.')
                return render(request, 'auth/delete_account.html', status=400)
            user = request.user
            logout(request)
            user.delete()
            messages.success(request, 'تم حذف حسابك بنجاح. نأسف لرحيلك!')
            return redirect('home')
        ratelimit.hit(scope, ident, 15 * 60)
        messages.error(request, 'كلمة المرور غير صحيحة!')
        return render(request, 'auth/delete_account.html', status=400)

    return render(request, 'auth/delete_account.html')


def check_username(request):
    """التحقق من توفر اسم المستخدم (AJAX)"""
    if request.method == 'GET' and request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        ip = ratelimit.client_ip(request)
        if ratelimit.is_limited('availability', ip, 30):
            return HttpResponse(json.dumps({'error': 'rate limited'}), content_type='application/json', status=429)
        ratelimit.hit('availability', ip, 60)
        username = request.GET.get('username', '')[:254]
        
        if username:
            exists = User.objects.filter(username__iexact=username).exists()
            return HttpResponse(json.dumps({'exists': exists}), content_type='application/json')
    
    return HttpResponse(json.dumps({'error': 'Invalid request'}), content_type='application/json')


def check_email(request):
    """التحقق من توفر البريد الإلكتروني (AJAX)"""
    if request.method == 'GET' and request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        ip = ratelimit.client_ip(request)
        if ratelimit.is_limited('availability', ip, 30):
            return HttpResponse(json.dumps({'error': 'rate limited'}), content_type='application/json', status=429)
        ratelimit.hit('availability', ip, 60)
        email = request.GET.get('email', '')[:254]
        
        if email:
            exists = User.objects.filter(email__iexact=email).exists()
            return HttpResponse(json.dumps({'exists': exists}), content_type='application/json')
    
    return HttpResponse(json.dumps({'error': 'Invalid request'}), content_type='application/json')


# ======== معالجات الأخطاء ========
def handler404(request, exception):
    return render(request, 'errors/404.html', status=404)


def handler500(request):
    # بدون context processors (قد تكون قاعدة البيانات هي سبب الخطأ)
    return HttpResponse(render_to_string('errors/500.html'), status=500)


def handler403(request, exception):
    return render(request, 'errors/403.html', status=403)


def handler400(request, exception):
    return render(request, 'errors/400.html', status=400)