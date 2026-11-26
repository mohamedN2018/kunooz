"""
لوحة الطاقم: نظرة عامة، إدارة المنشورات التفاعلية (فلاتر/تبويبات/إجراءات جماعية/تغيير الحالة والموعد)، وصفحة الجدولة.

قواعد الصلاحيات (كلها على السيرفر):
- صفحة إدارة المنشورات: staff فقط (كما كانت).
- نقاط الإجراءات (bulk / status / schedule) وصفحة الجدولة: staff على كل المنشورات،
  ومحرر المحتوى غير الـ staff على منشوراته هو فقط (post.author_id == user.id).
- النشر (أو تغيير موعد منشور منشور) يتطلب can_publish(user).
- كل تغيير POST + CSRF. طلبات AJAX تأخذ JSON دائماً {success: bool, ...}.
"""
import calendar
from datetime import date, datetime, time, timedelta
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth.models import User
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .models import Category, Comment, Post

STATUS_LABELS = dict(Post.Status.choices)
SECTIONS = Category.CATEGORY_TYPES
# التبويبات: published = الظاهر للزوار الآن، scheduled = منشور بتاريخ مستقبلي
TABS = [('', 'الكل'), ('published', 'منشور'), ('scheduled', 'مجدول'), ('review', 'قيد المراجعة'),
        ('draft', 'مسودة'), ('private', 'خاص'), ('archived', 'مؤرشف')]
SORTS = {
    'newest': ('-created_at', '-id'), 'oldest': ('created_at', 'id'), 'updated': ('-updated_at', '-id'),
    'title': ('title', 'id'), 'views': ('-views', '-id'), 'publish': ('-publish_date', '-id'),
}
SORT_LABELS = [('newest', 'الأحدث إنشاءً'), ('oldest', 'الأقدم'), ('updated', 'آخر تعديل'),
               ('publish', 'تاريخ النشر'), ('views', 'الأكثر مشاهدة'), ('title', 'العنوان')]
BULK_ACTIONS = {'publish': 'نشر', 'draft': 'نقل للمسودات', 'archive': 'أرشفة', 'delete': 'حذف'}
QUICK_STATUSES = [s for s, _ in Post.Status.choices]


# ====================================================================== مساعدات
def is_editor(user):
    return user.is_authenticated and (user.is_staff or getattr(getattr(user, 'profile', None), 'is_content_editor', False))


def _can_publish(user):
    from .views import can_publish  # تجنب الاستيراد الدائري
    return can_publish(user)


def editable_posts(user):
    """المنشورات التي يحق للمستخدم تعديلها: كلها للـ staff، ومنشوراته فقط لمحرر المحتوى."""
    qs = Post.objects.all()
    return qs if user.is_staff else qs.filter(author_id=user.id)


def _is_ajax(request):
    return request.headers.get('X-Requested-With') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', '')


def _fail(request, message, status=400, **extra):
    if _is_ajax(request):
        return JsonResponse({'success': False, 'error': message, **extra}, status=status)
    messages.error(request, message)
    return redirect(_next_url(request))


def _next_url(request, default='staff_manage_posts'):
    nxt = request.POST.get('next') or request.GET.get('next') or ''
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return nxt
    return reverse(default)


def editor_required(view):
    """تسجيل دخول مطلوب (وإلا تحويل لصفحة الدخول)، ثم محرر/staff (وإلا 403 JSON أو رسالة)."""
    @login_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not is_editor(request.user):
            return _fail(request, 'ليس لديك صلاحية لهذا الإجراء', status=403)
        return view(request, *args, **kwargs)
    return wrapper


def status_key(post, now=None):
    """الحالة المعروضة: scheduled لمنشور بتاريخ مستقبلي، وإلا قيمة status."""
    now = now or timezone.now()
    if post.status == Post.Status.PUBLISHED and post.publish_date and post.publish_date > now:
        return 'scheduled'
    return post.status


def post_payload(post, now=None):
    key = status_key(post, now)
    local = timezone.localtime(post.publish_date) if post.publish_date else None
    return {
        'id': post.id,
        'status': post.status,
        'status_key': key,
        'status_label': 'مجدول' if key == 'scheduled' else STATUS_LABELS.get(post.status, post.status),
        'is_scheduled': key == 'scheduled',
        'publish_date': local.isoformat() if local else None,
        'publish_local': local.strftime('%Y-%m-%dT%H:%M') if local else '',
        'publish_display': local.strftime('%Y-%m-%d %H:%M') if local else '',
    }


def status_counts(qs, now=None):
    """كل أعداد الحالات باستعلام واحد (aggregate بشروط)."""
    now = now or timezone.now()
    future = Q(status='published', publish_date__gt=now)
    live = Q(status='published') & (Q(publish_date__isnull=True) | Q(publish_date__lte=now))
    agg = qs.order_by().aggregate(
        all=Count('id'), published=Count('id', filter=live), scheduled=Count('id', filter=future),
        review=Count('id', filter=Q(status='review')), draft=Count('id', filter=Q(status='draft')),
        private=Count('id', filter=Q(status='private')), archived=Count('id', filter=Q(status='archived')),
    )
    return {k: v or 0 for k, v in agg.items()}


def filter_by_tab(qs, tab, now=None):
    now = now or timezone.now()
    if tab == 'published':
        return qs.filter(status='published').filter(Q(publish_date__isnull=True) | Q(publish_date__lte=now))
    if tab == 'scheduled':
        return qs.filter(status='published', publish_date__gt=now)
    if tab in STATUS_LABELS:
        return qs.filter(status=tab)
    return qs


# ====================================================================== النظرة العامة (لوحات الطاقم)
def staff_overview(user=None):
    """
    بيانات «النظرة العامة» و«يحتاج انتباهك» — عدد ثابت من الاستعلامات مهما زاد عدد المنشورات.
    كل القوائم مقتطعة (slice) ومحمّلة مع الفئة والكاتب (select_related).
    """
    from analytics.models import PageView
    now = timezone.now()
    today = timezone.localdate()
    week_end = today + timedelta(days=7)
    day_start = timezone.make_aware(datetime.combine(today, time.min))
    base = Post.objects.select_related('category', 'author')

    counts = status_counts(Post.objects.all(), now)
    comments = Comment.objects.order_by().aggregate(pending=Count('id', filter=Q(is_approved=False)), total=Count('id'))
    return {
        'kpi': counts,
        'kpi_pending_comments': comments['pending'] or 0,
        'kpi_views_today': PageView.objects.filter(timestamp__gte=day_start).count(),
        'attention_review': list(base.filter(status='review').order_by('created_at')[:5]),
        'attention_deadlines': list(base.filter(deadline__gte=today, deadline__lte=week_end)
                                    .exclude(status='archived').order_by('deadline', 'id')[:6]),
        'attention_scheduled': list(base.filter(status='published', publish_date__gt=now,
                                                publish_date__lte=now + timedelta(days=7)).order_by('publish_date')[:6]),
        'recent_activity': list(base.order_by('-updated_at')[:8]),
        'site_timezone': settings.TIME_ZONE,
    }


# ====================================================================== إدارة المنشورات
@user_passes_test(lambda u: u.is_staff)
def staff_manage_posts(request):
    """إدارة المنشورات للـ staff: فلاتر GET قابلة للمشاركة + تبويبات حالة + إجراءات جماعية."""
    now = timezone.now()
    g = request.GET
    tab = g.get('status', '')
    tab = tab if tab in dict(TABS) else ''
    section = g.get('section', '')
    section = section if section in dict(SECTIONS) else ''
    sort = g.get('sort', 'newest')
    sort = sort if sort in SORTS else 'newest'
    q = g.get('q', '').strip()[:100]
    category_id = g.get('category', '')
    category_id = int(category_id) if category_id.isdigit() else None
    author_id = g.get('author', '')
    author_id = int(author_id) if author_id.isdigit() else None

    scoped = Post.objects.all()
    if section:
        scoped = scoped.filter(category__category_type=section)
    if category_id:
        scoped = scoped.filter(category_id=category_id)
    if author_id:
        scoped = scoped.filter(author_id=author_id)
    if q:
        scoped = scoped.filter(title__icontains=q)

    counts = status_counts(scoped, now)  # أعداد التبويبات تحترم بقية الفلاتر
    listed = filter_by_tab(scoped, tab, now).select_related('category', 'author', 'author__profile').order_by(*SORTS[sort])
    page_obj = Paginator(listed, 20).get_page(g.get('page'))
    for p in page_obj:
        p.status_key = status_key(p, now)

    categories = Category.objects.order_by('category_type', 'name').only('id', 'name', 'category_type')
    if section:
        categories = categories.filter(category_type=section)
    authors = User.objects.filter(posts__isnull=False).distinct().order_by('username').only('id', 'username', 'first_name', 'last_name')
    return render(request, 'staff/manage_posts.html', {
        'posts': page_obj,
        'title': 'إدارة المنشورات',
        'counts': counts,
        'tabs': [(k, label, counts['all' if not k else k]) for k, label in TABS],
        'f': {'status': tab, 'section': section, 'sort': sort, 'q': q, 'category': category_id, 'author': author_id},
        'sections': SECTIONS, 'sorts': SORT_LABELS, 'categories': categories, 'authors': authors,
        'bulk_actions': BULK_ACTIONS.items(), 'statuses': Post.Status.choices,
        'badge_keys': ['published', 'scheduled', 'draft', 'review', 'private', 'archived'],
        'can_publish': _can_publish(request.user),
        'site_timezone': settings.TIME_ZONE,
        'now_local': timezone.localtime(now).strftime('%Y-%m-%dT%H:%M'),
        # أعداد قديمة (عقد سابق للقالب/الاختبارات)
        'total_posts': counts['all'], 'published_posts': counts['published'], 'draft_posts': counts['draft'],
    })


def _apply_status(qs, new_status, now):
    """يطبّق حالة على مجموعة منشورات بـ update (بلا حفظ كل كائن). يعيد العدد."""
    n = qs.update(status=new_status, updated_at=now)
    if new_status == Post.Status.PUBLISHED:
        qs.filter(publish_date__isnull=True).update(publish_date=now)
    return n


@require_POST
@editor_required
def post_bulk_action(request):
    """POST action=publish|draft|archive|delete + post_ids=… — يحترم الصلاحيات (المحرر: منشوراته فقط)."""
    action = request.POST.get('action', '')
    if action not in BULK_ACTIONS:
        return _fail(request, 'إجراء غير معروف')
    ids = [int(i) for i in request.POST.getlist('post_ids') if str(i).isdigit()][:500]
    if not ids:
        return _fail(request, 'لم يتم تحديد أي منشور')
    if action == 'publish' and not _can_publish(request.user):
        return _fail(request, 'ليس لديك صلاحية النشر المباشر', status=403)
    qs = editable_posts(request.user).filter(id__in=ids)
    allowed = list(qs.values_list('id', flat=True))
    skipped = len(set(ids)) - len(allowed)
    now = timezone.now()
    if action == 'delete':
        count = len(allowed)
        Post.objects.filter(id__in=allowed).delete()
    else:
        target = {'publish': Post.Status.PUBLISHED, 'draft': Post.Status.DRAFT, 'archive': Post.Status.ARCHIVED}[action]
        count = _apply_status(Post.objects.filter(id__in=allowed), target, now)
    msg = f'تم تنفيذ «{BULK_ACTIONS[action]}» على {count} منشور' + (f' (تُجوهل {skipped} بلا صلاحية)' if skipped else '')
    if _is_ajax(request):
        posts = {p.id: post_payload(p, now) for p in Post.objects.filter(id__in=allowed)} if action != 'delete' else {}
        return JsonResponse({'success': True, 'action': action, 'count': count, 'skipped': skipped,
                             'ids': allowed, 'posts': posts, 'message': msg})
    messages.success(request, msg) if count else messages.warning(request, msg)
    return redirect(_next_url(request))


def _get_editable(request, pk):
    return editable_posts(request.user).filter(pk=pk).select_related('category').first()


@require_POST
@editor_required
def post_quick_status(request, id):
    """تغيير حالة منشور واحد: POST status=<draft|review|published|private|archived>."""
    new = request.POST.get('status', '')
    if new not in QUICK_STATUSES:
        return _fail(request, 'حالة غير صالحة')
    post = _get_editable(request, id)
    if post is None:
        return _fail(request, 'المنشور غير موجود أو لا تملك صلاحية تعديله', status=404)
    if new == Post.Status.PUBLISHED and not _can_publish(request.user):
        return _fail(request, 'ليس لديك صلاحية النشر المباشر', status=403)
    now = timezone.now()
    _apply_status(Post.objects.filter(pk=post.pk), new, now)
    post.refresh_from_db(fields=['status', 'publish_date', 'updated_at'])
    payload = post_payload(post, now)
    msg = f'الحالة الآن: {payload["status_label"]}'
    if _is_ajax(request):
        return JsonResponse({'success': True, 'post': payload, 'message': msg})
    messages.success(request, f'«{post.title}» — {msg}')
    return redirect(_next_url(request))


def _parse_when(request, post):
    """publish_date=YYYY-MM-DDTHH:MM (توقيت الموقع)، أو date=YYYY-MM-DD مع الإبقاء على وقت اليوم الحالي للمنشور."""
    raw = (request.POST.get('publish_date') or '').strip()
    tz = timezone.get_current_timezone()
    try:
        if raw:
            naive = datetime.fromisoformat(raw)
            if naive.tzinfo is not None:
                return naive
        else:
            day = date.fromisoformat((request.POST.get('date') or '').strip())
            keep = timezone.localtime(post.publish_date).time() if post.publish_date else time(9, 0)
            naive = datetime.combine(day, keep.replace(second=0, microsecond=0))
    except ValueError:
        return None
    return timezone.make_aware(naive.replace(second=0, microsecond=0), tz)


@require_POST
@editor_required
def post_reschedule(request, id):
    """تغيير موعد النشر: يجب أن يكون في المستقبل. منشور «منشور» بموعد مستقبلي يصبح مجدولاً."""
    post = _get_editable(request, id)
    if post is None:
        return _fail(request, 'المنشور غير موجود أو لا تملك صلاحية تعديله', status=404)
    if post.status == Post.Status.PUBLISHED and not _can_publish(request.user):
        return _fail(request, 'ليس لديك صلاحية تغيير موعد منشور منشور', status=403)
    when = _parse_when(request, post)
    if when is None:
        return _fail(request, 'تاريخ غير صالح')
    now = timezone.now()
    if when <= now:
        return _fail(request, 'يجب أن يكون الموعد في المستقبل', code='past')
    if when > now + timedelta(days=3650):
        return _fail(request, 'الموعد بعيد جداً')
    Post.objects.filter(pk=post.pk).update(publish_date=when, updated_at=now)
    post.publish_date = when
    payload = post_payload(post, now)
    msg = f'الموعد الجديد: {payload["publish_display"]} ({settings.TIME_ZONE})'
    if _is_ajax(request):
        return JsonResponse({'success': True, 'post': payload, 'message': msg})
    messages.success(request, f'«{post.title}» — {msg}')
    return redirect(_next_url(request))


# ====================================================================== صفحة الجدولة (تقويم)
WEEKDAYS = ['السبت', 'الأحد', 'الاثنين', 'الثلاثاء', 'الأربعاء', 'الخميس', 'الجمعة']
MONTHS = ['يناير', 'فبراير', 'مارس', 'أبريل', 'مايو', 'يونيو', 'يوليو', 'أغسطس', 'سبتمبر', 'أكتوبر', 'نوفمبر', 'ديسمبر']


@editor_required
def schedule_view(request):
    """تقويم شهري للمنشورات المجدولة ومواعيد التقديم (?month=YYYY-MM). يعمل بلا JS؛ السحب والإفلات تحسين."""
    today = timezone.localdate()
    try:
        y, m = (int(x) for x in request.GET.get('month', '').split('-'))
        first = date(y, m, 1)
    except (ValueError, TypeError):
        first = today.replace(day=1)
    days_in = calendar.monthrange(first.year, first.month)[1]
    last = first.replace(day=days_in)
    # الأسبوع يبدأ السبت (weekday: الاثنين=0 … السبت=5)
    lead = (first.weekday() - 5) % 7
    grid_start = first - timedelta(days=lead)
    weeks = ((lead + days_in) + 6) // 7
    grid_end = grid_start + timedelta(days=weeks * 7 - 1)

    tz = timezone.get_current_timezone()
    start_dt = timezone.make_aware(datetime.combine(grid_start, time.min), tz)
    end_dt = timezone.make_aware(datetime.combine(grid_end + timedelta(days=1), time.min), tz)
    now = timezone.now()
    scope = editable_posts(request.user).select_related('category')
    scheduled = list(scope.filter(status='published', publish_date__gt=now, publish_date__gte=start_dt,
                                  publish_date__lt=end_dt).order_by('publish_date'))
    deadlines = list(scope.filter(deadline__gte=grid_start, deadline__lte=grid_end).exclude(status='archived').order_by('deadline', 'id'))

    by_day = {}
    for p in scheduled:
        p.local_publish = timezone.localtime(p.publish_date)
        by_day.setdefault(p.local_publish.date(), {'posts': [], 'deadlines': []})['posts'].append(p)
    for p in deadlines:
        by_day.setdefault(p.deadline, {'posts': [], 'deadlines': []})['deadlines'].append(p)

    cells = []
    for i in range(weeks * 7):
        d = grid_start + timedelta(days=i)
        items = by_day.get(d, {'posts': [], 'deadlines': []})
        cells.append({'date': d, 'in_month': d.month == first.month, 'is_today': d == today, 'is_past': d < today,
                      'posts': items['posts'], 'deadlines': items['deadlines']})
    agenda = [c for c in cells if c['in_month'] and (c['posts'] or c['deadlines'])]
    prev_m = (first - timedelta(days=1)).replace(day=1)
    next_m = last + timedelta(days=1)
    upcoming_total = scope.filter(status='published', publish_date__gt=now).count()
    return render(request, 'staff/schedule.html', {
        'title': 'جدولة النشر',
        'month_label': f'{MONTHS[first.month - 1]} {first.year}',
        'month_value': first.strftime('%Y-%m'),
        'prev_month': prev_m.strftime('%Y-%m'), 'next_month': next_m.strftime('%Y-%m'),
        'this_month': today.strftime('%Y-%m'),
        'weekdays': WEEKDAYS, 'cells': cells, 'agenda': agenda,
        'scheduled_count': len(scheduled), 'deadline_count': len(deadlines), 'upcoming_total': upcoming_total,
        'site_timezone': settings.TIME_ZONE,
        'now_local': timezone.localtime(now).strftime('%Y-%m-%dT%H:%M'),
        'can_publish': _can_publish(request.user),
    })
