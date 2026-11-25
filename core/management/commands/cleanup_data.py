"""
تنظيف البيانات القديمة (سياسة الاحتفاظ) حتى لا تتضخم قاعدة البيانات.

الاستخدام (يُنصح بتشغيله يومياً من cron أو من مجدول Dokploy):

    python manage.py cleanup_data                          # القيم الافتراضية
    python manage.py cleanup_data --dry-run                # يعرض ما سيُحذف دون حذف أي شيء
    python manage.py cleanup_data --analytics-days 90 --ads-stat-days 365 --system-log-days 30
    python manage.py cleanup_data --analytics-days 0       # 0 = لا تحذف هذا النوع إطلاقاً

ما الذي يُحذف:
  * --analytics-days (الافتراضي 180): مشاهدات الصفحات PageView، وجلسات الزوار VisitorSession،
    والزوار الفوريون RealTimeVisitor الأقدم من N يوماً (حذف على دفعات لتفادي أقفال طويلة).
    الأرقام المجمَّعة تبقى سليمة: Country (إجمالي الزيارات) و SiteAnalytics (الملخص اليومي) لا تُمس.
  * --ads-stat-days (الافتراضي 400): AdDailyStat الأقدم من N يوماً. عدّادات الإعلان الكلية
    (Advertisement.impressions/clicks) لا تُمس.
  * --system-log-days (الافتراضي 90): سجلات النظام SystemLog الأقدم من N يوماً.
  * ثم يستدعي clearsessions لحذف جلسات Django المنتهية (إلا مع --dry-run فيكتفي بعدّها).

--batch-size (الافتراضي 5000): عدد الصفوف في كل دفعة حذف.
"""
from datetime import timedelta

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db.models import Q
from django.utils import timezone


def delete_in_batches(queryset, batch_size):
    """يحذف queryset على دفعات من المفاتيح الأساسية ويُرجع إجمالي ما حُذف."""
    total = 0
    model = queryset.model
    while True:
        ids = list(queryset.order_by('pk').values_list('pk', flat=True)[:batch_size])
        if not ids:
            return total
        model._base_manager.filter(pk__in=ids).delete()
        total += len(ids)


class Command(BaseCommand):
    help = 'حذف بيانات التحليلات والإحصاءات والسجلات الأقدم من مدة الاحتفاظ (وجلسات Django المنتهية).'

    def add_arguments(self, parser):
        parser.add_argument('--analytics-days', type=int, default=180,
                            help='مشاهدات الصفحات/الجلسات/الزوار الفوريون الأقدم من N يوماً (0 = لا حذف). الافتراضي 180')
        parser.add_argument('--ads-stat-days', type=int, default=400,
                            help='إحصاءات الإعلانات اليومية الأقدم من N يوماً (0 = لا حذف). الافتراضي 400')
        parser.add_argument('--system-log-days', type=int, default=90,
                            help='سجلات النظام الأقدم من N يوماً (0 = لا حذف). الافتراضي 90')
        parser.add_argument('--batch-size', type=int, default=5000, help='حجم دفعة الحذف. الافتراضي 5000')
        parser.add_argument('--dry-run', action='store_true', help='عرض ما سيُحذف دون حذف')

    def handle(self, *args, **options):
        dry = options['dry_run']
        batch = max(options['batch_size'], 1)
        now = timezone.now()
        prefix = '[تجريبي] ' if dry else ''
        self.results = {}

        def run(label, qs):
            n = qs.count() if dry else delete_in_batches(qs, batch)
            self.results[label] = n
            self.stdout.write(f'{prefix}{label}: {n}')

        days = options['analytics_days']
        if days > 0:
            from analytics.models import PageView, RealTimeVisitor, VisitorSession
            cutoff = now - timedelta(days=days)
            # المشاهدات أولاً (أكبر جدول)، ثم الجلسات (الحذف المتسلسل يزيل ما تبقّى من مشاهداتها)
            run('مشاهدات الصفحات', PageView.objects.filter(timestamp__lt=cutoff))
            run('الزوار الفوريون', RealTimeVisitor.objects.filter(last_activity__lt=cutoff))
            run('جلسات الزوار', VisitorSession.objects.filter(
                Q(last_seen__lt=cutoff) | Q(last_seen__isnull=True, start_time__lt=cutoff)))

        days = options['ads_stat_days']
        if days > 0:
            from advertisements.models import AdDailyStat
            run('إحصاءات الإعلانات اليومية',
                AdDailyStat.objects.filter(date__lt=timezone.localdate() - timedelta(days=days)))

        days = options['system_log_days']
        if days > 0:
            from core.models import SystemLog
            run('سجلات النظام', SystemLog.objects.filter(created_at__lt=now - timedelta(days=days)))

        # جلسات Django المنتهية
        if dry:
            from django.contrib.sessions.models import Session
            expired = Session.objects.filter(expire_date__lt=now).count()
            self.results['جلسات Django المنتهية'] = expired
            self.stdout.write(f'{prefix}جلسات Django المنتهية: {expired}')
        else:
            call_command('clearsessions', verbosity=0)
            self.stdout.write('تم تنفيذ clearsessions')
        self.stdout.write(self.style.SUCCESS('انتهى التنظيف' if not dry else 'انتهى الفحص التجريبي (لم يُحذف شيء)'))
