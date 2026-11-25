/*
 * يفعّل محرر Jodit (MIT) على كل textarea[data-rich-editor].
 * بديل CKEditor 4 المنتهي الدعم. رفع الصور عبر /editor/upload-image/ (للمحررين فقط).
 */
(function () {
    'use strict';

    function csrfToken() {
        var input = document.querySelector('input[name=csrfmiddlewaretoken]');
        if (input) return input.value;
        var m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
        return m ? decodeURIComponent(m[1]) : '';
    }

    function isDark() {
        return document.documentElement.classList.contains('dark');
    }

    // الشريط اللاصق: ارتفاع هيدر الموقع (4.25rem = 68px) + شريط إجراءات المحرر إن وُجد + هامش صغير
    function stickyOffset() {
        var header = document.querySelector('.kz-header');
        var bar = document.querySelector('[data-editor-bar]');
        var h = header ? header.getBoundingClientRect().height : 68;
        var b = bar ? bar.getBoundingClientRect().height + 8 : 0;
        return Math.round(h + b + 8);
    }

    // ثيم Jodit يتبع ثيم الموقع (الألوان نفسها من tokens في post-editor.css؛ الصنف يغطي النوافذ المنبثقة)
    function applyTheme(editor) {
        var dark = isDark();
        editor.o.theme = dark ? 'dark' : 'default';
        if (editor.container) editor.container.classList.toggle('jodit_theme_dark', dark);
    }

    var BUTTONS = [
        'undo', 'redo', '|',
        'paragraph', 'bold', 'italic', 'underline', 'strikethrough', '|',
        'ul', 'ol', 'outdent', 'indent', '|',
        'align', 'brush', 'font', 'fontsize', '|',
        'link', 'image', 'video', 'table', 'hr', 'quote', '|',
        'eraser', 'source', 'fullsize', 'preview'
    ];

    function init(textarea) {
        if (textarea.dataset.editorReady || typeof Jodit === 'undefined') return;
        textarea.dataset.editorReady = '1';

        var editor = Jodit.make(textarea, {
            language: 'ar',
            direction: 'rtl',
            theme: isDark() ? 'dark' : 'default',
            minHeight: 420,
            height: 480,
            // المحرر يُنشأ داخل تبويب مخفي (عرضه 0) فكان الوضع التكيفي يختار شريط الموبايل المختصر
            toolbarAdaptive: false,
            toolbarSticky: true,
            toolbarStickyOffset: stickyOffset(),
            buttons: BUTTONS,
            buttonsMD: BUTTONS,
            buttonsSM: ['bold', 'italic', 'underline', '|', 'ul', 'ol', '|', 'paragraph', 'link', 'image', '|', 'undo', 'redo', 'dots'],
            buttonsXS: ['bold', 'italic', '|', 'ul', 'ol', '|', 'link', 'image', 'dots'],
            placeholder: 'اكتب محتوى المنشور هنا...',
            showCharsCounter: true,
            showWordsCounter: true,
            showXPathInStatusbar: false,
            askBeforePasteHTML: false,
            askBeforePasteFromWord: false,
            defaultActionOnPaste: 'insert_clear_html',
            beautifyHTML: false,
            spellcheck: true,
            // لا تُحفظ الصور كـ base64 داخل المحتوى (تضخم قاعدة البيانات)؛ تُرفع للسيرفر
            uploader: {
                url: '/editor/upload-image/',
                insertImageAsBase64URI: false,
                imagesExtensions: ['jpg', 'jpeg', 'png', 'gif', 'webp'],
                headers: { 'X-CSRFToken': csrfToken() },
                withCredentials: true,
                filesVariableName: function (i) { return 'files[' + i + ']'; },
                isSuccess: function (resp) { return resp && resp.success; },
                getMessage: function (resp) {
                    return (resp && resp.data && resp.data.messages || []).join(' ');
                },
                process: function (resp) {
                    return {
                        files: resp.data.files || [],
                        baseurl: resp.data.baseurl || '',
                        isImages: resp.data.isImages || [],
                        messages: resp.data.messages || [],
                        error: resp.success ? 0 : 1
                    };
                },
                error: function (e) {
                    this.j.message.error(e.message || 'تعذر رفع الصورة', 5000);
                }
            },
            image: { editSrc: true, editTitle: true, editAlt: true, editLink: true, editSize: true, editClass: false, editStyle: false, editId: false },
            link: { noFollowCheckbox: true, openInNewTabCheckbox: true },
            controls: {
                paragraph: {
                    list: {
                        p: 'فقرة', h2: 'عنوان رئيسي', h3: 'عنوان فرعي', h4: 'عنوان صغير',
                        blockquote: 'اقتباس', pre: 'كود'
                    }
                }
            },
            style: { fontFamily: '"Cairo Variable", Cairo, sans-serif', fontSize: '17px', lineHeight: '1.95' }
        });

        // المحتوى يُكتب في الـ textarea تلقائياً؛ نتأكد قبل الإرسال أيضاً
        var form = textarea.form;
        if (form) {
            form.addEventListener('submit', function () { textarea.value = editor.value; }, true);
        }
        textarea.joditEditor = editor;

        applyTheme(editor);
        window.addEventListener('kz:theme', function () { applyTheme(editor); });
        window.addEventListener('resize', function () { editor.o.toolbarStickyOffset = stickyOffset(); });
    }

    function initAll() {
        document.querySelectorAll('textarea[data-rich-editor]').forEach(init);
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initAll);
    } else {
        initAll();
    }
    window.initPostEditors = initAll;
})();
