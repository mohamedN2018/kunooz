"""صفحات ثابتة: من نحن، سياسة الخصوصية، أعلن معنا، و ads.txt (مطلوبة لقبول الموقع في شبكات الإعلانات)."""
import logging

from django.db.models import Count, Q
from django.http import HttpResponse
from django.conf import settings
from django.contrib import messages
from django.core.mail import send_mail
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET

from . import ratelimit
from .forms import ContactForm
from .models import Category, Post, SiteSettings

logger = logging.getLogger(__name__)
CONTACT_MAX_PER_HOUR = 5


def _site():
    return SiteSettings.objects.first()


@require_GET
def about(request):
    site = _site()
    counts = dict(Post.objects.live().values_list('category__category_type').annotate(n=Count('id')))
    return render(request, 'pages/about.html', {
        'site': site,
        'counts': [(label, counts.get(key, 0)) for key, label in Category.CATEGORY_TYPES],
        # نفس الأرقام مع مفتاح القسم (لون/رابط البطاقة في القالب)
        'section_counts': [(key, label, counts.get(key, 0)) for key, label in Category.CATEGORY_TYPES],
    })


@require_GET
def privacy(request):
    return render(request, 'pages/privacy.html', {'site': _site(), 'updated': timezone.localdate()})


@require_GET
def terms(request):
    return render(request, 'pages/terms.html', {'site': _site(), 'updated': timezone.localdate()})


def contact(request):
    """نموذج تواصل: يصل إلى SiteSettings.contact_email. محدود لكل IP + honeypot ضد البوتات."""
    site = _site()
    if request.method == 'POST':
        ip = ratelimit.client_ip(request)
        if ratelimit.is_limited('contact', ip, CONTACT_MAX_PER_HOUR):
            messages.error(request, 'أرسلت رسائل كثيرة. حاول مرة أخرى بعد قليل.')
            return render(request, 'pages/contact.html', {'site': site, 'form': ContactForm()}, status=429)
        form = ContactForm(request.POST)
        if form.is_valid():
            ratelimit.hit('contact', ip, 3600)
            data = form.cleaned_data
            if not data['website']:  # honeypot فارغ = إنسان
                recipient = (site.contact_email if site and site.contact_email else None) or settings.DEFAULT_FROM_EMAIL
                try:
                    send_mail(
                        subject='[تواصل - كنوز] %s' % ' '.join(data['subject'].split())[:150],
                        message='الاسم: %s\nالبريد: %s\n\n%s' % (data['name'], data['email'], data['message']),
                        from_email=settings.DEFAULT_FROM_EMAIL,
                        recipient_list=[recipient],
                        fail_silently=False,
                    )
                except Exception:
                    logger.exception('contact form email failed')
                    messages.error(request, 'تعذّر إرسال رسالتك الآن. حاول لاحقاً.')
                    return render(request, 'pages/contact.html', {'site': site, 'form': form}, status=500)
            messages.success(request, 'وصلتنا رسالتك، وسنرد عليك قريباً.')
            return redirect('contact')
    else:
        form = ContactForm()
    return render(request, 'pages/contact.html', {'site': site, 'form': form})


@require_GET
def advertise(request):
    from advertisements.models import AdPlacement
    from analytics.models import PageView, VisitorSession
    since = timezone.now() - timezone.timedelta(days=30)
    sessions = VisitorSession.objects.filter(start_time__gte=since)
    return render(request, 'pages/advertise.html', {
        'site': _site(),
        'placements': AdPlacement.objects.filter(active=True).order_by('-priority'),
        # أرقام حقيقية من التحليلات (آخر 30 يوماً) — لا أرقام تقديرية
        'monthly_visits': sessions.count(),
        'monthly_unique': sessions.exclude(visitor_id=None).values('visitor_id').distinct().count()
                          + sessions.filter(visitor_id=None).count(),
        'monthly_pageviews': PageView.objects.filter(timestamp__gte=since).count(),
        'posts_count': Post.objects.live().count(),
    })


@require_GET
def ads_txt(request):
    site = _site()
    body = (site.ads_txt.strip() + '\n') if site and site.ads_txt.strip() else '# لا توجد شبكات إعلانات مسجلة بعد\n'
    return HttpResponse(body, content_type='text/plain; charset=utf-8')
