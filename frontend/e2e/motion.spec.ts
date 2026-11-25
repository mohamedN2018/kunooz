import { expect, test } from '@playwright/test';

// prefers-reduced-motion: لا مسرح ثلاثي الأبعاد، والمحتوى ظاهر فوراً بلا انتقالات
test('reduced-motion: لا canvas والمحتوى ظاهر', async ({ page }) => {
  await page.goto('/');
  await page.waitForTimeout(2500);
  expect(await page.locator('#kz-stage canvas').count()).toBe(0);
  const hidden = await page.evaluate(() => Array.from(document.querySelectorAll('[data-reveal]')).filter((el) => parseFloat(getComputedStyle(el).opacity) < 0.9).length);
  expect(hidden).toBe(0);
});

test('زر إيقاف الحركة يوقف المسرح ويُحفظ', async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, reducedMotion: 'no-preference' });
  const page = await ctx.newPage();
  await page.goto('/');
  await page.waitForTimeout(3500);
  expect(await page.locator('#kz-stage canvas').count()).toBe(1);
  await page.locator('[data-motion-toggle]').first().click();
  await expect(page.locator('html')).toHaveClass(/no-motion/);
  expect(await page.locator('#kz-stage canvas').count()).toBe(0);
  await page.reload();
  await expect(page.locator('html')).toHaveClass(/no-motion/);
  await ctx.close();
});
