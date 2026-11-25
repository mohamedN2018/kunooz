// يبني الواجهة (vite build) بقفل بسيط حتى لا يتصادم أكثر من مبنى معاً (يكتب static/dist)
// الاستخدام: npm run build:lock   (يُستخدم أثناء التطوير المتوازي؛ CI/Docker يستخدمان npm run build)
import { mkdirSync, rmSync, statSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), '..');
const lock = path.join(root, '.build.lock');
const sleep = (ms) => Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);

for (let i = 0; i < 240; i++) {                       // حتى ~2 دقيقة انتظار
  try { mkdirSync(lock); break; } catch {
    try { if (Date.now() - statSync(lock).mtimeMs > 60_000) rmSync(lock, { recursive: true }); } catch { /* */ }   // قفل عالق
    sleep(500);
  }
}
let code = 1;
try {
  const r = spawnSync('npx', ['vite', 'build'], { cwd: root, stdio: 'inherit', shell: true });
  code = r.status ?? 1;
} finally { rmSync(lock, { recursive: true, force: true }); }
process.exit(code);
