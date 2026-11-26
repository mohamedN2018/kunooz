#!/bin/sh
# يعمل تلقائياً عند كل تشغيل للحاوية (بعد كل نشر من Dokploy):
#   1) انتظار قاعدة البيانات
#   2) فحص Django (أي خطأ إعدادات يظهر بوضوح بدل أن يُفسَّر كأنه migrations ناقصة)
#   3) نسخة احتياطية (pg_dump) فقط إذا كانت هناك migrations جديدة، ثم migrate
#   4) نسخ الصور الموجودة في git إلى الـ volume الدائم (بدون الكتابة فوق أي صورة موجودة)
#   5) تشغيل gunicorn
set -e

APP=/usr/src/app
cd "$APP"
log() { echo "[entrypoint] $(date '+%Y-%m-%d %H:%M:%S') $*"; }

# يبدأ root فقط لتصحيح ملكية الـ volumes (الصورة القديمة كانت تعمل root فبقيت ملفاتها root:root)
# ثم يعيد تشغيل نفسه بالمستخدم غير الجذري app. الكود نفسه يبقى مملوكاً لـ root.
if [ "$(id -u)" = "0" ]; then
    mkdir -p "$APP/media" /s3files
    for d in "$APP/media" /s3files; do
        if [ -n "$(find "$d" ! -user app -print -quit 2>/dev/null)" ]; then
            log "تصحيح ملكية $d → app"
            chown -R app:app "$d"
        fi
    done
    # SQLite (LOCAL=True: تجربة محلية/CI) يحتاج الكتابة في مجلد التطبيق نفسه
    [ "${LOCAL:-True}" = "True" ] && chown app:app "$APP"
    exec su-exec app "$0" "$@"
fi

if [ "${LOCAL:-True}" = "False" ] && [ -n "$DB_HOST" ]; then
    log "انتظار قاعدة البيانات ${DB_HOST}:${DB_PORT:-5432} ..."
    i=0
    until pg_isready -h "$DB_HOST" -p "${DB_PORT:-5432}" -U "${DB_USER:-postgres}" -q; do
        i=$((i + 1))
        if [ "$i" -ge 60 ]; then log "قاعدة البيانات لم تستجب خلال 120 ثانية"; exit 1; fi
        sleep 2
    done
    log "قاعدة البيانات جاهزة"
fi

if [ "${SKIP_MIGRATE:-False}" != "True" ]; then
    if ! python manage.py check --fail-level ERROR; then
        log "خطأ: فشل فحص Django (راجع الرسالة أعلاه) — لن يبدأ الخادم"
        exit 1
    fi

    # migrate --check يخرج بـ 1 فقط عند وجود migrations غير مطبقة (الأخطاء الأخرى أُمسكت بالفحص السابق)
    if ! python manage.py migrate --check >/dev/null 2>&1; then
        log "توجد migrations جديدة → نسخة احتياطية كاملة لقاعدة البيانات قبل التطبيق"
        # اسم النسخة مشتق من قائمة الـ migrations المعلّقة: إعادة تشغيل متكررة (crash loop) لنفس القائمة
        # لا تأخذ نسخاً جديدة ولا تُزيح النسخة السليمة الأولى
        PENDING=$(python manage.py showmigrations --plan 2>/dev/null | grep '^\[ \]' | md5sum | cut -c1-10)
        if BACKUP_NAME="premigrate-$(cat VERSION 2>/dev/null || echo dev)-$PENDING" sh scripts/backup_db.sh /s3files/backups "${BACKUP_KEEP:-10}"; then
            log "تم حفظ النسخة الاحتياطية في /s3files/backups"
        else
            log "خطأ: فشلت النسخة الاحتياطية — لن تُطبَّق migrations (SKIP_BACKUP=True لتجاوز ذلك عمداً)"
            [ "${SKIP_BACKUP:-False}" = "True" ] || exit 1
        fi
        log "تطبيق migrations ..."
        python manage.py migrate --noinput
    else
        log "لا توجد migrations جديدة"
    fi
fi

# الصور المحفوظة في git (media-seed داخل الصورة) → volume الصور الدائم، دون استبدال أي ملف موجود
if [ -d "$APP/media-seed" ]; then
    mkdir -p "$APP/media"
    if cp -rn "$APP/media-seed/." "$APP/media/" 2>/dev/null; then
        log "تمت مزامنة الصور الأساسية مع volume الصور"
    else
        log "تحذير: تعذّر نسخ بعض الصور الأساسية إلى volume الصور (صلاحيات؟)"
    fi
fi

log "تشغيل: $*"
exec "$@"
