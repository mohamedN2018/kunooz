import os
from pathlib import Path
from decouple import config
from django.utils.translation import gettext_lazy as _

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent



# =========================
# BASE & SECURITY
# =========================

SECRET_KEY = config('MY_SECRET_KEY')
# DEBUG يُقرأ من البيئة؛ الافتراضي False حتى لا تظهر صفحات الأخطاء التفصيلية في الإنتاج
DEBUG = config('DEBUG', default=False, cast=bool)


MAIN_DOMAIN = config("MAIN_DOMAIN", default="kunooz.deplois.net").replace("https://", "").replace("http://", "").strip("/")

ALLOWED_HOSTS = [
    MAIN_DOMAIN,
    f"www.{MAIN_DOMAIN}",

    # Local development
    "127.0.0.1",
    "localhost",
]

CSRF_TRUSTED_ORIGINS = [
    f"https://{MAIN_DOMAIN}",
    f"https://www.{MAIN_DOMAIN}",
]

SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
# يمكن تعطيلها محلياً فقط (http://localhost) عبر متغير البيئة SECURE_COOKIES=False
CSRF_COOKIE_SECURE = config('SECURE_COOKIES', default=True, cast=bool)
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE
SESSION_COOKIE_HTTPONLY = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = 'strict-origin-when-cross-origin'
X_FRAME_OPTIONS = 'SAMEORIGIN'  # وليس DENY: CKEditor وإطارات الإعلانات /ads/render/ تُعرض داخل iframe من نفس الموقع
# اختيارية ومعطلة افتراضياً: فعّلها من بيئة Dokploy بعد التأكد أن كل الموقع يعمل على HTTPS.
# HSTS يصعب التراجع عنه (المتصفحات تتذكره)، لذا ابدأ بقيمة صغيرة مثل 3600.
SECURE_SSL_REDIRECT = config('SECURE_SSL_REDIRECT', default=False, cast=bool)
# فحص الصحة (Docker HEALTHCHECK من داخل الحاوية بـ http) لا يُحوَّل إلى https
SECURE_REDIRECT_EXEMPT = [r'^health/?$']
SECURE_HSTS_SECONDS = config('SECURE_HSTS_SECONDS', default=0, cast=int)

# خدمة ملفات media من Django (السلوك الحالي في الإنتاج). عطّلها إذا كان الـ reverse proxy يخدمها.
SERVE_MEDIA = config('SERVE_MEDIA', default=True, cast=bool)


# Application definition

INSTALLED_APPS = [
    'jazzmin',
    'django.contrib.sites',
    'django.contrib.sitemaps',

    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    # التطبيقات المضافة
    'adminsortable2',
    'crispy_forms',
    # 'ckeditor' أُزيل: المحرر الآن Jodit (static/vendor/jodit). الحزمة باقية لأن migration 0001 تستوردها.
    'django_user_agents',  # تحليل user agents
    'django.contrib.humanize',  # إضافة هذا

    'core',
    'advertisements',
    'analytics',  # تطبيق التحليلات

]
SITE_ID = 1


# إعدادات User Agents
USER_AGENTS_CACHE = 'default'

# إعدادات التحليلات
ANALYTICS_SETTINGS = {
    'ENABLE_TRACKING': config('ANALYTICS_ENABLED', default=True, cast=bool),
    'STORE_USER_DATA': True,
    'ANONYMIZE_IP': True,
    'COOKIE_DURATION': 365,  # أيام
}


MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'core.middleware.RejectNullBytesMiddleware',
    # يخدم ملفات static عند DEBUG=False (مثبتة مسبقاً في requirements.txt)
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'core.middleware.MaintenanceModeMiddleware',  # وضع الصيانة من إعدادات الموقع
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'django_user_agents.middleware.UserAgentMiddleware',  # تحليل user agents
    'analytics.middleware.AdvancedAnalyticsMiddleware',  # التحليلات المبسطة
]


ROOT_URLCONF = 'kunooz.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'core.context_processors.site_settings',
                'core.context_processors.heroSections',
                'core.context_processors.seo',
            ],
        },
    },
]

WSGI_APPLICATION = 'kunooz.wsgi.application'


# Database
# https://docs.djangoproject.com/en/5.2/ref/settings/#databases

if LOCAL := config('LOCAL', default=True, cast=bool):
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': config('DB_ENGINE'),
            'NAME': config('DB_NAME'),
            'USER': config('DB_USER'),
            'PASSWORD': config('DB_PASSWORD'),
            'HOST': config('DB_HOST'),
            'PORT': config('DB_PORT', cast=int),
        }
    }

# إعادة استخدام اتصالات PostgreSQL (بدلاً من فتح اتصال جديد لكل طلب) + فحص صلاحيتها
if not LOCAL:
    DATABASES['default']['CONN_MAX_AGE'] = config('CONN_MAX_AGE', default=60, cast=int)
    DATABASES['default']['CONN_HEALTH_CHECKS'] = True

# نسخة التطبيق: ملف VERSION يكتبه scripts/deploy.sh قبل كل commit؛ يظهر في /health ليتأكد النشر أن الحاوية الجديدة هي التي تعمل
try:
    APP_VERSION = (BASE_DIR / 'VERSION').read_text(encoding='utf-8').strip() or 'dev'
except OSError:
    APP_VERSION = 'dev'

# Password validation
# https://docs.djangoproject.com/en/5.2/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# Internationalization
# https://docs.djangoproject.com/en/5.2/topics/i18n/

# الموقع عربي بالكامل: رسائل Django ولوحة الإدارة والتواريخ بالعربية
LANGUAGE_CODE = 'ar'
TIME_ZONE = 'Africa/Cairo'
USE_I18N = True
USE_TZ = True


# =========================
# STATIC & MEDIA
# =========================
STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / "static"]
if os.path.isdir("/usr/src/app/static/") and Path("/usr/src/app/static/").resolve() != (BASE_DIR / "static").resolve():
    STATICFILES_DIRS.append("/usr/src/app/static/")
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'
# manage.py test: uploads go to a temp dir, never into the real media/ (tests used to leave files there)
import sys as _sys
if len(_sys.argv) > 1 and _sys.argv[1] == 'test':
    import tempfile as _tempfile
    MEDIA_ROOT = Path(_tempfile.mkdtemp(prefix='kunooz-test-media-'))

# ---- واجهة Vite (frontend/): الناتج في static/dist ويُقرأ manifest.json عبر {% vite_asset %} ----
# أثناء التطوير: cd frontend && npm run dev  ثم  VITE_DEV=True (HMR)
VITE_DEV = config('VITE_DEV', default=False, cast=bool)
VITE_DEV_SERVER = config('VITE_DEV_SERVER', default='http://127.0.0.1:5173')

# ملفات Vite عليها hash في اسمها (assets/name-HASH.js): كاش سنة. باقي الـ static كاش قصير.
import re as _re
_VITE_HASHED = _re.compile(r'/dist/assets/.+-[A-Za-z0-9_-]{8,}\.[a-z0-9]+$')


def _whitenoise_immutable(path, url):
    return bool(_VITE_HASHED.search(url))


WHITENOISE_IMMUTABLE_FILE_TEST = _whitenoise_immutable

STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    # gzip (وbrotli إن ثُبّتت الحزمة) مسبقاً عند collectstatic
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage'},
}

# عدد الوسطاء الموثوقين أمام التطبيق (Traefik وحده = 1، Cloudflare + Traefik = 2) لاستخراج IP العميل
TRUSTED_PROXY_HOPS = config('TRUSTED_PROXY_HOPS', default=1, cast=int)

# ---- Cache: Redis إن ضُبط REDIS_URL (مشترك بين العمال: rate limit/صيانة/إعلانات دقيقة)، وإلا ذاكرة العملية ----
_redis_url = config('REDIS_URL', default='')
if _redis_url:
    CACHES = {'default': {'BACKEND': 'core.cache.SafeRedisCache', 'LOCATION': _redis_url}}
else:
    CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}

# إعدادات crispy forms
CRISPY_TEMPLATE_PACK = 'bootstrap4'

# إعدادات التحميلات
FILE_UPLOAD_MAX_MEMORY_SIZE = 5242880  # 5MB
DATA_UPLOAD_MAX_MEMORY_SIZE = 5242880  # 5MB

LOGIN_REDIRECT_URL = '/dashboard/'
LOGOUT_REDIRECT_URL = '/'
LOGIN_URL = '/login/'

# Default primary key field type
# https://docs.djangoproject.com/en/5.2/ref/settings/#default-auto-field

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'



# سير عمل المراجعة: عند True لا ينشر محرر المحتوى (غير الـ staff) مباشرة بل يرسل للمراجعة
REQUIRE_EDITOR_REVIEW = config('REQUIRE_EDITOR_REVIEW', default=False, cast=bool)

# الأرقام بالأرقام الإنجليزية ونقطة عشرية (تنسيق ar الافتراضي يستخدم الفاصلة فيكسر قيم CSS مثل width: 12,5%)
FORMAT_MODULE_PATH = ['kunooz.formats']






# إعدادات البريد الإلكتروني
# القيم السرية تُقرأ من البيئة فقط (docker-compose يمرر EMAIL_HOST_USER / EMAIL_HOST_PASSWORD)
EMAIL_HOST_USER = config('EMAIL_HOST_USER', default='')
EMAIL_HOST_PASSWORD = config('EMAIL_HOST_PASSWORD', default='')
EMAIL_BACKEND = config(
    'EMAIL_BACKEND',
    default='django.core.mail.backends.smtp.EmailBackend' if EMAIL_HOST_USER
    else 'django.core.mail.backends.console.EmailBackend',
)
EMAIL_HOST = config('EMAIL_HOST', default='smtp.gmail.com')
EMAIL_PORT = config('EMAIL_PORT', default=587, cast=int)
EMAIL_USE_TLS = True
EMAIL_TIMEOUT = 15
DEFAULT_FROM_EMAIL = config('DEFAULT_FROM_EMAIL', default=f'كنوز <{EMAIL_HOST_USER or "noreply@" + MAIN_DOMAIN}>')

# =========================
# LOGGING — أخطاء الإنتاج كانت تُفقد بالكامل (DEBUG=False بدون LOGGING ولا ADMINS)
# كل شيء إلى stdout فيظهر في سجلات Dokploy/Docker. ADMIN_EMAIL اختياري لإرسال تقرير بكل 500.
# =========================
LOG_LEVEL = config('LOG_LEVEL', default='INFO').upper()
_admin_email = config('ADMIN_EMAIL', default='')
ADMINS = [('كنوز', _admin_email)] if _admin_email else []
SERVER_EMAIL = config('SERVER_EMAIL', default=DEFAULT_FROM_EMAIL)

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'verbose': {'format': '%(asctime)s %(levelname)s %(name)s: %(message)s'},
    },
    'filters': {
        'require_debug_false': {'()': 'django.utils.log.RequireDebugFalse'},
    },
    'handlers': {
        'console': {'class': 'logging.StreamHandler', 'formatter': 'verbose'},
        'mail_admins': {
            'level': 'ERROR',
            'class': 'django.utils.log.AdminEmailHandler',
            'filters': ['require_debug_false'],
        },
    },
    'root': {'handlers': ['console'], 'level': LOG_LEVEL},
    'loggers': {
        'django.request': {
            'handlers': ['console'] + (['mail_admins'] if ADMINS else []),
            'level': 'WARNING',
            'propagate': False,
        },
    },
}

# Sentry/GlitchTip اختياري: يعمل فقط إذا ضُبط SENTRY_DSN وثُبِّتت الحزمة sentry-sdk
_sentry_dsn = config('SENTRY_DSN', default='')
if _sentry_dsn:
    try:
        import sentry_sdk
        sentry_sdk.init(dsn=_sentry_dsn, send_default_pii=False,
                        traces_sample_rate=config('SENTRY_TRACES_RATE', default=0.0, cast=float))
    except ImportError:
        import logging as _logging
        _logging.getLogger(__name__).warning('SENTRY_DSN مضبوط لكن sentry-sdk غير مثبتة')

# إعدادات الجلسة
SESSION_COOKIE_AGE = 1209600  # أسبوعين بالثواني
SESSION_EXPIRE_AT_BROWSER_CLOSE = False
# كان True: كتابة في قاعدة البيانات مع كل طلب (حتى لقراءة صفحة). الجلسة تُحفظ الآن فقط عند تغييرها
SESSION_SAVE_EVERY_REQUEST = False






# =========================
# Jazzmin
# =========================
JAZZMIN_SETTINGS = {
    "site_title": "إدارة كنوز",
    "site_header": "كنوز",
    "site_brand": "كنوز",
    "welcome_sign": "مرحباً بك في لوحة تحكم كنوز",
    "copyright": "كنوز © 2026",
    "search_model": ["core.Post", "core.Category"],
    "user_avatar": None,
    # "language_chooser": True,
    "topmenu_links": [
        {"name": "الرئيسية", "url": "admin:index", "permissions": ["auth.view_user"]},
        {"name": "عرض الموقع", "url": "/", "new_window": True},
    ],
    "icons": {
        "auth": "fas fa-users-cog",
        "auth.user": "fas fa-user",
        "auth.Group": "fas fa-users",
        "core.Category": "fas fa-folder",
        "core.Tag": "fas fa-tags",
        "core.PostRevision": "fas fa-history",
        "core.Post": "fas fa-newspaper",
        "core.Comment": "fas fa-comments",
        "pages.Page": "fas fa-file",
    },
    "custom_css": "css/admin_rtl.css",
    "default_icon_parents": "fas fa-chevron-circle-left",
    "default_icon_children": "fas fa-circle",
}

JAZZMIN_UI_TWEAKS = {
    "navbar_small_text": False,
    "footer_small_text": False,
    "body_small_text": False,
    "brand_small_text": False,
    "brand_colour": False,
    "accent": "accent-primary",
    "navbar": "navbar-dark",
    "no_navbar_border": False,
    "navbar_fixed": False,
    "layout_boxed": False,
    "footer_fixed": False,
    "sidebar_fixed": False,
    "sidebar": "sidebar-dark-primary",
    "sidebar_nav_small_text": False,
    "sidebar_disable_expand": False,
    "sidebar_nav_child_indent": False,
    "sidebar_nav_compact_style": False,
    "sidebar_nav_legacy_style": False,
    "sidebar_nav_flat_style": False,
    "theme": "default",
    "dark_mode_theme": None,
    "button_classes": {
        "primary": "btn-primary",
        "secondary": "btn-secondary",
        "info": "btn-info",
        "warning": "btn-warning",
        "danger": "btn-danger",
        "success": "btn-success"
    }
}
