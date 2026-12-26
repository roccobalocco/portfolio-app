// Parts of a whole drawn without a chart library: pie, blocks (treemap) and table. The caller gives the parts from the largest.
import {esc, eur, pct} from './format';
import {t} from './lang';
export interface Part { label: string; value: number; weight: number }
type Weighted = Pick<Part, 'weight'>;
const sum = (v: number[]) => v.reduce((a, b) => a + b, 0);

/** The first `n` parts; the others become a single one. */
export function top(parts: Part[], n: number): Part[] {
  if (parts.length <= n) return parts;
  const more = parts.slice(n - 1);
  return [...parts.slice(0, n - 1), {label: t('Altri ({0})', more.length), value: sum(more.map(x => x.value)), weight: sum(more.map(x => x.weight))}];
}
/** Outline of the slice between two angles (0 is at the top); a full circle needs two arcs. */
export function wedge(c: number, r: number, a: number, b: number) {
  const xy = (t: number) => `${(c + r * Math.sin(t)).toFixed(2)} ${(c - r * Math.cos(t)).toFixed(2)}`;
  return b - a > 6.283 ? `M${xy(0)}A${r} ${r} 0 1 1 ${xy(Math.PI)}A${r} ${r} 0 1 1 ${xy(0)}z` : `M${c} ${c}L${xy(a)}A${r} ${r} 0 ${b - a > Math.PI ? 1 : 0} 1 ${xy(b)}z`;
}
/** Slices with their percentage outside. `cls` gives the class of a slice. */
export function slices(parts: Weighted[], cls: (i: number) => string) {
  const all = sum(parts.map(x => x.weight)); let at = 0;
  return parts.map((x, i) => {
    const a = at, b = at += x.weight / all * 2 * Math.PI, mid = (a + b) / 2;
    return `<path class="${cls(i)}" d="${wedge(100, 76, a, b)}"/>${b - a < .25 ? '' : `<text x="${(100 + 88 * Math.sin(mid)).toFixed(1)}" y="${(104 - 88 * Math.cos(mid)).toFixed(1)}">${pct(x.weight, 0, false)}</text>`}`;
  }).join('');
}
export function pie(parts: Part[]) {
  const list = top(parts, 6), other = (i: number) => parts.length > 6 && i === 5 ? 'c-other' : 'c' + (i + 1);
  return `<div class="pie"><svg viewBox="-8 0 216 200" aria-hidden="true">${slices(list, other)}</svg><ul>${list.map((x, i) =>
    `<li title="${esc(eur(x.value))}"><i class="${other(i)}"></i><span>${esc(x.label)}</span><b class="num">${pct(x.weight, 1, false)}</b></li>`).join('')}</ul></div>`;
}

export interface Tile { x: number; y: number; w: number; h: number }
/** Squarified treemap: areas as the weights, shapes as near to squares as possible. */
export function tiles(v: number[], w: number, h: number): Tile[] {
  const out: Tile[] = [], k = w * h / sum(v); let x = 0, y = 0, i = 0;
  while (i < v.length) {
    const side = Math.min(w, h), worst = (n: number) => { const row = v.slice(i, i + n).map(a => a * k), s = sum(row); return Math.max(side * side * Math.max(...row) / (s * s), s * s / (side * side * Math.min(...row))) };
    let n = 1; while (i + n < v.length && worst(n + 1) <= worst(n)) n++;
    const row = v.slice(i, i + n).map(a => a * k), thick = sum(row) / side, tall = w >= h; let at = 0;
    for (const a of row) { const len = a / thick; out.push(tall ? {x, y: y + at, w: thick, h: len} : {x: x + at, y, w: len, h: thick}); at += len }
    if (tall) { x += thick; w -= thick } else { y += thick; h -= thick }
    i += n;
  }
  return out;
}
/** Room for the name (it may take more lines) and `lines` rows of numbers, so no text is cut. */
export function fits(t: Tile, label: string, lines = 1) {
  const row = Math.floor((t.w - 16) / 6.7); if (row < 5 || Math.max(...label.split(/[\s-]/).map(s => s.length)) > row) return false;
  let rows = 1, used = 0;
  for (const s of label.split(' ')) { if (used && used + 1 + s.length > row) { rows++; used = s.length } else used += (used ? 1 : 0) + s.length }
  return (rows + lines) * 17 + 14 <= t.h;
}
// shortcut: measured once at every drawing; if the window changes a lot, a name can be cut until the next one
export const place = (t: Tile, w: number, h: number) => `left:${(t.x / w * 100).toFixed(3)}%;top:${(t.y / h * 100).toFixed(3)}%;width:${(t.w / w * 100).toFixed(3)}%;height:${(t.h / h * 100).toFixed(3)}%`;
export const widthOf = (el: HTMLElement) => el.clientWidth || Math.min(innerWidth - 48, 600); // a hidden page has no width
export function blocks(el: HTMLElement, parts: Part[], d = 1) {
  const H = 280; // as in style.css
  const w = widthOf(el), at = tiles(parts.map(x => x.weight), w, H), small = parts.filter((x, i) => !fits(at[i]!, x.label));
  return `<div class="blocks">${parts.map((x, i) => { const says = `${x.label}: ${pct(x.weight, d, false)}`;
    return `<div style="${place(at[i]!, w, H)}" title="${esc(`${says} · ${eur(x.value)}`)}">${small.includes(x) ? '' : `<span>${esc(x.label)}</span><b>${pct(x.weight, d, false)}</b>`}</div>` }).join('')}</div>
    ${small.length ? `<p class="note">${t('Troppo piccoli per il nome: {0}', small.map(x => `${esc(x.label)} ${pct(x.weight, d, false)}`).join(' · '))}</p>` : ''}`;
}
export const table = (parts: Part[], head: string) => `<table><thead><tr><th>${esc(head)}</th><th class="num">${t('Peso')}</th><th class="num">${t('Valore')}</th></tr></thead><tbody>${parts.map(x =>
  `<tr><td>${esc(x.label)}</td><td class="num"><b>${pct(x.weight, 1, false)}</b></td><td class="num">${eur(x.value)}</td></tr>`).join('')}</tbody></table>`;
