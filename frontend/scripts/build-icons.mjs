// يبني static/img/icons.svg (sprite) من Lucide + أيقونات البراندات من simple-icons.
// الاستخدام في القوالب: {% icon "name" %}. أضف الاسم هنا ثم: npm run icons
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import * as si from 'simple-icons';

const root = path.dirname(fileURLToPath(import.meta.url));
const lucideDir = path.join(root, '..', 'node_modules', 'lucide-static', 'icons');
const out = path.join(root, '..', '..', 'static', 'img', 'icons.svg');

// اسمنا → اسم Lucide (أو نفس الاسم إن تطابق)
const LUCIDE = {
  home: 'house', courses: 'video', articles: 'newspaper', grants: 'award', books: 'library',
  search: 'search', menu: 'menu', close: 'x', sun: 'sun', moon: 'moon',
  user: 'user', 'user-plus': 'user-plus', login: 'log-in', logout: 'log-out', settings: 'settings',
  dashboard: 'layout-dashboard', chart: 'chart-column', trending: 'trending-up', eye: 'eye', 'eye-off': 'eye-off',
  message: 'message-circle', 'message-plus': 'message-square-plus', clock: 'clock', calendar: 'calendar-days',
  folder: 'folder', tag: 'tag', tags: 'tags', link: 'link', external: 'external-link', share: 'share-2',
  copy: 'copy', check: 'check', 'check-circle': 'circle-check', alert: 'triangle-alert', info: 'info',
  'x-circle': 'circle-x', trash: 'trash-2', edit: 'pencil', plus: 'plus', minus: 'minus',
  'chevron-down': 'chevron-down', 'chevron-up': 'chevron-up', 'chevron-left': 'chevron-left', 'chevron-right': 'chevron-right',
  'arrow-left': 'arrow-left', 'arrow-right': 'arrow-right', 'arrow-up': 'arrow-up', 'arrow-down': 'arrow-down',
  download: 'download', upload: 'upload', image: 'image', file: 'file-text', bookmark: 'bookmark', heart: 'heart', star: 'star',
  filter: 'list-filter', sliders: 'sliders-horizontal', mail: 'mail', phone: 'phone', globe: 'globe',
  shield: 'shield-check', lock: 'lock', unlock: 'lock-open', key: 'key-round', users: 'users', 'user-cog': 'user-cog',
  bell: 'bell', refresh: 'refresh-cw', play: 'circle-play', pause: 'pause', sparkles: 'sparkles', zap: 'zap',
  pin: 'map-pin', flag: 'flag', history: 'history', save: 'save', send: 'send', undo: 'rotate-ccw',
  terminal: 'terminal', activity: 'activity', server: 'server', database: 'database', monitor: 'monitor',
  mobile: 'smartphone', laptop: 'laptop', tablet: 'tablet', radio: 'radio', map: 'map', list: 'list', grid: 'layout-grid',
  scroll: 'scroll-text', help: 'circle-help', badge: 'badge-check', megaphone: 'megaphone', handshake: 'handshake',
  camera: 'camera', pen: 'pen-line', ban: 'ban', archive: 'archive', lightbulb: 'lightbulb', compass: 'compass',
  book: 'book', 'book-open': 'book-open', graduation: 'graduation-cap', 'file-text': 'file-text', 'file-check': 'file-check',
  inbox: 'inbox', 'log-in': 'log-in', 'log-out': 'log-out', hourglass: 'hourglass', timer: 'timer', rocket: 'rocket',
  target: 'target', gift: 'gift', coins: 'coins', 'wallet': 'wallet', 'at': 'at-sign', 'quote': 'quote', 'list-checks': 'list-checks',
  'panel': 'panel-right-open', 'motion': 'wand-sparkles', 'no-motion': 'circle-slash', 'cookie': 'cookie', 'bug': 'bug',
  'cloud': 'cloud', 'cpu': 'cpu', 'hard-drive': 'hard-drive', 'wifi': 'wifi', 'logs': 'logs', 'receipt': 'receipt-text',
  'external-link': 'external-link', 'more': 'ellipsis', 'more-v': 'ellipsis-vertical', 'rss': 'rss', 'printer': 'printer',
  'layers': 'layers', 'shapes': 'shapes', 'palette': 'palette', 'type': 'type', 'languages': 'languages', 'text': 'align-right',
};

// أيقونات البراندات (simple-icons: مسار واحد viewBox 0 0 24 24، تعبئة لا حد)
const BRANDS = { facebook: 'siFacebook', instagram: 'siInstagram', youtube: 'siYoutube', x: 'siX', whatsapp: 'siWhatsapp', telegram: 'siTelegram' };

const symbols = [];
const missing = [];

for (const [name, lname] of Object.entries(LUCIDE)) {
  let svg;
  try { svg = readFileSync(path.join(lucideDir, `${lname}.svg`), 'utf8'); } catch { missing.push(`${name} -> ${lname}`); continue; }
  const inner = svg.replace(/^[\s\S]*?<svg[^>]*>/, '').replace(/<\/svg>\s*$/, '').replace(/<!--[\s\S]*?-->/g, '').trim();
  symbols.push(`<symbol id="${name}" viewBox="0 0 24 24">${inner}</symbol>`);
}
for (const [name, key] of Object.entries(BRANDS)) {
  const icon = si[key];
  if (!icon) { missing.push(`brand ${name} -> ${key}`); continue; }
  // class="kz-fill" يلغي stroke (الأيقونة تعبئة)
  symbols.push(`<symbol id="${name}" viewBox="0 0 24 24"><path class="kz-fill" fill="currentColor" stroke="none" d="${icon.path}"/></symbol>`);
}

if (missing.length) { console.error('أيقونات غير موجودة:\n' + missing.join('\n')); process.exit(1); }
mkdirSync(path.dirname(out), { recursive: true });
writeFileSync(out, `<svg xmlns="http://www.w3.org/2000/svg" style="display:none">\n${symbols.join('\n')}\n</svg>\n`);
console.log(`icons.svg: ${symbols.length} أيقونة، ${(readFileSync(out).length / 1024).toFixed(1)}KB`);
