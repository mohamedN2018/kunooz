# النسخ الاحتياطي والاسترجاع

## ما يُنسخ تلقائياً
- **قبل كل migration جديد**: يأخذ `scripts/entrypoint.sh` نسخة `pg_dump` (صيغة custom) في `/s3files/backups` (volume `django-folder`) ويحتفظ بآخر 10. إن فشلت النسخة لا تُطبَّق الـ migrations.

## جدولة نسخ يومية (Dokploy → Schedules، أو cron على المضيف)
```
docker compose exec -T kunooz sh scripts/backup_db.sh /s3files/backups 14
docker compose exec -T kunooz sh scripts/backup_media.sh /s3files/backups 7
docker compose exec -T kunooz python manage.py cleanup_data
```
**انسخ مجلد `/s3files/backups` خارج السيرفر** (rclone إلى S3/Drive أو rsync) — نسخة على نفس الجهاز لا تحمي من فقدانه.

## الاسترجاع (جرّبه على staging قبل الحاجة إليه)
1. أوقف التطبيق: `docker compose stop kunooz`
2. استرجع القاعدة:
   `docker compose exec -T kunooz-db pg_restore --clean --if-exists --no-owner -U $DB_USER -d $DB_NAME < /path/kunooz-XXXX.dump`
   (أو انسخ الملف داخل الحاوية ثم `pg_restore ...`)
3. استرجع الصور: `tar -xzf kunooz-media-XXXX.tar.gz -C /usr/src/app/` داخل حاوية kunooz (أو على الـ volume).
4. شغّل التطبيق: `docker compose start kunooz` ثم `scripts/check_live.sh`.

## التراجع عن نشر (rollback)
الـ migrations لا تُلغى تلقائياً. تراجع الكود وحده (git revert) قد يفشل إن كان الكود القديم لا يعرف أعمدة جديدة NOT NULL.
القاعدة الآمنة: **استرجع نسخة ما قبل الـ migration** ثم انشر الكود القديم. النسخة موجودة دائماً لأن الـ entrypoint يأخذها قبل أي migrate.
