// صفحات عامة تُفحص في كل الاختبارات (تحتاج بيانات تجريبية في القاعدة لتكون القوائم غير فارغة، لكنها تعمل فارغة أيضاً)
export const PUBLIC_PAGES = [
  '/', '/courses/', '/articles/', '/grants/', '/books/', '/search/?q=تجربة', '/about/', '/privacy/', '/terms/',
  '/contact/', '/advertise/', '/login/', '/register/', '/password-reset/',
];

/** تحذيرات لا تُحسب أخطاء: رسائل مشغّل WebGL البرمجي (swiftshader) في بيئة الاختبار */
export const IGNORABLE_CONSOLE = [/GPU stall/i, /GL Driver Message/i, /Blit feedback loop/i, /WebGL/i];
