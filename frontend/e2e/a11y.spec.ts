import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';

// فحص إتاحة WCAG 2.1 AA على صفحات مفتاحية: لا مخالفات خطيرة (serious/critical)
const PAGES = ['/', '/courses/', '/articles/', '/grants/', '/books/', '/search/?q=تجربة', '/login/', '/register/', '/about/', '/contact/', '/no-such-page/'];

for (const path of PAGES) {
  test(`a11y ${path}`, async ({ page }) => {
    await page.goto(path, { waitUntil: 'load' });
    await page.waitForTimeout(1500);
    // مشهد WebGL خلفية زخرفية: نستثني الـ canvas من فحص التباين
    const results = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).exclude('#kz-stage').analyze();
    const serious = results.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical');
    expect(serious.map((v) => `${v.id}: ${v.nodes.length} عنصر — ${v.help}`)).toEqual([]);
  });
}
