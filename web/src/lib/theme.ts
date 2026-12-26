import {label} from './lang';
import {S} from './state';
// resolved theme colours (CSS light-dark() → rgb) for Plotly
function cssColor(v: string) {
  const el = document.createElement('span'); el.style.color = `var(${v})`; el.style.display = 'none';
  document.body.appendChild(el); const c = getComputedStyle(el).color; el.remove(); return c;
}
const NAMES = {ink: '--ink', muted: '--muted', line: '--line', panel: '--panel', pos: '--pos', neg: '--neg', other: '--other', dneg: '--div-neg', dmid: '--div-mid', dpos: '--div-pos'};
export const C = {s: [] as string[]} as Record<keyof typeof NAMES, string> & {s: string[]};
export function readColors() {
  for (const k in NAMES) C[k as keyof typeof NAMES] = cssColor(NAMES[k as keyof typeof NAMES]);
  C.s = [1, 2, 3, 4, 5, 6, 7, 8].map(i => cssColor('--s' + i));
}
export const series = (i: number) => C.s[i] ?? C.other;
export const soft = (c: string) => { const g = document.createElement('canvas').getContext('2d')!; g.fillStyle = c; g.fillRect(0, 0, 1, 1); return `rgba(${[...g.getImageData(0, 0, 1, 1).data].slice(0, 3)},.15)` }; // any CSS colour, transparent
// colour follows the entity: Attuale = 1, Laboratorio = 2, benchmark i = 3+i, custom = grey
export const CUR = 'Attuale', CUR_EQ = 'Attuale senza obbligazioni', LAB = 'Laboratorio'; // `shown` translates them
export const DASH = ['solid', 'dash', 'dot', 'dashdot', 'longdash', 'longdashdot'], FILL = ['', '/', '.', 'x', '-', '+'], SVG_DASH = ['', '5 3', '2 2', '5 2 1 2', '8 2', '8 2 2 2'];
// hue = family (mine, desired, benchmarks), line style = variant inside the family
export const variant = (name: string) => name === CUR_EQ ? 1 : Math.max(0, S.strats.findIndex(s => s.name === name));
export function colorFor(name: string) {
  if (name === CUR || name === CUR_EQ) return series(0);
  if (name === LAB || S.strats.some(s => s.name === name)) return series(1);
  const i = S.bench.findIndex(b => b.name === name);
  return i >= 0 && i < 6 ? series(2 + i) : C.other;
}
/** The name of a portfolio, to show: the ones made by the app follow the language, the user's stay as written. */
export const shown = (name: string) => S.strats.some(s => s.name === name) ? name : label(name);
export const swatch = (name: string) => `<svg width="24" height="10" aria-hidden="true" style="vertical-align:0;margin-right:6px"><line x1="0" x2="24" y1="5" y2="5" stroke="${colorFor(name)}" stroke-width="3" stroke-dasharray="${SVG_DASH[variant(name)]}"/></svg>`;
