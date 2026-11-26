#!/bin/sh
# نسخة احتياطية لقاعدة البيانات بصيغة pg_dump المخصصة (قابلة للاسترجاع بـ pg_restore، تشمل المخطط والفهارس والتسلسلات).
#   sh scripts/backup_db.sh [مجلد_الحفظ=/s3files/backups] [عدد_النسخ_المحفوظة=10]
# PostgreSQL: pg_dump من متغيرات DB_*.   غير ذلك (SQLite محلي): يستخدم scripts/backup_db.py (CSV).
#
# الاسترجاع (على قاعدة فارغة أو بعد حذف القديمة):
#   pg_restore --clean --if-exists --no-owner -h $DB_HOST -U $DB_USER -d $DB_NAME /s3files/backups/kunooz-XXXX.dump
# تفاصيل أكثر في docs/ops/backup-restore.md
set -e
OUT=${1:-/s3files/backups}
KEEP=${2:-10}
mkdir -p "$OUT"
STAMP=$(date +%Y%m%d-%H%M%S)

if [ "${LOCAL:-True}" = "False" ] && [ -n "$DB_HOST" ]; then
    # BACKUP_NAME (من entrypoint قبل migrate): اسم ثابت؛ إن وُجد الملف لا تُعاد النسخة ولا يدخل في تدوير kunooz-*
    if [ -n "${BACKUP_NAME:-}" ]; then
        FILE="$OUT/$BACKUP_NAME.dump"
        if [ -s "$FILE" ]; then echo "backup exists: $FILE (skipped)"; exit 0; fi
    else
        FILE="$OUT/kunooz-$STAMP.dump"
    fi
    trap 'rm -f "$FILE.tmp"' EXIT
    umask 077
    PGPASSWORD="$DB_PASSWORD" pg_dump -h "$DB_HOST" -p "${DB_PORT:-5432}" -U "$DB_USER" -d "$DB_NAME" -Fc -Z 6 -f "$FILE.tmp"
    mv "$FILE.tmp" "$FILE"
    # تحقق سريع أن الملف قابل للقراءة (يطبع قائمة المحتويات فقط)
    pg_restore -l "$FILE" >/dev/null
    echo "backup ok: $FILE ($(du -h "$FILE" | cut -f1))"
    # احتفظ بآخر N نسخة فقط
    ls -1t "$OUT"/kunooz-*.dump 2>/dev/null | tail -n +$((KEEP + 1)) | while read -r old; do rm -f "$old"; done
    ls -1t "$OUT"/premigrate-*.dump 2>/dev/null | tail -n +$((KEEP + 1)) | while read -r old; do rm -f "$old"; done
else
    python "$(dirname "$0")/backup_db.py" "$OUT" --keep "$KEEP"
fi
