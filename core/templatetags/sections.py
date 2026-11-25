"""وسوم صفحات الأقسام: خيارات القوائم المنسدلة."""
from django import template
from django.utils.html import format_html

register = template.Library()


@register.simple_tag
def opt(value, current, label):
    """{% opt "popular" current_sort "الأكثر مشاهدة" %} → <option value="popular" selected>…</option> (مهرَّب تلقائياً)."""
    if str(value) == str(current if current is not None else ''):
        return format_html('<option value="{}" selected>{}</option>', value, label)
    return format_html('<option value="{}">{}</option>', value, label)
