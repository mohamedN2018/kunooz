#!/bin/sh
# نسخة احتياطية للصور المرفوعة (volume المرفقات) كأرشيف tar.gz.
#   sh scripts/backup_media.sh [مجلد_الحفظ=/s3files/backups] [عدد_النسخ=7]
# للنسخ خارج السيرفر: اربط المجلد بـ rclone/rsync/S3 من Dokploy (Schedules) أو cron على المضيف.
set -e
OUT=${1:-/s3files/backups}
KEEP=${2:-7}
SRC=${MEDIA_DIR:-/usr/src/app/media}
mkdir -p "$OUT"
FILE="$OUT/kunooz-media-$(date +%Y%m%d-%H%M%S).tar.gz"
tar -czf "$FILE.tmp" -C "$(dirname "$SRC")" "$(basename "$SRC")"
mv "$FILE.tmp" "$FILE"
echo "media backup ok: $FILE ($(du -h "$FILE" | cut -f1))"
ls -1t "$OUT"/kunooz-media-*.tar.gz 2>/dev/null | tail -n +$((KEEP + 1)) | while read -r old; do rm -f "$old"; done
