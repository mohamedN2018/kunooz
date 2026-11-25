from django.db import migrations


def recompute_bounce_flags(apps, schema_editor):
    """
    إعادة حساب PageView.is_bounce للبيانات الموجودة.
    كان الـ middleware القديم يعلّم الصفحة الأولى في الجلسات متعددة الصفحات كارتداد (معكوس)،
    ولا يعلّم أبداً الجلسات ذات الصفحة الواحدة. التعريف الصحيح: الارتداد = جلسة بمشاهدة واحدة فقط.
    """
    PageView = apps.get_model('analytics', 'PageView')
    PageView.objects.filter(session__page_count__lte=1, is_bounce=False).update(is_bounce=True)
    PageView.objects.filter(session__page_count__gt=1, is_bounce=True).update(is_bounce=False)


class Migration(migrations.Migration):

    dependencies = [
        ('analytics', '0003_phase0b_indexes'),
    ]

    operations = [
        # لا رجوع للقيم القديمة (كانت خاطئة)؛ العكس لا يفعل شيئاً
        migrations.RunPython(recompute_bounce_flags, migrations.RunPython.noop),
    ]
