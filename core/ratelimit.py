"""
حد بسيط لعدد المحاولات (تسجيل الدخول/التعليقات/التسجيل) باستخدام cache Django — بدون مكتبات إضافية.

ملاحظة: الـ cache الافتراضي LocMemCache لكل عملية gunicorn؛ الحد إذن تقريبي (× عدد العمال)
لكنه يوقف التخمين الآلي. لحد دقيق عبر العمال اضبط CACHES على Redis (موجود في requirements).
"""
import hashlib
from functools import wraps

from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse


def client_ip(request):
    """عنوان العميل الحقيقي خلف الـ proxy.

    القيمة الأولى في X-Forwarded-For يكتبها العميل نفسه (قابلة للتزوير لتجاوز الحدود)؛ الموثوق هو ما
    أضافه آخر TRUSTED_PROXY_HOPS وسيط: مع Traefik وحده = 1 (آخر قيمة)، ومع Cloudflare أمام Traefik = 2.
    """
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if forwarded:
        parts = [p.strip() for p in forwarded.split(',') if p.strip()]
        hops = max(1, int(getattr(settings, 'TRUSTED_PROXY_HOPS', 1)))
        if parts:
            return parts[-hops] if len(parts) >= hops else parts[0]
    return request.META.get('REMOTE_ADDR', '')


def _key(scope, ident):
    return 'rl:%s:%s' % (scope, hashlib.sha256(str(ident).encode()).hexdigest()[:32])


def is_limited(scope, ident, limit):
    return (cache.get(_key(scope, ident)) or 0) >= limit


def hit(scope, ident, window):
    key = _key(scope, ident)
    if cache.add(key, 1, window):
        return 1
    try:
        return cache.incr(key)
    except ValueError:  # انتهت صلاحية المفتاح بين add و incr
        cache.set(key, 1, window)
        return 1


def reset(scope, ident):
    cache.delete(_key(scope, ident))


def limit_posts(scope, limit, window):
    """ديكوريتر: يحدّ طلبات POST لكل IP (مثلاً نموذج دخول /admin/ الذي لا يمر بـ login_view)."""
    def deco(view):
        @wraps(view)
        def inner(request, *args, **kwargs):
            if request.method == 'POST':
                ip = client_ip(request)
                if is_limited(scope, ip, limit):
                    return HttpResponse('محاولات كثيرة. حاول لاحقاً.', status=429, content_type='text/plain; charset=utf-8')
                hit(scope, ip, window)
            return view(request, *args, **kwargs)
        return inner
    return deco
