# النسخ الاحتياطي والاسترجاع

## ما يُنسخ تلقائياً
- **قبل كل migration جديد**: يأخذ `scripts/entrypoint.sh` نسخة `pg_dump` (صيغة custom) باسم `premigrate-<VERSION>-<hash>.dump` في `/s3files/backups` (volume `django-folder`). الاسم مشتق من قائمة الـ migrations المعلّقة، فإعادة تشغيل متكررة لا تأخذ نسخاً جديدة ولا تُزيح النسخة السليمة. إن فشلت النسخة لا تُطبَّق الـ migrations.

## جدولة نسخ يومية (Dokploy → Schedules، أو cron على المضيف)
```
docker compose exec -T kunooz sh scripts/backup_db.sh /s3files/backups 14
docker compose exec -T kunooz sh scripts/backup_media.sh /s3files/backups 7
docker compose exec -T kunooz python manage.py cleanup_data
```
**انسخ مجلد `/s3files/backups` خارج السيرفر** (rclone إلى S3/Drive أو rsync) — نسخة على نفس الجهاز لا تحمي من فقدانه.

## الاسترجاع (جرّبه على staging قبل الحاجة إليه)
النسخ موجودة في volume `django-folder` (على المضيف: `/var/lib/docker/volumes/<project>_django-folder/_data/backups/`).
1. أوقف التطبيق: `docker compose stop kunooz`
2. استرجع القاعدة (المتغيرات تُقرأ داخل حاوية القاعدة، لا في shell المضيف):
   ```
   docker compose exec -T kunooz-db sh -c 'pg_restore --clean --if-exists --no-owner -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
     < /var/lib/docker/volumes/<project>_django-folder/_data/backups/kunooz-XXXX.dump
   ```
3. استرجع الصور (حاوية مؤقتة لأن kunooz متوقفة):
   ```
   docker compose run --rm --no-deps --entrypoint sh kunooz -c 'tar -xzf /s3files/backups/kunooz-media-XXXX.tar.gz -C /usr/src/app'
   ```
4. شغّل التطبيق: `docker compose start kunooz` ثم `scripts/check_live.sh`.

## التراجع عن نشر (rollback)
الـ migrations لا تُلغى تلقائياً. تراجع الكود وحده (git revert) قد يفشل إن كان الكود القديم لا يعرف أعمدة جديدة NOT NULL.
القاعدة الآمنة: **استرجع نسخة ما قبل الـ migration** ثم انشر الكود القديم. نسخة `premigrate-*` تؤخذ قبل أي migrate (إلا إن شُغّل بـ `SKIP_BACKUP=True`).

## الترقية من الصورة القديمة (كانت تعمل root)
الصورة الحالية تعمل بالمستخدم `app` (uid/gid 10001). الـ entrypoint يبدأ root لحظياً ليصحّح ملكية `media` و `/s3files` القديمة (root) ثم ينزل إلى `app`، فلا حاجة لخطوة يدوية.
