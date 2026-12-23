import { TYPES, vnd, unitPrice, day, dateTime, windowed, change, percent, select, bestOf, ticks } from './lib.js';

const $ = s => document.querySelector(s);
const form = $('#filters'), dialog = $('#detail'), tip = $('#tip');
let catalog, history, offers = [], now = Date.now();

/** Build DOM from data with text nodes only: shop titles are untrusted. */
function el(tag, props = {}, ...children) {
  const svg = ['svg', 'path', 'line', 'circle', 'rect', 'text', 'g'].includes(tag);
  const node = svg ? document.createElementNS('http://www.w3.org/2000/svg', tag) : document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith('on')) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? '' : v);
  }
  node.append(...children.flat().filter(c => c !== null && c !== undefined && c !== false));
  return node;
}
const https = url => (/^https:\/\//.test(url || '') ? url : null);

function thumb(url) {
  if (!https(url)) return null;
  const u = new URL(url);
  if (u.hostname === 'bizweb.dktcdn.net') u.pathname = `/thumb/compact${u.pathname}`;
  else u.searchParams.set('width', '160');
  return u.href;
}

function filters() {
  const f = Object.fromEntries(new FormData(form));
  return { ...f, days: Number(f.days), stock: form.stock.checked };
}

function deltaBadge(r) {
  if (!r) return el('span', { class: 'delta flat' }, 'stable');
  return el('span', { class: `delta ${r < 0 ? 'down' : 'up'}` }, `${r < 0 ? '▼' : '▲'} ${percent(r)}`);
}

function stockBadge(o) {
  const n = o.flavours.length;
  const text = o.gone ? 'Retiré du site' : !o.available ? 'Rupture'
    : n > 1 ? `En stock · ${o.inStock}/${n} goûts` : 'En stock';
  return el('span', { class: `stock ${o.available ? 'in' : 'out'}` }, text);
}

/** Step path: a price holds until the next recorded change. */
function stepPath(points, x, y) {
  return points.map((p, i) => (i ? `H${x(p.t).toFixed(1)}V${y(p.price).toFixed(1)}` : `M${x(p.t).toFixed(1)} ${y(p.price).toFixed(1)}`)).join('')
    + `H${x(now).toFixed(1)}`;
}

function sparkline(points) {
  const W = 96, H = 28, P = 4;
  const prices = points.map(p => p.price), lo = Math.min(...prices), hi = Math.max(...prices);
  const t0 = points[0].t, span = Math.max(now - t0, 1);
  const x = t => P + (t - t0) / span * (W - 2 * P);
  const y = v => (hi === lo ? H / 2 : P + (hi - v) / (hi - lo) * (H - 2 * P));
  return el('svg', { class: 'spark', viewBox: `0 0 ${W} ${H}`, 'aria-hidden': 'true' },
    el('path', { d: stepPath(points, x, y) }),
    el('circle', { cx: x(now), cy: y(prices.at(-1)), r: 3 }));
}

function renderShops() {
  $('#shops').replaceChildren(...Object.values(catalog.shops).map(s => {
    const late = s.error || !s.lastSuccess || now - Date.parse(s.lastSuccess) > 36 * 36e5;
    return el('li', { class: late ? 'late' : 'ok' }, el('strong', {}, s.name), ' ',
      s.lastSuccess ? dateTime(s.lastSuccess) : 'pas encore de données');
  }));
  const failing = Object.values(catalog.shops).filter(s => s.error);
  $('#notice').hidden = !failing.length;
  $('#notice').textContent = failing.map(s => `${s.name} n'a pas pu être lu au dernier passage (${dateTime(s.lastAttempt)}) : ${s.error}. `
    + (s.lastSuccess ? `Les prix affichés datent du ${dateTime(s.lastSuccess)}.` : 'Aucun prix disponible pour cette boutique.')).join(' ');
}

function renderBest() {
  $('#best').replaceChildren(...Object.entries(TYPES).map(([type, { label }]) => {
    const o = bestOf(offers, type);
    if (!o) return el('div', { class: 'tile' }, el('span', { class: 'tile-label' }, label), el('span', { class: 'muted' }, 'Rien en stock'));
    return el('a', { class: 'tile', href: link(o) },
      el('span', { class: 'tile-label' }, label),
      el('span', { class: 'tile-value' }, unitPrice(o)),
      el('span', { class: 'tile-name' }, o.title),
      el('span', { class: 'muted' }, [vnd(o.price), o.size, catalog.shops[o.shop].name].filter(Boolean).join(' · ')));
  }));
}

const link = o => `#${encodeURIComponent(o.id)}`;

function row(o) {
  return el('li', {}, el('a', { class: 'row', href: link(o) },
    picture(o),
    el('span', { class: 'what' },
      el('span', { class: 'name' }, o.title),
      el('span', { class: 'muted' }, [o.size, catalog.shops[o.shop].name].filter(Boolean).join(' · ')),
      stockBadge(o)),
    el('span', { class: 'trend' }, sparkline(o.points), deltaBadge(o.change)),
    el('span', { class: 'cost' },
      el('span', { class: 'price' }, vnd(o.price)),
      o.compare && el('s', { class: 'muted', 'aria-label': `prix barré ${vnd(o.compare)}` }, vnd(o.compare)),
      unitPrice(o) && el('span', { class: 'muted' }, unitPrice(o)))));
}

function picture(o) {
  const src = thumb(o.image);
  return el('span', { class: 'pic' }, src && el('img', {
    src, alt: '', width: 56, height: 56, loading: 'lazy', referrerpolicy: 'no-referrer',
    onerror: e => e.target.remove(),
  }));
}

function render() {
  const f = filters();
  for (const o of offers) {
    o.points = windowed(history[o.id] || [], f.days, now);
    o.change = change(o.points);
  }
  const shown = select(offers, f);
  $('#count').textContent = `${shown.length} format${shown.length > 1 ? 's' : ''} affiché${shown.length > 1 ? 's' : ''} sur ${offers.length}`;
  const groups = Object.entries(TYPES).map(([type, { label }]) => {
    const rows = shown.filter(o => o.type === type);
    return rows.length && el('section', {}, el('h2', {}, label, ' ', el('span', { class: 'muted' }, String(rows.length))),
      el('ul', { class: 'rows' }, rows.map(row)));
  }).filter(Boolean);
  $('#list').replaceChildren(...(groups.length ? groups
    : [el('p', { class: 'empty' }, 'Aucun produit ne correspond à ces filtres.')]));
}

function chart(o, points) {
  const W = Math.min(560, dialog.clientWidth - 40), H = 230, L = 58, R = 14, T = 14, B = 46;
  const t0 = points[0].t, span = Math.max(now - t0, 1);
  const scale = ticks(Math.min(...points.map(p => p.price)), Math.max(...points.map(p => p.price)));
  const x = t => L + (t - t0) / span * (W - L - R);
  const y = v => T + (scale.at(-1) - v) / (scale.at(-1) - scale[0]) * (H - T - B);
  const compact = v => (v >= 1e6 ? `${(v / 1e6).toLocaleString('fr-FR', { maximumFractionDigits: 2 })} M` : `${Math.round(v / 1e3)} k`);
  const step = stepPath(points, x, y);
  const cross = el('g', { class: 'cross', visibility: 'hidden' },
    el('line', { y1: T, y2: H - B }), el('circle', { r: 4.5 }));
  const svg = el('svg', {
    class: 'chart', viewBox: `0 0 ${W} ${H}`, tabindex: 0, role: 'img',
    'aria-label': `Évolution du prix, de ${vnd(points[0].price)} à ${vnd(o.price)}. Flèches gauche et droite pour lire les valeurs.`,
  },
    scale.map(v => el('g', {}, el('line', { class: 'grid', x1: L, x2: W - R, y1: y(v), y2: y(v) }),
      el('text', { x: L - 8, y: y(v) + 4, 'text-anchor': 'end' }, compact(v)))),
    el('path', { class: 'area', d: `${step}V${H - B}H${L}Z` }),
    el('path', { class: 'line', d: step }),
    el('circle', { class: 'dot', cx: x(now), cy: y(o.price), r: 4.5 }),
    // Availability strip: same time axis, one block per period.
    points.map((p, i) => {
      const a = x(p.t), b = x(points[i + 1]?.t ?? now);
      return el('rect', { class: p.stock ? 'in' : 'out', x: a, y: H - B + 8, width: Math.max(b - a - 1, 1), height: 6 });
    }),
    el('text', { x: L, y: H - 8 }, day(t0)),
    el('text', { x: W - R, y: H - 8, 'text-anchor': 'end' }, "aujourd'hui"),
    cross);

  let index = points.length - 1;
  const show = (t, i) => {
    index = i;
    const p = points[i], px = x(t), box = svg.getBoundingClientRect();
    cross.setAttribute('visibility', 'visible');
    cross.firstChild.setAttribute('x1', px); cross.firstChild.setAttribute('x2', px);
    cross.lastChild.setAttribute('cx', px); cross.lastChild.setAttribute('cy', y(p.price));
    tip.replaceChildren(el('strong', {}, vnd(p.price)), el('span', {}, day(t, true)), el('span', {}, p.stock ? 'En stock' : 'Rupture'));
    dialog.append(tip); // a modal dialog is in the top layer: the tooltip must be inside it
    tip.hidden = false;
    const left = box.left + px * box.width / W;
    tip.style.left = `${Math.max(8, Math.min(left - tip.offsetWidth / 2, innerWidth - tip.offsetWidth - 8))}px`;
    tip.style.top = `${box.top + y(p.price) * box.height / H - tip.offsetHeight - 14}px`;
  };
  const hide = () => { cross.setAttribute('visibility', 'hidden'); tip.hidden = true; };
  const at = e => {
    const box = svg.getBoundingClientRect();
    const t = Math.max(t0, Math.min(now, t0 + ((e.clientX - box.left) * W / box.width - L) / (W - L - R) * span));
    show(t, points.findLastIndex(p => p.t <= t));
  };
  svg.addEventListener('pointermove', at);
  svg.addEventListener('pointerdown', at);
  svg.addEventListener('pointerleave', hide);
  svg.addEventListener('blur', hide);
  svg.addEventListener('keydown', e => {
    const move = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (!move) return;
    e.preventDefault();
    const i = Math.max(0, Math.min(points.length - 1, index + move));
    show(points[i].t, i);
  });
  return svg;
}

function openDetail(o) {
  const points = windowed(history[o.id] || [], filters().days, now);
  const all = windowed(history[o.id] || [], 0, now);
  const prices = all.map(p => p.price);
  const stat = (label, value) => el('div', {}, el('dt', {}, label), el('dd', {}, value));
  const several = o.flavours.length > 1;
  dialog.replaceChildren(
    el('div', { class: 'd-head' }, picture(o),
      el('div', {}, el('h2', { id: 'd-title' }, o.title),
        el('p', { class: 'muted' }, [o.size, catalog.shops[o.shop].name].filter(Boolean).join(' · ')), stockBadge(o)),
      el('button', { class: 'icon-btn', type: 'button', 'aria-label': 'Fermer', onclick: close },
        el('svg', { viewBox: '0 0 24 24', 'aria-hidden': 'true' }, el('path', { d: 'M6 6l12 12M18 6L6 18' })))),
    el('dl', { class: 'stats' }, stat('Prix actuel', vnd(o.price)), unitPrice(o) && stat('Prix unitaire', unitPrice(o)),
      stat('Plus bas relevé', vnd(Math.min(...prices))), stat('Plus haut relevé', vnd(Math.max(...prices)))),
    el('h3', {}, 'Prix le plus bas disponible'),
  );
  if (!dialog.open) dialog.showModal(); // must be laid out before the chart is measured
  dialog.append(...[chart(o, points),
    el('p', { class: 'legend muted' }, el('i', { class: 'in' }), 'En stock ', el('i', { class: 'out' }), 'Rupture'),
    all.length < 2 && el('p', { class: 'muted' }, `Aucun changement depuis le début du suivi, le ${day(all[0].t, true)}.`),
    https(o.url) && el('a', { class: 'button', href: o.url, target: '_blank', rel: 'noopener noreferrer' }, `Voir sur ${catalog.shops[o.shop].name}`),
    el('h3', {}, several ? 'Stock par goût' : 'Stock'),
    el('ul', { class: 'flavours' }, o.flavours.map(v => el('li', {},
      el('span', {}, v.name || 'Format unique'), el('span', { class: 'num' }, vnd(v.price)),
      el('span', { class: `stock ${v.available ? 'in' : 'out'}` },
        !v.available ? 'Rupture' : v.qty > 0 ? `${v.qty} en stock` : 'En stock')))),
    el('h3', {}, 'Historique des changements'),
    el('table', {}, el('thead', {}, el('tr', {}, ['Date', 'Prix', 'Stock'].map(h => el('th', { scope: 'col' }, h)))),
      el('tbody', {}, all.toReversed().map(p => el('tr', {}, el('td', {}, day(p.t, true)), el('td', { class: 'num' }, vnd(p.price)),
        el('td', {}, !p.stock ? 'Rupture' : several ? `${p.stock} goût${p.stock > 1 ? 's' : ''}` : 'En stock')))))].filter(Boolean));
  dialog.scrollTop = 0;
}

// The open product lives in the URL, so Android's back button closes the panel.
function close() { if (window.history.state?.inApp) window.history.back(); else { location.hash = ''; } }
function route() {
  let id = '';
  try { id = decodeURIComponent(location.hash.slice(1)); } catch { /* malformed link */ }
  const o = offers.find(x => x.id === id);
  tip.hidden = true;
  if (o) openDetail(o); else if (dialog.open) dialog.close();
}

document.addEventListener('click', e => {
  const a = e.target.closest('a[href^="#"]');
  if (!a || a.classList.contains('skip')) return;
  e.preventDefault();
  window.history.pushState({ inApp: true }, '', a.getAttribute('href'));
  route();
});
addEventListener('popstate', route);
addEventListener('hashchange', route);
dialog.addEventListener('cancel', e => { e.preventDefault(); close(); });
dialog.addEventListener('click', e => { if (e.target === dialog) close(); });
form.addEventListener('input', render);
form.addEventListener('submit', e => e.preventDefault());
$('#theme').addEventListener('click', () => {
  const root = document.documentElement;
  const dark = root.dataset.theme ? root.dataset.theme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
  root.dataset.theme = dark ? 'light' : 'dark';
  try { localStorage.setItem('theme', root.dataset.theme); } catch { /* not saved, still applied */ }
});

async function start() {
  const get = async f => {
    const r = await fetch(`data/${f}.json`, { cache: 'no-cache' });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return r.json();
  };
  try {
    [catalog, history] = await Promise.all([get('catalog'), get('history')]);
  } catch (error) {
    $('#notice').hidden = false;
    $('#notice').textContent = `Impossible de charger les prix (${error.message}). Vérifie ta connexion puis recharge la page.`;
    return;
  }
  now = Date.now();
  offers = catalog.offers.filter(o => history[o.id]?.length);
  form.shop.append(...Object.entries(catalog.shops).map(([id, s]) => el('option', { value: id }, s.name)));
  renderShops(); renderBest(); render(); route();
}
start();
if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => { /* offline mode is optional */ });
