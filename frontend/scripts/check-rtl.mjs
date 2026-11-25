// يمنع الخصائص الفيزيائية (ml-/mr-/pl-/pr-/left-/right-/text-left/text-right/space-x/border-l|r/rounded-l|r) في القوالب:
// الموقع RTL ونستخدم الخصائص المنطقية فقط (ms-/me-/ps-/pe-/start-/end-/text-start/text-end/border-s|e/rounded-s|e).
// استثناء سطر: أضف data-allow-physical على العنصر. استثناء ملفات: القائمة EXEMPT.
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..', 'templates');
const EXEMPT = [/emails[\\/]/, /errors[\\/]500\.html$/, /errors[\\/]maintenance\.html$/];
const BAD = /(?<![\w:-])(?:-?(?:ml|mr|pl|pr)-(?:\d|\[|px|auto)|-?(?:left|right)-(?:\d|\[|px|auto|full|1\/2)|text-(?:left|right)\b|space-x-\d|border-[lr](?:-\d|\b)|rounded-[lr](?:-\w+)?\b)/;

function* walk(dir) {
  for (const n of readdirSync(dir)) {
    const p = path.join(dir, n);
    if (statSync(p).isDirectory()) yield* walk(p); else if (p.endsWith('.html')) yield p;
  }
}

let bad = 0;
for (const file of walk(root)) {
  if (EXEMPT.some((r) => r.test(file))) continue;
  readFileSync(file, 'utf8').split('\n').forEach((line, i) => {
    if (line.includes('data-allow-physical')) return;
    const classAttr = line.match(/class="([^"]*)"/g);
    if (!classAttr) return;
    for (const c of classAttr) {
      const m = c.match(BAD);
      if (m) { bad++; console.log(`${path.relative(root, file)}:${i + 1}  ${m[0]}`); break; }
    }
  });
}
console.log(bad ? `\n${bad} مخالفة RTL (استخدم خصائص منطقية)` : 'RTL: لا مخالفات');
process.exit(bad ? 1 : 0);
