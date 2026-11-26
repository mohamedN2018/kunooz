from django import forms
from django.contrib.auth.models import User
from django.contrib.auth.forms import (
    AuthenticationForm, 
    UserCreationForm, 
    PasswordResetForm, 
    SetPasswordForm,
    PasswordChangeForm
)
from .models import *
from .editor import PostEditorWidget

MAX_UPLOAD_IMAGE_BYTES = 5 * 1024 * 1024  # 5MB — FILE_UPLOAD_MAX_MEMORY_SIZE لا يحدّ حجم الرفع فعلياً


MAX_UPLOAD_IMAGE_PIXELS = 40_000_000


def check_image_size(upload):
    """يرفض الصور الأكبر من 5MB (يُستدعى من clean_<field> في النماذج)."""
    if upload and hasattr(upload, 'size') and upload.size > MAX_UPLOAD_IMAGE_BYTES:
        raise forms.ValidationError('حجم الصورة أكبر من 5 ميجابايت.')
    # ملف صغير بأبعاد هائلة يُفك كاملاً في الذاكرة عند إنشاء المصغّرة (مئات الميجابايت) → نرفضه قبل الفك
    image = getattr(upload, 'image', None)
    if image is not None and image.width * image.height > MAX_UPLOAD_IMAGE_PIXELS:
        raise forms.ValidationError('أبعاد الصورة كبيرة جداً (الحد 40 ميجابكسل).')
    return upload


# ======== وظيفة مساعدة للتنسيق التلقائي ========
# كلاسات دلالية (kz-input/kz-select/kz-textarea/kz-check) معرّفة في frontend/src/styles/app.css —
# بدل حقن كلاسات Tailwind من Python، فيتغير المظهر من CSS فقط ويدعم الثيمين تلقائياً.
AUTOCOMPLETE = {
    'username': 'username', 'password': 'current-password', 'old_password': 'current-password',
    'password1': 'new-password', 'password2': 'new-password', 'new_password1': 'new-password',
    'new_password2': 'new-password', 'email': 'email', 'first_name': 'given-name', 'last_name': 'family-name',
    'phone': 'tel', 'full_name': 'name', 'name': 'name',
}


def apply_field_styling(field, field_type, label=None, name=None):
    """يضيف الكلاس الدلالي المناسب لنوع الـ widget + خصائص مفيدة (maxlength/rows/autocomplete)."""
    widget = field.widget
    attrs = widget.attrs
    if isinstance(widget, forms.CheckboxInput):
        kz = 'kz-check'
    elif isinstance(widget, (forms.RadioSelect, forms.CheckboxSelectMultiple)):
        kz = ''
    elif isinstance(widget, forms.Select):  # يشمل SelectMultiple
        kz = 'kz-select'
    elif isinstance(widget, forms.Textarea):
        kz = 'kz-textarea'
    else:
        kz = 'kz-input'
    existing = ' '.join(c for c in attrs.get('class', '').split() if not c.startswith(('w-', 'px-', 'py-', 'border', 'rounded', 'focus:', 'dark:', 'transition', 'form-')))
    attrs['class'] = (kz + ' ' + existing).strip()

    if field_type in ('CharField', 'EmailField', 'URLField', 'SlugField') and getattr(field, 'max_length', None):
        attrs.setdefault('maxlength', str(field.max_length))
    if isinstance(widget, forms.Textarea):
        attrs.setdefault('rows', 4)
    elif field_type == 'IntegerField':
        attrs['type'] = 'number'
    elif field_type == 'DateField':
        attrs['type'] = 'date'
    elif field_type == 'DateTimeField':
        attrs['type'] = 'datetime-local'
    if name in AUTOCOMPLETE and 'autocomplete' not in attrs:
        attrs['autocomplete'] = AUTOCOMPLETE[name]
    return field


def auto_style_form(form_class):
    """ديكوراتور لتطبيق التنسيق التلقائي (يشمل حقول كلمة المرور أيضاً)."""
    class AutoStyledForm(form_class):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            for field_name, field in self.fields.items():
                field_type = type(field).__name__
                label = field.label or field_name.replace('_', ' ').title()
                apply_field_styling(field, field_type, label, field_name)

    return AutoStyledForm


# ======== فورمس المصادقة ========
@auto_style_form
class LoginForm(AuthenticationForm):
    username = forms.CharField(label='اسم المستخدم أو البريد الإلكتروني')
    password = forms.CharField(label='كلمة المرور', widget=forms.PasswordInput())
    remember_me = forms.BooleanField(
        required=False,
        label='تذكرني',
        widget=forms.CheckboxInput()
    )


@auto_style_form
class RegisterForm(UserCreationForm):
    email = forms.EmailField(required=True, label='البريد الإلكتروني', max_length=254)
    first_name = forms.CharField(max_length=30, required=False, label='الاسم الأول')
    last_name = forms.CharField(max_length=30, required=False, label='اسم العائلة')

    class Meta:
        model = User
        fields = ['username', 'email', 'first_name', 'last_name', 'password1', 'password2']
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['username'].widget.attrs.update({
            'placeholder': 'اختر اسم مستخدم فريد', 'data-check-username': True,
            'autocapitalize': 'none', 'spellcheck': 'false'})
        self.fields['email'].widget.attrs.update({'data-check-email': True, 'autocapitalize': 'none'})
        self.fields['password1'].widget.attrs.update({'placeholder': 'أدخل كلمة المرور', 'data-strength': True})
        self.fields['password2'].widget.attrs.update({'placeholder': 'أعد إدخال كلمة المرور'})

    def clean_email(self):
        email = self.cleaned_data.get('email')
        if email and User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('هذا البريد الإلكتروني مستخدم بالفعل!')
        return email


# ======== فورمس كلمة المرور ========
@auto_style_form
class CustomPasswordResetForm(PasswordResetForm):
    email = forms.EmailField(label='البريد الإلكتروني', max_length=254)


@auto_style_form
class ChangePasswordForm(PasswordChangeForm):
    old_password = forms.CharField(label='كلمة المرور الحالية', widget=forms.PasswordInput())
    new_password1 = forms.CharField(label='كلمة المرور الجديدة', widget=forms.PasswordInput())
    new_password2 = forms.CharField(label='تأكيد كلمة المرور', widget=forms.PasswordInput())

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['new_password1'].widget.attrs['data-strength'] = True


@auto_style_form
class CustomSetPasswordForm(SetPasswordForm):
    """تعيين كلمة مرور جديدة بعد رابط الاستعادة (بنفس التنسيق ومؤشر القوة)."""
    new_password1 = forms.CharField(label='كلمة المرور الجديدة', widget=forms.PasswordInput())
    new_password2 = forms.CharField(label='تأكيد كلمة المرور', widget=forms.PasswordInput())

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['new_password1'].widget.attrs['data-strength'] = True


# ======== فورمس المستخدمين ========
@auto_style_form
class UserProfileForm(forms.ModelForm):
    class Meta:
        model = UserProfile
        fields = ['full_name', 'bio', 'profile_image', 'phone', 'birth_date']
    
    def clean_profile_image(self):
        return check_image_size(self.cleaned_data.get('profile_image'))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['profile_image'].widget.attrs.update({'class': 'kz-input', 'accept': 'image/*'})
        self.fields['birth_date'].widget.attrs.update({'type': 'date'})


@auto_style_form
class UserRoleForm(forms.ModelForm):
    class Meta:
        model = UserProfile
        fields = ['is_content_editor', 'can_manage_comments', 'can_manage_categories']
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field_name in self.fields:
            self.fields[field_name].widget.attrs.update({'class': 'kz-check'})


# ======== فورم المنشورات ========
class PostForm(forms.ModelForm):
    # كان Meta و __init__ معرّفين مرتين؛ النسخة الثانية هي الفعالة فقط فأُبقيت
    tags_input = forms.CharField(
        required=False, label='الوسوم', max_length=500,
        widget=forms.TextInput(attrs={'placeholder': 'مثال: برمجة، منح ممولة، بايثون'}),
        help_text='افصل بين الوسوم بفاصلة',
    )

    class Meta:
        model = Post
        fields = [
            'title', 'category', 'content', 
            'image', 'featured_image',
            'excerpt', 'link', 'link_delay', 'status',
            'seo_title', 'seo_description', 'seo_keywords',
            'publish_date', 'deadline', 'subtype',
        ]
        
        widgets = {
            'title': forms.TextInput(attrs={
                'placeholder': 'أدخل عنوان المنشور',
                'required': True
            }),
            'category': forms.Select(attrs={'required': True}),
            'content': PostEditorWidget(),
            'image': forms.FileInput(attrs={
                'accept': 'image/*', 'data-preview': '#preview-image'
            }),
            'featured_image': forms.FileInput(attrs={
                'accept': 'image/*', 'data-preview': '#preview-featured'
            }),
            'excerpt': forms.Textarea(attrs={
                'rows': 3,
                'placeholder': 'ملخص مختصر للمنشور',
                'maxlength': '300'
            }),
            'link': forms.URLInput(attrs={
                'placeholder': 'https://example.com'
            }),
            'link_delay': forms.NumberInput(attrs={
                'min': 0,
                'max': 300
            }),
            'status': forms.Select(),
            'seo_title': forms.TextInput(attrs={
                'placeholder': 'عنوان لمحركات البحث'
            }),
            'seo_description': forms.Textarea(attrs={
                'rows': 2,
                'placeholder': 'وصف لمحركات البحث',
                'maxlength': '300'
            }),
            'seo_keywords': forms.TextInput(attrs={
                'placeholder': 'كلمات مفتاحية مفصولة بفواصل'
            }),
            'publish_date': forms.DateTimeInput(attrs={
                'type': 'datetime-local'
            }, format='%Y-%m-%dT%H:%M'),
            'deadline': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
        }
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        
        # تطبيق التنسيق التلقائي
        for field_name, field in self.fields.items():
            field_type = type(field).__name__
            label = field.label or field_name.replace('_', ' ').title()
            field = apply_field_styling(field, field_type, label, field_name)
        
        # إعدادات خاصة
        if not self['category'].value():
            self.fields['category'].empty_label = "-- اختر الفئة --"
        
        self.fields['title'].required = True
        self.fields['category'].required = True
        
        # إضافة أخطاء مخصصة للملخص
        self.fields['excerpt'].error_messages = {
            'max_length': 'الملخص لا يمكن أن يتجاوز 300 حرف.'
        }

        if self.instance.pk and not self.is_bound:
            self.initial['tags_input'] = '، '.join(self.instance.tags.values_list('name', flat=True))

    def clean_featured_image(self):
        return check_image_size(self.cleaned_data.get('featured_image'))

    def clean_image(self):
        return check_image_size(self.cleaned_data.get('image'))

    def clean(self):
        cleaned = super().clean()
        subtype, category = cleaned.get('subtype'), cleaned.get('category')
        if subtype and category and subtype not in Post.SUBTYPES_BY_SECTION.get(category.category_type, ()):
            self.add_error('subtype', 'هذا النوع لا يناسب القسم المختار (كتاب/ملخص للكتب، منحة/تدريب للمنح).')
        return cleaned

    def clean_tags_input(self):
        import re
        raw = self.cleaned_data.get('tags_input') or ''
        names = []
        for part in re.split(r'[,،;\n]+', raw):
            name = ' '.join(part.split())[:50]
            if name and name.lower() not in {n.lower() for n in names}:
                names.append(name)
        if len(names) > 15:
            raise forms.ValidationError('الحد الأقصى 15 وسماً.')
        return names

    def save_tags(self, post):
        """يُستدعى بعد حفظ المنشور (يحتاج pk)."""
        tags = []
        for name in self.cleaned_data.get('tags_input', []):
            tag = Tag.objects.filter(name__iexact=name).first() or Tag.objects.create(name=name)
            tags.append(tag)
        post.tags.set(tags)
      
# ======== فورم التعليقات ========
@auto_style_form
class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ['name', 'email', 'content']
        widgets = {
            'content': forms.Textarea(attrs={'rows': 4, 'maxlength': '2000', 'data-counter': '', 'autocomplete': 'off'}),
        }


# ======== فورم إعدادات الموقع ========
class SiteSettingsForm(forms.ModelForm):
    class Meta:
        model = SiteSettings
        fields = '__all__'
        widgets = {
            'site_description': forms.Textarea(attrs={'rows': 3}),
        }
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field_name, field in self.fields.items():
            field_type = type(field).__name__
            label = field.label or field_name.replace('_', ' ').title()
            field = apply_field_styling(field, field_type, label, field_name)


# ======== نموذج التواصل ========
class ContactForm(forms.Form):
    name = forms.CharField(label='الاسم', max_length=100)
    email = forms.EmailField(label='البريد الإلكتروني', max_length=254)
    subject = forms.CharField(label='الموضوع', max_length=150)
    message = forms.CharField(label='الرسالة', max_length=3000, widget=forms.Textarea(attrs={'rows': 6, 'data-counter': ''}))
    # honeypot: حقل مخفي بالـ CSS؛ البوتات تملؤه فنتجاهل الرسالة بصمت
    website = forms.CharField(required=False, widget=forms.TextInput(attrs={
        'tabindex': '-1', 'autocomplete': 'off', 'aria-hidden': 'true'}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            if name == 'website':
                continue
            apply_field_styling(field, 'TextField' if name == 'message' else field.__class__.__name__, None, name)
