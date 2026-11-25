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

### الواجهة (Vite + Tailwind v4 + GSAP + Three.js)

ملفات `static/dist/` تُبنى ولا تُحفظ في git. قبل أول تشغيل (وبعد أي تعديل في `frontend/` أو القوالب):

```powershell
cd frontend
npm ci
npm run build          # ينتج ../static/dist (+ manifest.json)
```

أثناء التطوير: `npm run dev` ثم `VITE_DEV=True` في `.env` (HMR) أو أعد `npm run build` بعد كل تعديل.
فحوص الواجهة: `npx tsc --noEmit` · `npm run check:rtl` (يمنع ml-/mr-/left-/right- في القوالب) · `npm run icons` (يُعيد بناء sprite الأيقونات).
قواعد الواجهة والمكونات في `docs/frontend-guide.md`.

## Docker

```powershell
docker build -t kunooz:local .          # multi-stage: node يبني static/dist ثم Python بمستخدم غير root
docker compose up                       # يحتاج ملف .env (MY_SECRET_KEY, DB_*) وخدمة redis المضمّنة
```

`/health` يرد بـ `{"status","db","version"}`.

## الاختبارات

```powershell
.venv\Scripts\python.exe manage.py test core advertisements analytics
```

اختبارات المتصفح (Playwright: smoke + a11y + بدون JS + reduced-motion) مع خادم شغّال:

```powershell
cd frontend; $env:E2E_BASE_URL="http://127.0.0.1:8000"; npx playwright test --workers=1
```

يعمل نفس الأمر في CI على PostgreSQL 17 (`.github/workflows/ci.yml`).

## النشر

`scripts/deploy.sh` يتحقق ثم يدفع إلى `main` ويستدعي webhook الخاص بـ Dokploy. عند كل تشغيل للحاوية يقوم `scripts/entrypoint.sh` بانتظار قاعدة البيانات، ثم نسخة احتياطية قبل أي migration جديد، ثم `migrate`.

قائمة متغيرات البيئة الكاملة في `.env.example`. مراجعة المشروع وخطة التطوير في `docs/audit/`.
