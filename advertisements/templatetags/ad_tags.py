from django import template
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

register = template.Library()


@register.simple_tag(takes_context=True)
def ad_slot(context, code):
    """مكان إعلاني داخل الصفحة: {% load ad_tags %}{% ad_slot 'post_bottom' %}"""
    from advertisements.rendering import render_slot
    return render_slot(context, code)

@register.filter
def calculate_ctr(ad):
    """حساب نسبة النقر للظهور"""
    if ad.impressions > 0:
        return round((ad.clicks / ad.impressions) * 100, 2)
    return 0

@register.filter
def days_remaining(ad):
    """حساب الأيام المتبقية للإعلان"""
    if ad.end_date:
        remaining = (timezone.localtime(ad.end_date).date() - timezone.localdate()).days
        return max(0, remaining)
    return 0

@register.filter
def ad_status_class(ad):
    """إرجاع كلاس CSS لحالة الإعلان"""
    if not ad.active:
        return 'bg-secondary'
    if not ad.is_active():
        return 'bg-warning'
    return 'bg-success'

@register.filter
def ad_status_text(ad):
    """إرجاع نص حالة الإعلان"""
    if not ad.active:
        return _('Inactive')
    if not ad.is_active():
        return _('Expired')
    return _('Active')
