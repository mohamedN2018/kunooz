"""دعم كل صيغ الصور الشائعة بأمان.

- الصيغ التي تعرضها المتصفحات مباشرة (JPEG/PNG/GIF/WEBP/AVIF) تُحفظ كما هي.
- أي صيغة أخرى يقرأها Pillow (BMP, TIFF, ICO, TGA, PPM, PSD, JPEG2000, ...) تُحوَّل عند الرفع إلى PNG
  (مع شفافية) أو JPEG (بدونها) حتى تظهر في كل المتصفحات.
- SVG غير مقبول عمداً: ملف SVG يمكن أن يحوي سكربتاً يُنفَّذ عند فتحه من نطاق الموقع.

يُطبَّق تلقائياً على كل ImageField في تطبيق core عبر إشارة pre_save (انظر core/apps.py أو أسفل core/models.py).
"""
import mimetypes
import os
from io import BytesIO

from django.core.files.base import ContentFile
from PIL import Image, UnidentifiedImageError

WEB_FORMATS = {'JPEG', 'PNG', 'GIF', 'WEBP', 'AVIF'}
MAX_PIXELS = 40_000_000

# Python على Alpine بلا /etc/mime.types لا يعرف .webp → كانت صور WebP تُخدم application/octet-stream
# ومع X-Content-Type-Options: nosniff يرفض المتصفح عرضها (صورة "مش محمّلة").
for _ext, _type in (('.webp', 'image/webp'), ('.avif', 'image/avif'), ('.jfif', 'image/jpeg'), ('.jpe', 'image/jpeg'),
                    ('.svg', 'image/svg+xml'), ('.ico', 'image/x-icon'), ('.bmp', 'image/bmp'),
                    ('.heic', 'image/heic'), ('.heif', 'image/heif'), ('.tif', 'image/tiff'), ('.tiff', 'image/tiff')):
    mimetypes.add_type(_type, _ext)


def normalize_upload(fieldfile):
    """إن كان الملف المرفوع (غير المحفوظ بعد) بصيغة لا تعرضها المتصفحات يُستبدل بنسخة PNG/JPEG. يعيد True إن غيّره."""
    if not fieldfile or getattr(fieldfile, '_committed', True):
        return False
    upload = fieldfile.file
    try:
        upload.seek(0)
        with Image.open(upload) as img:
            fmt = (img.format or '').upper()
            if fmt in WEB_FORMATS:
                return False
            if img.width * img.height > MAX_PIXELS:
                return False   # التحقق في النماذج يرفضها برسالة واضحة
            img.load()
            if getattr(img, 'n_frames', 1) > 1:
                img.seek(0)
            has_alpha = img.mode in ('RGBA', 'LA', 'P') and ('transparency' in img.info or 'A' in img.getbands())
            out = img.convert('RGBA' if has_alpha else 'RGB')
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        upload.seek(0)
        return False
    buf = BytesIO()
    if has_alpha:
        out.save(buf, format='PNG', optimize=True)
        ext = 'png'
    else:
        out.save(buf, format='JPEG', quality=88, optimize=True)
        ext = 'jpg'
    base = os.path.splitext(os.path.basename(fieldfile.name or 'image'))[0] or 'image'
    fieldfile.save(f'{base}.{ext}', ContentFile(buf.getvalue()), save=False)
    return True


def file_exists(fieldfile):
    """True إن كان للحقل ملف موجود فعلاً في التخزين (المحلي)."""
    if not fieldfile or not getattr(fieldfile, 'name', ''):
        return False
    name = fieldfile.name
    if ':' in name or name.startswith(('/', '\\')):
        return False
    try:
        return fieldfile.storage.exists(name)
    except Exception:
        return False
