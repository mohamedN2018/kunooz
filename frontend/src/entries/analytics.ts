// لوحات التحليلات: الرسم الخطي اليدوي، تحديث المتصلين، ومكتبات ثقيلة (Chart.js / Leaflet من npm لا CDN) تُحمَّل كسولاً
// فقط عند وجود عناصرها. الألوان دائماً من CSS variables (تتبع الثيم) عبر cssVar().
import { $, $$ } from '@/ui/dom';
import { initFlowChart } from '@/ui/flow-chart';
import { initLiveVisitors } from '@/ui/live-visitors';
import { initSideScroll } from '@/ui/side-scroll';

/** ألوان الرسوم من tokens الموقع (تتبع الثيم) */
export function cssVar(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

/** عقد البيانات (json_script): <canvas data-chart="id"> + <script id="id" type="application/json"> */
interface ChartSpec {
  type: 'line' | 'bar';
  labels: string[];
  datasets: { label: string; data: number[]; color: string; fill?: boolean }[];
}

async function initCharts(): Promise<void> {
  const canvases = $$<HTMLCanvasElement>('canvas[data-chart]');
  if (!canvases.length) return;
  const { Chart, registerables } = await import('chart.js');
  Chart.register(...registerables);
  Chart.defaults.font.family = '"Cairo Variable", sans-serif';
  const charts: InstanceType<typeof Chart>[] = [];

  const build = (): void => {
    charts.splice(0).forEach((c) => c.destroy());
    const muted = cssVar('--kz-muted'), grid = cssVar('--kz-line');
    Chart.defaults.color = muted;
    canvases.forEach((cv) => {
      const src = document.getElementById(cv.dataset.chart || '');
      if (!src?.textContent) return;
      const spec = JSON.parse(src.textContent) as ChartSpec;
      charts.push(new Chart(cv, {
        type: spec.type,
        data: {
          labels: spec.labels,
          datasets: spec.datasets.map((d) => {
            const color = cssVar(d.color);
            return { label: d.label, data: d.data, borderColor: color, backgroundColor: spec.type === 'bar' ? color : `color-mix(in srgb, ${color} 18%, transparent)`, fill: !!d.fill, tension: 0.3, borderWidth: 2, pointRadius: spec.labels.length > 40 ? 0 : 3, borderRadius: 4 };
          }),
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          interaction: { mode: 'index', intersect: false },
          plugins: { legend: { rtl: true, textDirection: 'rtl', labels: { boxWidth: 14, boxHeight: 3, padding: 16 } }, tooltip: { rtl: true, textDirection: 'rtl' } },
          scales: {
            x: { grid: { display: false }, ticks: { maxRotation: 0, autoSkip: true } },
            y: { beginAtZero: true, grid: { color: grid }, ticks: { precision: 0 } },
          },
        },
      }));
    });
  };
  build();
  new MutationObserver(build).observe(document.documentElement, { attributes: true, attributeFilter: ['class'] });
}

interface MapPoint { name: string; lat: number; lng: number; visits: number }

async function initMap(): Promise<void> {
  const el = $<HTMLElement>('[data-map]');
  const src = document.getElementById(el?.dataset.map || '');
  if (!el || !src?.textContent) return;
  const points = JSON.parse(src.textContent) as MapPoint[];
  if (!points.length) return;
  const L = (await import('leaflet')).default;
  await import('leaflet/dist/leaflet.css');
  const map = L.map(el, { worldCopyJump: true, scrollWheelZoom: false }).setView([25, 20], 2);
  L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', { attribution: '© OpenStreetMap', maxZoom: 6 }).addTo(map);
  const color = cssVar('--kz-brand');
  const group = L.featureGroup(points.map((p) =>
    L.circleMarker([p.lat, p.lng], { radius: Math.min(22, 6 + Math.sqrt(p.visits)), color, weight: 2, fillColor: color, fillOpacity: 0.35 }).bindTooltip(() => { const el = document.createElement('span'); el.textContent = `${p.name}: ${p.visits}`; return el; })));
  group.addTo(map);
  if (points.length > 1) map.fitBounds(group.getBounds().pad(0.4), { maxZoom: 4 });
  else map.setView([points[0].lat, points[0].lng], 4);
}

initSideScroll();
initFlowChart();
initLiveVisitors();
if ($('canvas[data-chart]')) void initCharts();
if ($('[data-map]')) void initMap();
