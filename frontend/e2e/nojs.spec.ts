import { expect, test } from '@playwright/test';
import { PUBLIC_PAGES } from './pages';

// JavaScript معطّل: المحتوى والتنقل والبحث يجب أن تبقى قابلة للاستخدام (لا شاشة تحميل عالقة ولا محتوى مخفي)
for (const path of PUBLIC_PAGES) {
  test(`بدون JS ${path}`, async ({ page }) => {
    await page.goto(path);
    await expect(page.locator('h1')).toBeVisible();
    // لا عنصر كشف تدريجي يبقى شفافاً (يُخفى فقط تحت html.js)
    const hidden = await page.evaluate(() => Array.from(document.querySelectorAll('[data-reveal]')).filter((el) => parseFloat(getComputedStyle(el).opacity) < 0.9).length);
    expect(hidden).toBe(0);
    // روابط التنقل الرئيسية ظاهرة (في noscript تُعرض القائمة)
    await expect(page.locator('.kz-nav a').first()).toBeVisible();
  });
}
