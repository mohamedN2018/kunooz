"""
أدوات صغيرة لفحص الطلب تشترك فيها التحليلات وعدّاد المشاهدات: هل هو جلب مسبق (prefetch) أم بوت.
"""
import re

# بوتات وأدوات آلية (أوسع قليلاً من advertisements.views.BOT_RE لأن المشاهدات تُحسب لكل منشور)
BOT_RE = re.compile(
    r'bot|crawl|spider|slurp|preview|facebookexternalhit|headless|curl|wget|python-requests|python-urllib|'
    r'httpx|aiohttp|go-http-client|okhttp|lighthouse|pagespeed|uptime|monitor|healthcheck|scanner',
    re.I)


def is_prefetch(request):
    """
    true إذا كان الطلب جلباً مسبقاً من المتصفح (Speculation Rules / link rel=prefetch) وليس زيارة فعلية.
    Chrome يرسل Sec-Purpose: prefetch (أو prefetch;prerender)، والمتصفحات الأقدم Purpose: prefetch.
    """
    for header in ('Sec-Purpose', 'Purpose'):
        if 'prefetch' in (request.headers.get(header) or '').lower():
            return True
    return False


def is_bot_request(request):
    ua = request.META.get('HTTP_USER_AGENT', '')
    return (not ua) or bool(BOT_RE.search(ua))
