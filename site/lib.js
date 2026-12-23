// Pure helpers. A history point is [isoDate, price, listPrice, flavoursInStock],
// written only when something changed, so each value holds until the next point.
export const TYPES = {
  hydrolyzed: { label: 'Whey hydrolysée', unit: 'kg' },
  isolate: { label: 'Whey isolate', unit: 'kg' },
  creatine: { label: 'Créatine', unit: 'kg' },
  glycinate: { label: 'Glycinate de magnésium', unit: 'caps' },
};
const UNIT = { kg: 'kg', caps: 'gélule', serv: 'dose' };
const DAY = 864e5;

const int = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 });
export const vnd = n => `${int.format(n)} ₫`;
export const unitPrice = o => {
  if (!o.unitPrice) return null;
  const step = o.pack.kind === 'kg' ? 1000 : 10;
  return `${vnd(Math.round(o.unitPrice / step) * step)}/${UNIT[o.pack.kind]}`;
};
export const day = (t, withYear) => new Date(t).toLocaleDateString('fr-FR',
  { day: 'numeric', month: 'short', ...(withYear && { year: 'numeric' }) });
export const dateTime = t => new Date(t).toLocaleString('fr-FR',
  { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });

/** Points covering [now - days, now]; the first is carried over from before the window. */
export function windowed(series, days, now) {
  const pts = series.map(([t, price, list, stock]) => ({ t: Date.parse(t), price, list, stock }));
  if (!pts.length) return [];
  const start = days ? now - days * DAY : -Infinity;
  const before = pts.filter(p => p.t <= start).at(-1);
  const inside = pts.filter(p => p.t > start);
  return before ? [{ ...before, t: start }, ...inside] : inside;
}

/** Relative price change over the window; 0 when unchanged. */
export function change(points) {
  if (points.length < 2) return 0;
  return points.at(-1).price / points[0].price - 1;
}

export const percent = r => {
  const p = Math.abs(r) * 100;
  return `${r < 0 ? '−' : '+'}${p.toLocaleString('fr-FR', { maximumFractionDigits: p < 1 ? 1 : 0 })} %`;
};

const fold = s => s.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();

export function select(offers, f) {
  const words = fold(f.q || '').split(/\s+/).filter(Boolean);
  const kinds = ['kg', 'caps', 'serv'];
  const kind = o => (o.pack ? kinds.indexOf(o.pack.kind) : 9);
  const by = {
    // Prices per kg, per capsule and per serving are not comparable: keep them apart.
    unit: (a, b) => kind(a) - kind(b) || a.unitPrice - b.unitPrice,
    price: (a, b) => a.price - b.price,
    drop: (a, b) => a.change - b.change,
    name: (a, b) => a.title.localeCompare(b.title),
  }[f.sort];
  return offers.filter(o =>
    (!f.type || o.type === f.type) && (!f.shop || o.shop === f.shop) && (!f.stock || o.available) &&
    words.every(w => fold(`${o.brand} ${o.title} ${o.size}`).includes(w)))
    .sort((a, b) => by(a, b) || a.title.localeCompare(b.title) || a.price - b.price);
}

export function bestOf(offers, type) {
  return offers.filter(o => o.type === type && o.available && o.pack?.kind === TYPES[type].unit)
    .sort((a, b) => a.unitPrice - b.unitPrice)[0];
}

/** Round axis ticks that enclose [min, max], never so tight that a 1 % move looks like a cliff. */
export function ticks(min, max) {
  const pad = (0.15 * max - (max - min)) / 2;
  if (pad > 0) { min -= pad; max += pad; }
  const raw = (max - min) / 3;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map(m => m * mag).find(s => s >= raw);
  const out = [];
  for (let v = Math.floor(min / step) * step; ; v += step) { out.push(v); if (v >= max) return out; }
}
