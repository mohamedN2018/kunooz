from django.db import migrations
from django.utils.text import slugify

# كلمات التخمين القديمة (كانت في views.books()/grants()): عنوان أو كلمات مفتاحية تحتوي الكلمة
SUBTYPE_RULES = {
    # الترتيب = الأولوية عند تعارض الكلمتين: «ملخص كتاب» ملخص، و«منحة تدريبية» منحة
    'books': (('summary', 'ملخص'), ('book', 'كتاب')),
    'grants': (('scholarship', 'منحة'), ('training', 'تدريب')),
}


def infer_subtype(category_type, title, seo_keywords):
    """يعيد النوع الفرعي المستنتج بنفس منطق التخمين القديم، أو '' إن لم تنطبق أي كلمة. العنوان يسبق الكلمات المفتاحية."""
    rules = SUBTYPE_RULES.get(category_type)
    if not rules:
        return ''
    for text in (title or '', seo_keywords or ''):
        for subtype, word in rules:
            if word in text:
                return subtype
    return ''


def fill_subtypes(apps, schema_editor):
    Post = apps.get_model('core', 'Post')
    qs = Post.objects.filter(subtype='', category__category_type__in=list(SUBTYPE_RULES))
    for post in qs.select_related('category').only('id', 'title', 'seo_keywords', 'category__category_type').iterator():
        subtype = infer_subtype(post.category.category_type, post.title, post.seo_keywords)
        if subtype:
            Post.objects.filter(pk=post.pk).update(subtype=subtype)


def fill_category_slugs(apps, schema_editor):
    Category = apps.get_model('core', 'Category')
    used = set(Category.objects.exclude(slug='').values_list('slug', flat=True))
    for cat in Category.objects.filter(slug='').order_by('id'):
        base = slugify(cat.name, allow_unicode=True)[:100] or 'category'
        slug, i = base, 2
        while slug in used:
            slug = f'{base}-{i}'
            i += 1
        used.add(slug)
        Category.objects.filter(pk=cat.pk).update(slug=slug)


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0010_category_slug_post_subtype'),
    ]

    operations = [
        migrations.RunPython(fill_category_slugs, migrations.RunPython.noop),
        migrations.RunPython(fill_subtypes, migrations.RunPython.noop),
    ]
