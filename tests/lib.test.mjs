// No test framework: runs with `node tests/lib.test.mjs` and in a browser alike.
import { windowed, change, select, bestOf, ticks, unitPrice, percent } from '../site/lib.js';

const eq = (got, want, name) => {
  if (JSON.stringify(got) !== JSON.stringify(want)) throw new Error(`${name}: ${JSON.stringify(got)} != ${JSON.stringify(want)}`);
};
const now = Date.parse('2026-06-30T00:00Z');
const series = [['2026-01-01T00:00Z', 200, null, 1], ['2026-06-20T00:00Z', 150, null, 2], ['2026-06-28T00:00Z', 180, null, 0]];

eq(windowed(series, 0, now).length, 3, 'everything');
eq(windowed(series, 30, now).map(p => p.price), [200, 150, 180], 'price before the window is carried in');
eq(windowed(series, 30, now)[0].t, now - 30 * 864e5, 'carried point starts at the window edge');
eq(windowed(series, 7, now).map(p => p.price), [150, 180], 'short window');
eq(windowed([['2026-06-29T00:00Z', 5, null, 1]], 30, now).length, 1, 'tracked for less than the window');
eq(windowed([], 30, now), [], 'no history');
eq(change(windowed(series, 7, now)).toFixed(2), '0.20', 'change');
eq(change(windowed(series, 1, now)), 0, 'no change in window');
eq(percent(-0.004), '−0,4 %', 'tiny change is not shown as 0');
eq(percent(0.126), '+13 %', 'percent');

const o = (title, type, price, kind, value, available = true, shop = 'a') =>
  ({ title, type, price, brand: '', size: '', shop, available, change: 0, pack: { kind, value }, unitPrice: price / value });
const offers = [o('Zeta', 'creatine', 300, 'serv', 30), o('Créatine Éco', 'creatine', 500, 'kg', 1), o('Alpha', 'creatine', 300, 'kg', 0.5),
  o('Rupture', 'creatine', 1, 'kg', 1, false), o('Mag', 'glycinate', 90, 'caps', 90, true, 'b')];
const titles = f => select(offers, { sort: 'unit', ...f }).map(x => x.title);
eq(titles({ stock: true, type: 'creatine' }), ['Créatine Éco', 'Alpha', 'Zeta'], 'unit kinds are not mixed');
eq(titles({ q: 'creatine eco' }), ['Créatine Éco'], 'search ignores accents');
eq(titles({ shop: 'b' }), ['Mag'], 'shop filter');
eq(bestOf(offers, 'creatine').title, 'Créatine Éco', 'best ignores out of stock and other units');
eq(bestOf(offers, 'isolate'), undefined, 'no best');
eq(unitPrice(offers[4]).replace(/\s/g, ' '), '0 ₫/gélule', 'capsule prices round to 10');
for (const [a, b] of [[100, 100], [1650000, 1720000], [4770000, 4790000], [299000, 750000]]) {
  const t = ticks(a, b);
  if (!(t[0] <= a && t.at(-1) >= b && t.length >= 2 && t.length <= 7 && t.at(-1) - t[0] >= 0.15 * b)) throw new Error(`ticks ${a} ${b}: ${t}`);
}
console.log('lib.js : OK');
