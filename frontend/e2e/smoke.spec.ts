import { expect, test } from '@playwright/test';
import { IGNORABLE_CONSOLE, PUBLIC_PAGES } from './pages';

for (const path of PUBLIC_PAGES) {
  test(`smoke ${path}`, async ({ page }) => {
    const problems: string[] = [];
    page.on('console', (m) => {
      if (m.type() === 'error' && !IGNORABLE_CONSOLE.some((r) => r.test(m.text()))) problems.push(`console: ${m.text()}`);
    });
    page.on('pageerror', (e) => problems.push(`pageerror: ${e.message}`));
    page.on('response', (r) => { if (r.status() >= 400 && !r.url().includes('/autocomplete_search/')) problems.push(`http ${r.status()} ${r.url()}`); });

    const res = await page.goto(path, { waitUntil: 'load' });
    expect(res?.status()).toBe(200);
    await page.waitForTimeout(800);

    // صفحة واحدة <h1>، عنوان غير فارغ، لغة واتجاه صحيحان
    expect(await page.locator('h1').count(), 'عدد h1').toBe(1);
    expect((await page.title()).trim().length).toBeGreaterThan(3);
    await expect(page.locator('html')).toHaveAttribute('dir', 'rtl');
    await expect(page.locator('html')).toHaveAttribute('lang', 'ar');

    // لا تمرير أفقي
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow, 'تمرير أفقي بالبكسل').toBeLessThanOrEqual(0);

    // كل صورة لها أبعاد (CLS) ونص بديل
    const bad = await page.evaluate(() => Array.from(document.images).filter((i) => !i.hasAttribute('width') || !i.hasAttribute('height') || !i.hasAttribute('alt')).map((i) => i.currentSrc || i.src));
    expect(bad, 'صور بلا width/height/alt').toEqual([]);

    expect(problems).toEqual([]);
  });
}

test('البحث بالكيبورد: Ctrl+K يفتح الحوار ويحجز التركيز', async ({ page, isMobile }) => {
  test.skip(!!isMobile, 'اختصار لوحة المفاتيح');
  await page.goto('/');
  await page.keyboard.press('Control+k');
  await expect(page.locator('#kz-search-dialog')).toBeVisible();
  await expect(page.locator('#kz-search-input')).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(page.locator('#kz-search-dialog')).toBeHidden();
});

test('تبديل الثيم يُحفظ في الكوكي والصنف', async ({ page }) => {
  await page.goto('/about/');
  const before = await page.evaluate(() => document.documentElement.classList.contains('dark'));
  await page.locator('[data-theme-toggle]').first().click();
  const after = await page.evaluate(() => document.documentElement.classList.contains('dark'));
  expect(after).toBe(!before);
  const cookie = (await page.context().cookies()).find((c) => c.name === 'theme');
  expect(cookie?.value).toBe(after ? 'dark' : 'light');
});

test('قائمة الموبايل: inert عند الإغلاق وتُفتح وتُغلق بـ Esc', async ({ page, isMobile }) => {
  test.skip(!isMobile, 'خاص بالموبايل');
  await page.goto('/');
  const drawer = page.locator('#kz-drawer');
  await expect(drawer).toHaveAttribute('inert', '');
  await page.locator('[data-drawer-open]').click();
  await expect(drawer).not.toHaveAttribute('inert', '');
  await page.keyboard.press('Escape');
  await expect(drawer).toHaveAttribute('inert', '');
});
