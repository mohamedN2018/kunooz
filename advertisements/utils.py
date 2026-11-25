import logging
from django.core.cache import cache
from django.utils.translation import gettext_lazy as _
from django.utils import timezone
from django.db.models import Sum
from .models import Advertisement, AdPlacement
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

def get_ad_analytics(start_date=None, end_date=None):
    """
    الحصول على تحليلات الإعلانات لفترة محددة
    """
    if not start_date:
        start_date = timezone.now() - timedelta(days=30)
    if not end_date:
        end_date = timezone.now()
    
    ads = Advertisement.objects.filter(
        start_date__gte=start_date,
        end_date__lte=end_date
    )
    
    analytics = {
        'total_impressions': ads.aggregate(Sum('impressions'))['impressions__sum'] or 0,
        'total_clicks': ads.aggregate(Sum('clicks'))['clicks__sum'] or 0,
        'total_ads': ads.count(),
        'active_ads': sum(1 for ad in ads if ad.is_active()),
        'by_type': {},
        'by_placement': {},
    }
    
    # تحليل حسب النوع
    for ad_type, _label in Advertisement.AD_TYPE_CHOICES:  # لا نظلل _ (gettext) بمتغير الحلقة
        type_ads = ads.filter(ad_type=ad_type)
        analytics['by_type'][ad_type] = {
            'count': type_ads.count(),
            'impressions': type_ads.aggregate(Sum('impressions'))['impressions__sum'] or 0,
            'clicks': type_ads.aggregate(Sum('clicks'))['clicks__sum'] or 0,
        }
    
    # تحليل حسب المكان
    placements = set(ads.values_list('placement__name', flat=True))
    for placement in placements:
        placement_ads = ads.filter(placement__name=placement)
        analytics['by_placement'][placement] = {
            'count': placement_ads.count(),
            'impressions': placement_ads.aggregate(Sum('impressions'))['impressions__sum'] or 0,
            'clicks': placement_ads.aggregate(Sum('clicks'))['clicks__sum'] or 0,
        }
    
    return analytics

def clear_ad_cache(placement_code=None):
    """
    مسح الكاش الخاص بالإعلانات
    """
    # الكاش الفعلي المستخدم هو ad_render_<code> (render_ad_placement). cache.keys() غير موجود
    # في LocMemCache وكان يرمي AttributeError، وحذف 'ad_x_*' لا يدعم wildcards فلم يكن يحذف شيئاً.
    if placement_code:
        cache.delete(f'ad_render_{placement_code}')
    else:
        cache.delete_many([f'ad_render_{code}' for code in AdPlacement.objects.values_list('code', flat=True)])
    
    # مسح إحصائيات الكاش
    cache.delete('active_ads_count')
    cache.delete('kz_ad_slots')
    logger.info(f"Ad cache cleared for placement: {placement_code or 'all'}")

def validate_ad_image(image):
    """
    التحقق من صحة صورة الإعلان
    """
    import os
    from PIL import Image
    
    # التحقق من الامتداد
    allowed_extensions = ['.jpg', '.jpeg', '.png', '.gif', '.webp']
    ext = os.path.splitext(image.name)[1].lower()
    
    if ext not in allowed_extensions:
        return False, _('Invalid image format. Allowed: JPG, PNG, GIF, WebP')
    
    # التحقق من الحجم (5MB كحد أقصى)
    if image.size > 5 * 1024 * 1024:
        return False, _('Image size should not exceed 5MB')
    
    # محاولة فتح الصورة للتحقق من صحتها
    try:
        img = Image.open(image)
        img.verify()  # التحقق من أن الصورة صالحة
        return True, None
    except Exception as e:
        logger.error(f"Invalid image: {e}")
        return False, _('Invalid or corrupted image')
    
    return True, None
