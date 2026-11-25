// لوحات التحليلات: الرسوم والخريطة مكتبات ثقيلة تُحمَّل كسولاً فقط عند وجود عناصرها (Chart.js و Leaflet من npm لا CDN)
import { $, $$ } from '@/ui/dom';

/** ألوان الرسوم من tokens الموقع (تتبع الثيم) */
export function cssVar(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

async function initCharts(): Promise<void> {
  const canvases = $$<HTMLCanvasElement>('canvas[data-chart]');
  if (!canvases.length) return;
  const { Chart, registerables } = await import('chart.js');
  Chart.register(...registerables);
  Chart.defaults.font.family = '"Cairo Variable", sans-serif';
  canvases.forEach((cv) => {
    const src = document.getElementById(cv.dataset.chart || '');
    if (!src?.textContent) return;
    const cfg = JSON.parse(src.textContent);
    Chart.defaults.color = cssVar('--kz-muted');
    new Chart(cv, cfg);
  });
}

async function initMap(): Promise<void> {
  const el = $<HTMLElement>('[data-map]');
  const src = document.getElementById(el?.dataset.map || '');
  if (!el || !src?.textContent) return;
  const L = (await import('leaflet')).default;
  await import('leaflet/dist/leaflet.css');
  const points = JSON.parse(src.textContent) as { name: string; lat: number; lng: number; visits: number }[];
  const map = L.map(el, { worldCopyJump: true }).setView([25, 20], 2);
  L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', { attribution: '© OpenStreetMap', maxZoom: 6 }).addTo(map);
  points.forEach((p) => L.circleMarker([p.lat, p.lng], { radius: Math.min(22, 5 + Math.sqrt(p.visits)), color: cssVar('--kz-brand') }).addTo(map).bindTooltip(`${p.name}: ${p.visits}`));
}

if ($('canvas[data-chart], [data-map]')) { void initCharts(); void initMap(); }
