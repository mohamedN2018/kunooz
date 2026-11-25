from django.db import migrations, models


class Migration(migrations.Migration):
    """يضيف Category.slug (غير فريد مؤقتاً ليُملأ في 0011 ثم يصير فريداً في 0012) و Post.subtype."""

    dependencies = [
        ('core', '0009_phase0b_post_indexes'),
    ]

    operations = [
        migrations.AddField(
            model_name='category',
            name='slug',
            field=models.SlugField(allow_unicode=True, blank=True, default='', max_length=120, verbose_name='الرابط'),
        ),
        migrations.AddField(
            model_name='post',
            name='subtype',
            field=models.CharField(blank=True, choices=[('book', 'كتاب'), ('summary', 'ملخص'), ('scholarship', 'منحة دراسية'), ('training', 'تدريب')], default='', help_text='كتاب/ملخص للكتب، ومنحة/تدريب للمنح. يظهر كشارة على البطاقة ويُستخدم في التصفية', max_length=12, verbose_name='النوع الفرعي'),
        ),
    ]
