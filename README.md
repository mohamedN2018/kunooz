# كنوز (Kunooz)

منصة عربية (RTL) للكورسات والمقالات والمنح والكتب. Django 5.2 + PostgreSQL (إنتاج) / SQLite (محلي) + Gunicorn + WhiteNoise، تُنشر عبر Dokploy.

## التشغيل محلياً

```powershell
uv venv --python 3.11 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements.txt

copy .env.example .env      # ثم املأ MY_SECRET_KEY (بدونه لن يعمل الخادم)
.venv\Scripts\python.exe manage.py migrate
.venv\Scripts\python.exe manage.py createsuperuser
.venv\Scripts\python.exe manage.py runserver
```

- محلياً على `http://` اترك `SECURE_COOKIES=False` وإلا لن يعمل تسجيل الدخول.
- التنسيق (Tailwind) يُبنى من `frontend/`: `cd frontend && npm ci && npm run build` (يُعاد بعد تعديل القوالب).

## الاختبارات

```powershell
.venv\Scripts\python.exe manage.py test core advertisements analytics
```

يعمل نفس الأمر في CI على PostgreSQL 17 (`.github/workflows/ci.yml`).

## النشر

`scripts/deploy.sh` يتحقق ثم يدفع إلى `main` ويستدعي webhook الخاص بـ Dokploy. عند كل تشغيل للحاوية يقوم `scripts/entrypoint.sh` بانتظار قاعدة البيانات، ثم نسخة احتياطية قبل أي migration جديد، ثم `migrate`.

قائمة متغيرات البيئة الكاملة في `.env.example`. مراجعة المشروع وخطة التطوير في `docs/audit/`.
