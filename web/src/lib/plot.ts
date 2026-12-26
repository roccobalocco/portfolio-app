import {$} from './dom';
import {MASK} from './format';
import {LANG, LOCALE, t} from './lang';
import {p} from './prefs';
import {C} from './theme';
interface Plotly { register(module: object): void; react(el: HTMLElement, data: object[], layout: object, config: object): Promise<unknown>; relayout(el: HTMLElement, change: object): Promise<unknown>; purge(el: HTMLElement): void; Plots: {resize(el: Element): void} }
/** An element once Plotly has drawn in it. */
export interface Drawn extends HTMLElement { _fullLayout?: {_size: {w: number; h: number}}; on(event: 'plotly_click', fn: (e: {points: {pointIndex: number; data: {meta?: string}}[]}) => void): void }
// Two official bundles, downloaded with the first chart that needs them: the geographic one is only for the map
const BUNDLES = {
  cartesian: 'sha384-gKF7EaMDoWW1zLWkouldmVWF5jqEKrAswAciW73iNzqlomabVVPO60XkJvL5q/Ie',
  geo: 'sha384-DmJKZWkm1LpUBdTdXGaLyycadGEvbnP2mDJsDNioDQw1uAWC6HVD/8rjaZqeF6X2',
};
const names = (n: number, part: object, day: (i: number) => number) => Array.from({length: n}, (_, i) => new Intl.DateTimeFormat(LOCALE, {...part, timeZone: 'UTC'}).format(day(i)));
const days = names(7, {weekday: 'long'}, i => Date.UTC(2023, 0, i + 1)), months = names(12, {month: 'long'}, i => Date.UTC(2023, i)); // 1 January 2023 was a Sunday
const short = (list: string[]) => list.map(x => x.slice(0, 3));
const DE = LANG === 'de', DAY = DE ? '%-d.' : '%-d';
// the full name (en-GB): registering plain "en" would replace the defaults of Plotly, and the thousands would lose their separator
const WORDS = {moduleType: 'locale', name: LOCALE, dictionary: {}, format: {days, shortDays: short(days), months, shortMonths: short(months), date: DE ? '%d.%m.%Y' : '%d/%m/%Y', year: '%Y', month: '%b %Y', dayMonth: DAY + ' %b', dayMonthYear: DAY + ' %b %Y'}};
const ready: {[k in keyof typeof BUNDLES]?: Promise<Plotly> | undefined} = {};
const charts = (kind: keyof typeof BUNDLES) => ready[kind] ??= new Promise<Plotly>((ok, no) => {
  const s = document.createElement('script');
  s.src = `https://cdn.plot.ly/plotly-${kind}-2.35.2.min.js`; s.integrity = BUNDLES[kind]; s.crossOrigin = 'anonymous';
  s.onload = () => { const P = (window as unknown as {Plotly: Plotly}).Plotly; P.register(WORDS); ok(P) }; // both use this name: keep the one just loaded
  s.onerror = () => { delete ready[kind]; no() }; document.head.append(s);
});
const owner = new WeakMap<Element, Plotly>(); // the bundle that drew each element
export const purge = (id: string) => owner.get($(id))?.purge($(id));
export const annotate = (el: Drawn, annotations: object[]) => owner.get(el)?.relayout(el, {annotations});
export const fit = (el: Element) => el.querySelectorAll<HTMLElement>('.js-plotly-plot').forEach(x => x.offsetParent && owner.get(x)?.Plots.resize(x)); // hidden plots cannot be measured

type Axis = Record<string, unknown>;
export interface Layout { margin?: {l: number; r: number; t: number; b: number}; xaxis?: Axis; yaxis?: Axis; legend?: Record<string, unknown>; [k: string]: unknown }
export interface Trace { type?: string; hovertemplate?: string; [k: string]: unknown }
const baseLayout = (extra: Layout = {}) => ({
  paper_bgcolor: 'rgba(0,0,0,0)', plot_bgcolor: 'rgba(0,0,0,0)',
  font: {family: 'Manrope, system-ui, sans-serif', color: C.ink, size: 12},
  margin: {l: 56, r: 16, t: 8, b: 36}, hovermode: 'x unified',
  hoverlabel: {bgcolor: C.panel, bordercolor: C.line, font: {color: C.ink}},
  xaxis: {gridcolor: C.line, linecolor: C.line, zeroline: false} as Axis,
  yaxis: {gridcolor: C.line, linecolor: C.line, zerolinecolor: C.muted, tickformat: ',.0f'} as Axis,
  legend: {orientation: 'h', y: -0.15, font: {size: 12}} as Record<string, unknown>,
  separators: LANG === 'en' ? '.,' : ',.', ...extra,
});
const PCFG = {locale: LOCALE, displaylogo: false, responsive: true, modeBarButtonsToRemove: ['lasso2d', 'select2d', 'autoScale2d']};
// on touch screens a drag must scroll the page, not zoom the chart: values appear with a tap
const TOUCH = matchMedia('(pointer: coarse)').matches;
export const narrow = () => innerWidth < 640;
const MONEY: Record<string, 'xaxis' | 'yaxis'> = {'p-value': 'yaxis', 'p-years-plot': 'yaxis', 'mc-fan': 'yaxis', 'mc-hist': 'xaxis'}; // charts with the user's own amounts
export async function plot(id: string, data: Trace[], layout: Layout = {}) {
  const l = baseLayout(layout) as ReturnType<typeof baseLayout> & {dragmode?: unknown}, ax = MONEY[id];
  if (TOUCH) { l.dragmode = false; l.xaxis = {...l.xaxis, fixedrange: true}; l.yaxis = {...l.yaxis, fixedrange: true} }
  if (narrow()) { l.margin = {...l.margin, l: Math.min(l.margin.l, 110), r: 4}; l.legend = {...l.legend, y: -0.3}; const x = data[0]?.x, dates = Array.isArray(x) && /^\d{4}-\d/.test(String(x[0])); l.xaxis = {nticks: dates ? 5 : 8, ...(dates && {tickangle: 0}), ...l.xaxis} }
  if (p.hide && ax) { l[ax] = {...l[ax], showticklabels: false}; data = data.map(d => ({...d, ...(d.hovertemplate && {hovertemplate: MASK})})) }
  const el = $<Drawn>(id);
  let P; try { P = await charts(data[0]?.type === 'choropleth' ? 'geo' : 'cartesian') } catch { el.innerHTML = `<p class="err">${t('Grafico non scaricato: controlla la connessione e riapri la pagina.')}</p>`; return }
  if (!el._fullLayout) el.textContent = '';
  owner.set(el, P); P.react(el, data, l, {...PCFG, displayModeBar: TOUCH ? false : 'hover'});
}
