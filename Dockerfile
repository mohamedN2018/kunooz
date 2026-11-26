# Kunooz — صورة الإنتاج (Dokploy / docker compose) — متعددة المراحل
#   1) assets: Node يبني الواجهة (Vite + Tailwind v4 + three/gsap) → static/dist
#   2) runtime: Python بدون أدوات بناء، يعمل بمستخدم غير root

# ---------- 1) الواجهة ----------
FROM node:24-alpine AS assets
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json frontend/
RUN cd frontend && npm ci --no-audit --no-fund
# Tailwind يمسح القوالب وملفات الوسوم لاستخراج الكلاسات المستخدمة
COPY frontend frontend
COPY templates templates
COPY core/templatetags core/templatetags
RUN cd frontend && npm run build

# ---------- 2) التشغيل ----------
FROM python:3.11-alpine AS runtime

WORKDIR /usr/src/app

ENV TZ=Africa/Cairo \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# pg_isready (انتظار القاعدة) + pg_dump (نسخ احتياطي) + tzdata. لا gcc: كل الحزم تأتي wheels جاهزة (musllinux).
RUN apk add --no-cache tzdata postgresql-client libjpeg-turbo libwebp zlib su-exec

COPY requirements.txt ./
RUN pip install --only-binary=:all: -r requirements.txt

# مستخدم غير root بمعرّف ثابت (10001) كي لا تتغير ملكية الـ volumes مع تغيّر الصورة الأساسية.
# الكود يبقى مملوكاً لـ root (للقراءة فقط من التطبيق)؛ الكتابة مسموحة فقط في media و /s3files.
RUN addgroup -g 10001 -S app && adduser -u 10001 -S -G app -h /usr/src/app app

COPY . .
COPY --from=assets /build/static/dist static/dist

# ملفات static تُجمع وقت البناء (--clear يمسح أي بقايا) وتُخدم عبر WhiteNoise.
# الصور الموجودة في git تُحفظ في media-seed لأن media/ يُغطى بالـ volume الدائم وقت التشغيل.
RUN MY_SECRET_KEY=build-only-not-a-secret LOCAL=True DEBUG=False \
        python manage.py collectstatic --noinput --clear --verbosity 0 \
    && cp -a media media-seed \
    && sed -i 's/\r$//' scripts/*.sh \
    && chmod +x scripts/*.sh \
    && mkdir -p /s3files media \
    && chown -R app:app /s3files media

# لا USER هنا: entrypoint يبدأ root ليصحّح ملكية الـ volumes القديمة (كانت root) ثم ينزل إلى app عبر su-exec
EXPOSE 80

# 80 يتطلب net.ipv4.ip_unprivileged_port_start=0 (مضبوط في docker-compose.yml) كي لا نغيّر منفذ Traefik/Dokploy
HEALTHCHECK --interval=10s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:80/health', timeout=4).status == 200 else 1)"

ENTRYPOINT ["/usr/src/app/scripts/entrypoint.sh"]
CMD ["gunicorn", "--chdir", "/usr/src/app", "--access-logfile", "-", "--error-logfile", "-", "--bind", "0.0.0.0:80", "kunooz.wsgi:application"]
