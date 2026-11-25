import { defineConfig } from '@playwright/test';

// تشغيل محلي:  1) شغّل Django (مثلاً على 8000)   2) cd frontend && E2E_BASE_URL=http://127.0.0.1:8000 npm run e2e
// يستخدم Chrome المثبت (channel: chrome) بـ WebGL عبر swiftshader.
const launch = { channel: 'chrome', args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist', '--enable-webgl'] };

export default defineConfig({
  testDir: './e2e',
  timeout: 60_000,
  fullyParallel: true,
  retries: 0,
  reporter: [['list']],
  use: { baseURL: process.env.E2E_BASE_URL ?? 'http://127.0.0.1:8000', launchOptions: launch, trace: 'off' },
  projects: [
    { name: 'desktop', use: { viewport: { width: 1440, height: 900 }, colorScheme: 'dark' }, testIgnore: /(nojs|motion).spec/ },
    { name: 'desktop-light', use: { viewport: { width: 1440, height: 900 }, colorScheme: 'light' }, testIgnore: /(nojs|motion).spec/ },
    { name: 'mobile', use: { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, colorScheme: 'dark' }, testIgnore: /(nojs|motion).spec/ },
    { name: 'no-js', use: { viewport: { width: 1280, height: 800 }, javaScriptEnabled: false }, testMatch: /nojs\.spec\.ts/ },
    { name: 'reduced-motion', use: { viewport: { width: 1280, height: 800 }, reducedMotion: 'reduce' }, testMatch: /motion\.spec\.ts/ },
  ],
});
