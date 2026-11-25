from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0011_fill_category_slugs_post_subtypes'),
    ]

    operations = [
        migrations.AlterField(
            model_name='category',
            name='slug',
            field=models.SlugField(allow_unicode=True, blank=True, help_text='يُولَّد تلقائياً من الاسم إن تُرك فارغاً', max_length=120, unique=True, verbose_name='الرابط'),
        ),
    ]
