from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.utils.translation import gettext_lazy as _
from django.http import Http404, JsonResponse, HttpResponse
from django.db.models import Sum
from django.utils import timezone
from django.core.cache import cache
from datetime import datetime, timedelta
import csv
import re
from django.views.decorators.csrf import csrf_exempt
from django.contrib.admin.views.decorators import staff_member_required
from django.urls import reverse
from django.views.decorators.http import require_POST
from .models import Advertisement, AdPlacement
from .utils import clear_ad_cache
import hashlib
import logging

# ملاحظة: حُذفت من هذا الملف شاشات الإدارة القديمة (ad_dashboard / analytics_dashboard / create_ad / edit_ad /
# preview_ad / manage_placements / edit_placement / create_ad_with_targeting): كانت تشير إلى قوالب غير موجودة
# ولا يوجد لها مسار في urls.py (الإدارة الآن من لوحة Django، والمسارات القديمة تحوّل إليها عبر admin_redirect).

logger = logging.getLogger(__name__)


def is_ads_admin(user):
    """كان الكود يعتمد على user.user_type غير الموجود في نموذج User فلا أحد يملك الصلاحية."""
    return user.is_active and user.is_staff


def admin_redirect(model, action='changelist'):
    """يحوّل صفحات الإدارة القديمة (قوالبها غير موجودة) إلى لوحة Django للإعلانات."""
    @staff_member_required
    def view(request, pk=None):
        if action == 'change' and pk is not None:
            return redirect(reverse(f'admin:advertisements_{model}_change', args=[pk]))
        return redirect(reverse(f'admin:advertisements_{model}_{action}'))
    return view

# ==============================================
# وظائف تتبع الإعلانات (غير محمية بالصلاحيات)
# ==============================================


def render_ad_placement(request, code):
    """واجهة iframe القديمة (/ads/render/<code>/) — تستخدم نفس العرض الجديد."""
    from core.models import SiteSettings
    from .rendering import render_slot
    html = render_slot({'request': request, 'url_media': SiteSettings.objects.first()}, code)
    return HttpResponse(html or '<!-- no ads -->')


BOT_RE = re.compile(r'bot|crawl|spider|slurp|preview|facebookexternalhit|headless', re.I)


def _is_bot(request):
    return bool(BOT_RE.search(request.META.get('HTTP_USER_AGENT', '')))


def _seen_recently(kind, ad, request, seconds):
    """true إذا سجّل نفس الزائر (IP + متصفح) نفس الإجراء على هذا الإعلان خلال المدة.

    يمنع تضخيم العدّادات بإعادة الطلب. الـ cache الافتراضي لكل عملية (تقريبي)، ودقيق مع Redis.
    """
    from core.ratelimit import client_ip
    # IP فقط: User-Agent يتحكم فيه الزائر فكان تدويره يضخّم العدّادات التي تُبنى عليها تقارير المعلنين
    ident = hashlib.sha256(client_ip(request).encode()).hexdigest()[:24]
    return not cache.add('adseen:%s:%s:%s' % (kind, ad.uuid, ident), 1, seconds)


@csrf_exempt  # sendBeacon من kz-ads.js لا يرسل CSRF؛ لا يغيّر إلا عدّاداً
@require_POST
def record_impression(request, ad_id):
    """تسجيل ظهور الإعلان (يُستدعى من kz-ads.js عند رؤية الإعلان فعلاً). POST فقط، مرة لكل زائر/إعلان/يوم."""
    ad = Advertisement.objects.filter(id=ad_id).first()
    if ad is None:
        return HttpResponse(status=404)
    if _is_bot(request) or request.user.is_staff or not ad.is_active():
        return HttpResponse(status=204)
    try:
        if not _seen_recently('imp', ad, request, 24 * 3600):
            ad.record_impression()
    except Exception:
        logger.exception("Error recording impression %s", ad_id)
        return HttpResponse(status=500)
    return HttpResponse(status=204)


def record_click(request, ad_id):
    """تسجيل نقرة على الإعلان ثم التحويل لرابطه (نقرة واحدة لكل زائر/إعلان كل 10 دقائق)."""
    ad = Advertisement.objects.filter(id=ad_id).first()
    if ad is None:
        raise Http404('إعلان غير موجود')
    try:
        # التحقق من أن الإعلان نشط وفعال
        if ad.is_active():
            if not (_is_bot(request) or request.user.is_staff) and not _seen_recently('clk', ad, request, 600):
                ad.record_click()

            # إعادة توجيه إلى رابط الإعلان مع إضافة معلمات التتبع
            redirect_url = ad.link
            sep = '&' if '?' in redirect_url else '?'
            redirect_url += f'{sep}utm_source=ads&utm_medium=banner&utm_campaign={ad.id}'
            return redirect(redirect_url)

        # إذا كان الإعلان غير نشط، إعادة توجيه إلى الصفحة الرئيسية
        messages.warning(request, _('هذا الإعلان لم يعد متاحاً'))
        return redirect('/')
    except Exception:
        logger.exception("Error recording ad click %s", ad_id)
        messages.error(request, _('حدث خطأ أثناء معالجة طلبك'))
        return redirect('/')

# ==============================================
# وظائف لوحة التحكم والإدارة
# ==============================================

@login_required
@user_passes_test(is_ads_admin)
@require_POST
def toggle_ad_status(request, pk):
    """تفعيل/تعطيل الإعلان"""
    ad = get_object_or_404(Advertisement, pk=pk)
    
    # تغيير حالة الإعلان
    ad.active = not ad.active
    ad.save()
    
    # مسح الكاش
    clear_ad_cache(ad.placement.code)
    
    status = _('تفعيل') if ad.active else _('إيقاف')
    messages.success(request, f'تم {status} الإعلان')
    
    return redirect('advertisements:dashboard')

@login_required
@user_passes_test(is_ads_admin)
@require_POST
def delete_ad(request, pk):
    """حذف الإعلان"""
    ad = get_object_or_404(Advertisement, pk=pk)
    
    # حفظ معلومات لحذف الكاش
    placement_code = ad.placement.code
    
    # الحذف
    ad.delete()
    
    # مسح الكاش
    clear_ad_cache(placement_code)
    
    messages.success(request, _('تم حذف الإعلان'))
    return redirect('advertisements:dashboard')

@login_required
@user_passes_test(is_ads_admin)
@require_POST
def bulk_actions(request):
    """إجراءات جماعية على الإعلانات"""
    if request.method == 'POST':
        action = request.POST.get('action')
        ad_ids = request.POST.getlist('ad_ids')
        
        if not ad_ids:
            messages.error(request, _('لم يتم اختيار أي إعلان'))
            return redirect('advertisements:dashboard')
        
        ads = Advertisement.objects.filter(id__in=ad_ids)
        
        # الحصول على جميع أكواد الأماكن المتأثرة
        affected_placements = set(ads.values_list('placement__code', flat=True))
        
        if action == 'activate':
            ads.update(active=True)
            message = _('تم تفعيل الإعلانات المختارة')
        elif action == 'deactivate':
            ads.update(active=False)
            message = _('تم إيقاف الإعلانات المختارة')
        elif action == 'delete':
            count = ads.count()
            ads.delete()
            message = f'تم حذف {count} إعلان'
        else:
            messages.error(request, _('إجراء غير صالح'))
            return redirect('advertisements:dashboard')
        
        # مسح كاش جميع الأماكن المتأثرة
        for placement_code in affected_placements:
            clear_ad_cache(placement_code)
        
        messages.success(request, message)
    
    return redirect('advertisements:dashboard')

# ==============================================
# وظائف API والتقارير
# ==============================================

@login_required
@user_passes_test(is_ads_admin)
def export_analytics(request):
    """تصدير تحليلات الإعلانات كملف CSV"""
    
    # الحصول على معاملات الفترة
    start_date_str = request.GET.get('start_date')
    end_date_str = request.GET.get('end_date')
    
    if start_date_str and end_date_str:
        try:
            start_date = timezone.make_aware(datetime.strptime(start_date_str, '%Y-%m-%d'))
            # نهاية يوم النهاية بتوقيت القاهرة (كان يُقارن بمنتصف الليل فيستبعد يوم النهاية نفسه)
            end_date = (timezone.make_aware(datetime.strptime(end_date_str, '%Y-%m-%d'))
                        + timedelta(days=1) - timedelta(microseconds=1))
        except ValueError:
            start_date = timezone.now() - timedelta(days=30)
            end_date = timezone.now()
    else:
        start_date = timezone.now() - timedelta(days=30)
        end_date = timezone.now()
    
    # استجابة CSV
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    start_local, end_local = timezone.localtime(start_date), timezone.localtime(end_date)
    response['Content-Disposition'] = f'attachment; filename="ad_analytics_{start_local:%Y%m%d}_to_{end_local:%Y%m%d}.csv"'

    # كتابة BOM لتفعيل UTF-8 في Excel
    response.write('\ufeff')
    
    writer = csv.writer(response)
    
    # كتابة العنوان
    writer.writerow([
        _('عنوان الإعلان'), _('النوع'), _('المكان'), _('المعلن'),
        _('تاريخ البدء'), _('تاريخ الانتهاء'), _('مرات الظهور'), _('النقرات'),
        _('نسبة النقر'), _('الحالة'), _('تاريخ الإنشاء')
    ])
    
    # الحصول على الإعلانات في الفترة المحددة
    ads = Advertisement.objects.filter(
        start_date__gte=start_date,
        end_date__lte=end_date
    ).select_related('placement')
    
    for ad in ads:
        ctr = ad.get_ctr()
        status = _('نشط') if ad.is_active() else _('غير نشط')
        
        writer.writerow([
            ad.title,
            ad.get_ad_type_display(),
            ad.placement.name,
            ad.advertiser_name,
            timezone.localtime(ad.start_date).strftime('%Y-%m-%d %H:%M'),
            timezone.localtime(ad.end_date).strftime('%Y-%m-%d %H:%M'),
            ad.impressions,
            ad.clicks,
            f'{ctr:.2f}%',
            status,
            timezone.localtime(ad.created_at).strftime('%Y-%m-%d %H:%M')
        ])
    
    return response

def ad_json_feed(request, placement_code=None):
    """تغذية JSON للإعلانات (للاستخدام في API أو AJAX)"""
    
    # التحقق من الصلاحيات إذا كان الطلب من داخل النظام
    # عدد الإعلانات المطلوبة
    try:
        count = int(request.GET.get('count', 3))
    except (TypeError, ValueError):
        count = 3
    count = max(count, 1)
    count = min(count, 10)  # حد أقصى 10 إعلانات
    
    # إنشاء استعلام للإعلانات النشطة
    ads_query = Advertisement.objects.filter(
        active=True,
        start_date__lte=timezone.now(),
        end_date__gte=timezone.now()
    ).select_related('placement')
    
    if placement_code:
        ads_query = ads_query.filter(placement__code=placement_code)
    
    # تطبيق الأولوية ثم عشوائية
    ads = list(ads_query.order_by('-priority'))
    
    # إذا كان هناك أكثر من العدد المطلوب، نختار عشوائياً مع مراعاة الأولوية
    if len(ads) > count:
        # فرز حسب الأولوية أولاً
        ads.sort(key=lambda x: x.priority, reverse=True)
        
        # أخذ أعلى الأولويات
        high_priority = [ad for ad in ads if ad.priority >= 3]
        medium_priority = [ad for ad in ads if ad.priority == 2]
        low_priority = [ad for ad in ads if ad.priority <= 1]
        
        selected_ads = []
        
        # توزيع الإعلانات حسب الأولوية
        if high_priority:
            selected_ads.extend(high_priority[:min(count, len(high_priority))])
        
        if len(selected_ads) < count and medium_priority:
            import random
            needed = count - len(selected_ads)
            selected_ads.extend(random.sample(medium_priority, min(needed, len(medium_priority))))
        
        if len(selected_ads) < count and low_priority:
            import random
            needed = count - len(selected_ads)
            selected_ads.extend(random.sample(low_priority, min(needed, len(low_priority))))
        
        ads = selected_ads
    
    # تحضير بيانات JSON
    ads_data = []
    base_url = request.build_absolute_uri('/')[:-1]  # إزالة الشرطة الأخيرة
    
    for ad in ads:
        # تحديد المحتوى حسب النوع
        if ad.ad_type == 'banner' and ad.image:
            content = request.build_absolute_uri(ad.image.url)
        elif ad.ad_type == 'text':
            content = ad.text_content
        elif ad.ad_type == 'html':
            content = ''  # لا نكشف كود HTML الخام في تغذية عامة
        elif ad.ad_type == 'video':
            content = ad.video_url
        else:
            content = ''
        
        ads_data.append({
            'id': ad.id,
            'uuid': str(ad.uuid),
            'title': ad.title,
            'type': ad.ad_type,
            'content': content,
            'link': ad.link,
            'impression_url': f'{base_url}/ads/impression/{ad.id}/',
            'click_url': f'{base_url}/ads/click/{ad.id}/',
            'width': ad.placement.width,
            'height': ad.placement.height,
            'placement': ad.placement.code,
            'target_blank': ad.target_blank,
            'nofollow': ad.nofollow,
        })
    
    return JsonResponse({
        'success': True,
        'ads': ads_data,
        'count': len(ads_data),
        'timestamp': timezone.now().isoformat(),
        'server_time': timezone.localtime().strftime('%Y-%m-%d %H:%M:%S'),
    })

# ==============================================
# إدارة الأماكن
# ==============================================

@login_required
@user_passes_test(is_ads_admin)
@require_POST
def delete_placement(request, pk):
    """حذف مكان الإعلان"""
    placement = get_object_or_404(AdPlacement, pk=pk)
    
    # التحقق من عدم وجود إعلانات مرتبطة
    if placement.advertisement_set.exists():
        messages.error(request, _('لا يمكن حذف مكان يحتوي على إعلانات. انقل الإعلانات أو احذفها أولاً.'))
        return redirect('advertisements:placements')
    
    # حفظ الكود لحذف الكاش
    placement_code = placement.code
    
    # الحذف
    placement.delete()
    
    # مسح الكاش
    clear_ad_cache(placement_code)
    
    messages.success(request, _('تم حذف مكان الإعلان'))
    return redirect('advertisements:placements')


# ==============================================
# تقرير الإعلانات وفحص الجاهزية (للـ staff)
# ==============================================
from django.contrib.admin.views.decorators import staff_member_required as _staff


@_staff
def ads_report(request):
    from analytics.reports import RANGES, resolve_range
    from .models import AdDailyStat
    from .readiness import check

    key, start, end = resolve_range(request.GET.get('range', '30d'))
    stats = AdDailyStat.objects.filter(date__gte=timezone.localtime(start).date(), date__lte=timezone.localtime(end).date())
    by_ad = {r['ad']: r for r in stats.values('ad').annotate(i=Sum('impressions'), c=Sum('clicks'))}
    now = timezone.now()
    ads = []
    for ad in Advertisement.objects.select_related('placement').order_by('-active', '-end_date'):
        r = by_ad.get(ad.id, {})
        imp, clk = r.get('i') or 0, r.get('c') or 0
        if not ad.active:
            state = ('موقوف', 'off')
        elif ad.start_date > now:
            state = ('مجدول', 'sched')
        elif ad.end_date < now:
            state = ('انتهى', 'off')
        else:
            state = ('يعمل', 'on')
        ads.append({'ad': ad, 'imp': imp, 'clk': clk, 'ctr': round(clk * 100 / imp, 2) if imp else 0,
                    'state': state, 'days_left': ad.days_remaining()})
    totals = stats.aggregate(i=Sum('impressions'), c=Sum('clicks'))
    placements = []
    for p in AdPlacement.objects.all().order_by('-active', '-priority'):
        running = sum(1 for a in ads if a['ad'].placement_id == p.id and a['state'][1] == 'on')
        imp = sum(a['imp'] for a in ads if a['ad'].placement_id == p.id)
        placements.append({'p': p, 'running': running, 'imp': imp})
    daily = list(stats.values('date').annotate(i=Sum('impressions'), c=Sum('clicks')).order_by('date'))
    return render(request, 'advertisements/report.html', {
        'readiness': check(),
        'ads': ads,
        'placements': placements,
        'totals': {'imp': totals['i'] or 0, 'clk': totals['c'] or 0,
                   'ctr': round((totals['c'] or 0) * 100 / totals['i'], 2) if totals['i'] else 0},
        'daily': daily,
        # رسم الظهور/النقرات اليومي (لـ Chart.js عبر json_script؛ الألوان من tokens الموقع في analytics.ts)
        'daily_chart': {'type': 'line', 'labels': [d['date'].strftime('%m/%d') for d in daily], 'datasets': [
            {'label': 'مرات الظهور', 'data': [d['i'] or 0 for d in daily], 'color': '--kz-s1', 'fill': True},
            {'label': 'النقرات', 'data': [d['c'] or 0 for d in daily], 'color': '--kz-s2'}]},
        'range_key': key,
        'ranges': RANGES,
    })


@_staff
def ad_csv(request, pk):
    """تقرير يومي لإعلان واحد (للإرسال للمعلن)."""
    from .models import AdDailyStat
    ad = get_object_or_404(Advertisement, pk=pk)
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="ad_{ad.pk}_report.csv"'
    response.write('﻿')
    w = csv.writer(response)
    w.writerow(['التاريخ', 'مرات الظهور', 'النقرات', 'نسبة النقر %'])
    for s in AdDailyStat.objects.filter(ad=ad).order_by('date'):
        w.writerow([s.date.isoformat(), s.impressions, s.clicks, round(s.clicks * 100 / s.impressions, 2) if s.impressions else 0])
    return response
