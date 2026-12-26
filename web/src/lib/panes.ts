// Other drawings of the data of a chart: a line above that says how to read them, HTML in the place of the chart, a strip for each portfolio.
import {$} from './dom';
import {esc} from './format';
import {fit, narrow, plot, type Drawn, type Layout, type Trace} from './plot';
import {C, FILL, colorFor, shown} from './theme';
/** How to read this form, then the values for screen readers. No text for the usual form: its help is enough. */
function caption(id: string, text: string, values: string[] = []) {
  let c = document.querySelector<HTMLElement>(`[data-caption="${id}"]`);
  if (!c) { c = document.createElement('p'); c.className = 'note caption'; c.dataset.caption = id; $(id).before(c) }
  c.hidden = !text; c.innerHTML = esc(text) + (values.length ? `<span class="sr"> ${esc(values.join('; '))}.</span>` : '');
}
const other = (id: string) => document.querySelector<HTMLElement>(`[data-instead="${id}"]`);
export async function chart(id: string, text: string, data: Trace[], layout: Layout, height = 0, values?: string[]) {
  const el = $<Drawn & {_fullLayout?: {width: number; height: number}}>(id), box = other(id);
  caption(id, text, values); el.hidden = false; if (box) box.hidden = true;
  el.style.height = height ? height + 'px' : '';
  await plot(id, data, layout);
  if (el._fullLayout && (el._fullLayout.width !== el.clientWidth || el._fullLayout.height !== el.clientHeight)) fit(el.parentElement!); // drawn while hidden, or with another height
}
/** A table or a list in the place of the chart. */
export function instead(id: string, text: string, html: string) {
  let box = other(id);
  if (!box) { box = document.createElement('div'); box.dataset.instead = id; $(id).after(box) }
  caption(id, text); box.innerHTML = html; box.hidden = false; $(id).hidden = true;
}
/** Without data: no chart, no buttons. */
export function nothing(id: string) { instead(id, '', ''); document.querySelector(`[data-forms="${id}"]`)?.remove() }

export interface Bar { head: string; value: string; from?: number; to: number; color: string; mark?: [from: number, to: number] }
/** Horizontal bars as text and boxes. `head` is HTML; `mark` is a sign over the bar. */
export function bars(list: Bar[], max: number, cls = '') {
  const at = (v: number) => Math.max(0, Math.min(100, v / max * 100)).toFixed(2) + '%';
  return `<div class="fb ${cls}">${list.map(b => `<div><span>${b.head}</span><b>${esc(b.value)}</b><i><s style="left:${at(b.from ?? 0)};width:${at(b.to - (b.from ?? 0))};background:${b.color}"></s>${b.mark ? `<u style="left:${at(b.mark[0])};width:${at(b.mark[1] - b.mark[0])}"></u>` : ''}</i></div>`).join('')}</div>`;
}
/** Coloured cell, full at `cap`. The colour stays light, so the usual ink is readable on it. */
export const heat = (v: number | null | undefined, cap: number, text: string) => v == null ? '<td></td>' :
  `<td style="background:color-mix(in srgb, var(--div-${v < 0 ? 'neg' : 'pos'}) ${Math.round(Math.min(Math.abs(v) / cap, 1) * 55)}%, var(--div-mid))">${text}</td>`;

export interface Pane { name: string; note: string; traces: Trace[] }
/** One strip for each portfolio on the same x axis: name on the left, its numbers on the right. */
export function strips(id: string, text: string, panes: Pane[], each: number, x: Layout['xaxis'], y: Layout['yaxis'], more: Layout = {}) {
  const n = panes.length, H = n * each, cut = narrow() ? 22 : 60, notes: object[] = [], axes: Layout = {};
  panes = panes.map(p => ({...p, name: shown(p.name)}));
  panes.forEach((p, i) => {
    const top = 1 - i / n, text = (at: number, t: string, color: string) => notes.push({xref: 'paper', yref: 'paper', x: at, y: top, xanchor: at ? 'right' : 'left', yanchor: 'top', showarrow: false, borderpad: 0, text: t, font: {size: 12, color}});
    text(0, `<b>${esc(p.name.length > cut ? p.name.slice(0, cut - 1) + '…' : p.name)}</b>`, C.ink); text(1, p.note, C.muted);
    axes['yaxis' + (i ? i + 1 : '')] = {gridcolor: C.line, zerolinecolor: C.muted, nticks: 3, fixedrange: true, ...y, domain: [1 - (i + 1) / n + 8 / H, top - 22 / H]};
  });
  return chart(id, text, panes.flatMap((p, i) => p.traces.map(t => ({name: p.name, showlegend: false, ...t, yaxis: 'y' + (i ? i + 1 : '')}))),
    {margin: {l: 48, r: 12, t: 4, b: 40}, ...more, annotations: notes, ...axes, xaxis: {gridcolor: C.line, linecolor: C.line, zeroline: false, anchor: 'free', position: 0, ...x}}, H + 44, panes.map(p => `${p.name}: ${p.note}`));
}
/** Columns of the calendar years. `fill` = pattern of each portfolio. */
export const yearColumns = (id: string, text: string, results: {name: string; yearly: {year: number; return: number}[]}[], fill: (name: string, i: number) => number) =>
  chart(id, text, results.map((s, i) => ({x: s.yearly.map(y => String(y.year)), y: s.yearly.map(y => y.return), name: shown(s.name), type: 'bar',
    marker: {color: colorFor(s.name), pattern: {shape: FILL[fill(s.name, i)], size: 5, solidity: 0.45}, line: {color: C.panel, width: 1}}, hovertemplate: '%{y:+.1%}'})),
    {barmode: 'group', bargap: 0.25, bargroupgap: 0.08, yaxis: {gridcolor: C.line, tickformat: '+.0%', zerolinecolor: C.muted}, xaxis: {type: 'category', gridcolor: 'rgba(0,0,0,0)'}});
