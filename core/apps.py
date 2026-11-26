from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'core'
    verbose_name = 'المحتوى'

    def ready(self):
        # يسجّل أنواع MIME (webp/avif/...) — بدونه تُخدم صور WebP كـ octet-stream فيرفض المتصفح عرضها
        from . import images  # noqa: F401
