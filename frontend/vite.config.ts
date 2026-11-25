import { defineConfig } from 'vite';
import tailwindcss from '@tailwindcss/vite';
import { fileURLToPath, URL } from 'node:url';

// الناتج في static/dist (يخدمه WhiteNoise) + manifest يقرأه وسم القالب {% vite_asset %}.
// أثناء التطوير: npm run dev ثم VITE_DEV=True في Django (HMR).
export default defineConfig({
  root: fileURLToPath(new URL('./src', import.meta.url)),
  base: '/static/dist/',
  plugins: [tailwindcss()],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  server: { host: '127.0.0.1', port: 5173, strictPort: true, cors: true, origin: 'http://127.0.0.1:5173' },
  build: {
    outDir: fileURLToPath(new URL('../static/dist', import.meta.url)),
    emptyOutDir: true,
    manifest: 'manifest.json',
    target: 'es2022',
    cssCodeSplit: true,
    sourcemap: false,
    chunkSizeWarningLimit: 700,
    rollupOptions: {
      input: {
        base: fileURLToPath(new URL('./src/entries/base.ts', import.meta.url)),
        home: fileURLToPath(new URL('./src/entries/home.ts', import.meta.url)),
        section: fileURLToPath(new URL('./src/entries/section.ts', import.meta.url)),
        post: fileURLToPath(new URL('./src/entries/post.ts', import.meta.url)),
        auth: fileURLToPath(new URL('./src/entries/auth.ts', import.meta.url)),
        app: fileURLToPath(new URL('./src/entries/app.ts', import.meta.url)),
        editor: fileURLToPath(new URL('./src/entries/editor.ts', import.meta.url)),
        analytics: fileURLToPath(new URL('./src/entries/analytics.ts', import.meta.url)),
      },
    },
  },
});
