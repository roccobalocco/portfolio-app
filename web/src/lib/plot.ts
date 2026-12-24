import {$} from './dom';
import {MASK} from './format';
import {p} from './prefs';
import {C} from './theme';
interface Plotly { react(el: HTMLElement, data: object[], layout: object, config: object): Promise<unknown>; relayout(el: HTMLElement, change: object): Promise<unknown>; purge(el: HTMLElement): void; Plots: {resize(el: Element): void} }
/** An element once Plotly has drawn in it. */
export interface Drawn extends HTMLElement { _fullLayout?: {_size: {w: number; h: number}}; on(event: 'plotly_click', fn: (e: {points: {pointIndex: number; data: {meta?: string}}[]}) => void): void }
// 1.3 MB: downloaded with the first chart, never on the pages without one
let ready: Promise<Plotly> | null = null, lib: Plotly | null = null;
const charts = () => ready ??= new Promise<Plotly>((ok, no) => {
  const s = document.createElement('script');
  s.src = 'https://cdn.plot.ly/plotly-2.35.2.min.js'; s.integrity = 'sha384-cCVCZkAjYNxaYKbM8lsArLznDF/SvMFr1jcZrvOpSTCa0W40ZAdLzHCEulnUa5i7'; s.crossOrigin = 'anonymous';
  s.onload = () => ok(lib = (window as unknown as {Plotly: Plotly}).Plotly); s.onerror = () => { ready = null; no() }; document.head.append(s);
});
export const purge = (id: string) => lib?.purge($(id));
export const annotate = (el: Drawn, annotations: object[]) => lib?.relayout(el, {annotations});
export const fit = (el: Element) => el.querySelectorAll<HTMLElement>('.js-plotly-plot').forEach(x => x.offsetParent && lib?.Plots.resize(x)); // hidden plots cannot be measured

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
  separators: ',.', ...extra,
});
const PCFG = {displaylogo: false, responsive: true, modeBarButtonsToRemove: ['lasso2d', 'select2d', 'autoScale2d']};
// on touch screens a drag must scroll the page, not zoom the chart: values appear with a tap
const TOUCH = matchMedia('(pointer: coarse)').matches;
export const narrow = () => innerWidth < 640;
const MONEY: Record<string, 'xaxis' | 'yaxis'> = {'p-value': 'yaxis', 'mc-fan': 'yaxis', 'mc-hist': 'xaxis'}; // charts with the user's own amounts
export async function plot(id: string, data: Trace[], layout: Layout = {}) {
  const l = baseLayout(layout) as ReturnType<typeof baseLayout> & {dragmode?: unknown}, ax = MONEY[id];
  if (TOUCH) { l.dragmode = false; l.xaxis = {...l.xaxis, fixedrange: true}; l.yaxis = {...l.yaxis, fixedrange: true} }
  if (narrow()) { l.margin = {...l.margin, l: Math.min(l.margin.l, 110), r: 4}; l.legend = {...l.legend, y: -0.3}; l.xaxis = {nticks: 8, ...l.xaxis} }
  if (p.hide && ax) { l[ax] = {...l[ax], showticklabels: false}; data = data.map(d => ({...d, ...(d.hovertemplate && {hovertemplate: MASK})})) }
  const el = $<Drawn>(id);
  let P; try { P = await charts() } catch { el.innerHTML = '<p class="err">Grafico non scaricato: controlla la connessione e riapri la pagina.</p>'; return }
  if (!el._fullLayout) el.textContent = '';
  P.react(el, data, l, {...PCFG, displayModeBar: TOUCH ? false : 'hover'});
}
