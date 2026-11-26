"""مزايا القارئ (أي مستخدم مسجّل): حفظ المنشورات والإعجاب بها وصفحة «المحفوظات».

القارئ لا ينشر: النشر لمحرري المحتوى والطاقم فقط (UserProfile.is_content_editor يمنحه المدير).
"""
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import ratelimit
from .models import Post, PostLike, SavedPost

TOGGLES = {'save': SavedPost, 'like': PostLike}


def _wants_json(request):
    return request.headers.get('X-Requested-With') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', '')


def _back(request, post):
    nxt = request.POST.get('next') or request.META.get('HTTP_REFERER') or post.get_absolute_url()
    if not url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        nxt = post.get_absolute_url()
    return redirect(nxt)


@login_required
@require_POST
def toggle_reaction(request, id, kind):
    """POST /post/<id>/save/ أو /like/ : يبدّل الحالة. AJAX → {success, active, count}؛ غير ذلك → رجوع للصفحة."""
    model = TOGGLES.get(kind)
    post = get_object_or_404(Post.objects.live(), id=id)
    if model is None:
        return JsonResponse({'success': False, 'error': 'unknown'}, status=404)
    ip = ratelimit.client_ip(request)
    if ratelimit.is_limited('reaction', f'{request.user.pk}', 120):
        return JsonResponse({'success': False, 'error': 'rate_limited'}, status=429)
    ratelimit.hit('reaction', f'{request.user.pk}', 60)

    existing = model.objects.filter(user=request.user, post=post)
    if existing.exists():
        existing.delete()
        active = False
    else:
        try:
            with transaction.atomic():
                model.objects.create(user=request.user, post=post)
        except IntegrityError:   # نقرتان متزامنتان
            pass
        active = True
    count = model.objects.filter(post=post).count()
    if _wants_json(request):
        return JsonResponse({'success': True, 'active': active, 'count': count, 'kind': kind})
    return _back(request, post)


@login_required
def saved_posts(request):
    """المحفوظات وما أعجبني: تبويبان عبر ?tab=saved|liked (يعمل بدون JS)."""
    tab = 'liked' if request.GET.get('tab') == 'liked' else 'saved'
    model = PostLike if tab == 'liked' else SavedPost
    ids = model.objects.filter(user=request.user, post__in=Post.objects.live()).values_list('post_id', flat=True)
    order = {pid: i for i, pid in enumerate(ids)}
    page = Paginator(list(ids), 12).get_page(request.GET.get('page'))
    posts = sorted(Post.objects.filter(id__in=list(page.object_list)).with_card_data(), key=lambda p: order.get(p.id, 0))
    return render(request, 'reader/saved.html', {
        'tab': tab,
        'posts': posts,
        'page_obj': page,
        'saved_count': SavedPost.objects.filter(user=request.user, post__in=Post.objects.live()).count(),
        'liked_count': PostLike.objects.filter(user=request.user, post__in=Post.objects.live()).count(),
    })


def reaction_state(user, post):
    """حالة أزرار المنشور للقالب: هل حفظه/أعجبه المستخدم + عدد الإعجابات."""
    likes = PostLike.objects.filter(post=post).count()
    if not user.is_authenticated:
        return {'saved': False, 'liked': False, 'likes': likes}
    return {
        'saved': SavedPost.objects.filter(user=user, post=post).exists(),
        'liked': PostLike.objects.filter(user=user, post=post).exists(),
        'likes': likes,
    }
