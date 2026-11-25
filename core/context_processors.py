from django.conf import settings
from django.core.cache import cache

from .models import (
    CONTEXT_CACHE_SECONDS, HERO_CACHE_KEY, SITE_SETTINGS_CACHE_KEY, SiteSettings, heroSection,
)

# كان المعالجان يشغّلان استعلامين + فحص وجود ملف على القرص في كل عرض صفحة.
# النتيجة الآن في cache Django لمدة 60 ثانية، وتُبطَل فوراً عند حفظ/حذف SiteSettings أو heroSection
# (انظر core/models.py). القيمة تُخزَّن داخل tuple لأن cache.get يُرجع None أيضاً للمفتاح المفقود
# فلا نستطيع التمييز بين "غير مخزَّن" و"لا يوجد سجل".


def site_settings(request):
    cached = cache.get(SITE_SETTINGS_CACHE_KEY)
    if cached is None:
        cached = (SiteSettings.objects.first(),)
        cache.set(SITE_SETTINGS_CACHE_KEY, cached, CONTEXT_CACHE_SECONDS)
    return {
        "url_media": cached[0]
    }


def heroSections(request):
    cached = cache.get(HERO_CACHE_KEY)
    if cached is None:
        hero = heroSection.objects.first()
        # إذا حُذف ملف الصورة من القرص نُخفيها بدل عرض صورة مكسورة (يظهر التدرج اللوني الافتراضي)
        hero_bg_available = bool(hero and hero.background_image and hero.background_image.storage.exists(hero.background_image.name))
        cached = (hero, hero_bg_available)
        cache.set(HERO_CACHE_KEY, cached, CONTEXT_CACHE_SECONDS)
    hero, hero_bg_available = cached
    return {
        "hero_sections": hero,
        "hero_bg_available": hero_bg_available,
    }


def seo(request):
    """قيم SEO موحّدة: النطاق الرئيسي (لا host الطلب)، canonical بصفحة الترقيم، وnoindex لصفحات التصفية/الترتيب."""
    origin = f"https://{settings.MAIN_DOMAIN}"
    canonical = origin + request.path
    page = request.GET.get("page", "")
    if page.isdigit() and 1 < int(page) < 10000:
        canonical += f"?page={int(page)}"
    # أي بارامتر غير page = نسخة مكررة (فرز/تصفية/بحث) → noindex,follow
    noindex = any(k != "page" for k in request.GET.keys())
    return {"seo_origin": origin, "seo_canonical": canonical, "seo_noindex": noindex}
