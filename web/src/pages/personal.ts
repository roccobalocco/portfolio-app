// Personal pages: their content is kept with the user's data, not in the code.
import {$} from '../lib/dom';
import {esc, eur} from '../lib/format';
import {plot, type Trace} from '../lib/plot';
import {S} from '../lib/state';
import {mark} from '../lib/terms';
import {C, series, soft} from '../lib/theme';
import type {Cell, Chart, PageCard} from '../lib/types';
import {helpHtml} from '../help';
import * as UI from '../ui';
const cell = (v: Cell) => v && typeof v === 'object' ? `<span class="nowrap">${eur(v.eur, 0)}</span>` : esc(v ?? '');
function table(t: NonNullable<PageCard['table']>) {
  const cls = (n: number) => n && !t.left?.includes(n) ? 'num' : '';
  return `<div class="scroll"><table class="${t.pin ? 'pin' : ''}"><thead><tr>${t.head.map((h, n) => `<th class="${cls(n)}">${esc(h)}</th>`).join('')}</tr></thead><tbody>${t.rows.map((r, k) =>
    `<tr class="${k === t.mark ? 'mark' : ''}">${r.map((v, n) => `<td class="${cls(n)}">${cell(v)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
}
function draw(id: string, x: Chart) {
  const xs = x.y0 != null ? x.lines[0]!.y.map((_, n) => x.y0! + n) : undefined, base: Trace = {x: xs, type: 'scatter', mode: 'lines', hovertemplate: x.hover}, b = x.band;
  const side = (y: number[], name: string, more?: Trace): Trace => ({...base, y, name, line: {width: 0, color: series(b!.color)}, showlegend: false, ...more});
  plot(id, [...(b ? [side(b.lo, b.names[0]), side(b.hi, b.names[1], {fill: 'tonexty', fillcolor: soft(series(b.color))})] : []),
    ...x.lines.map(l => ({...base, y: l.y, name: l.name, line: {color: series(l.color), dash: l.dash || 'solid', width: l.wide ? 3 : 2}}))],
    {xaxis: {title: {text: x.xtitle, font: {size: 12, color: C.muted}}, gridcolor: C.line, linecolor: C.line}, yaxis: {type: x.log ? 'log' : 'linear', gridcolor: C.line, tickformat: x.tick}, legend: {orientation: 'h', y: -0.2, font: {size: 12}}});
}
export function load(id: string) {
  S.pages[id]?.cards.forEach((c, i) => {
    const box = $(`pg-${id}-${i}`), key = `${id}-${c.id}`, old = UI.p.ctl[key];
    box.innerHTML = (c.text || []).map(t => `<p>${esc(t)}</p>`).join('') + (c.list ? `<ul>${c.list.map(t => `<li>${esc(t)}</li>`).join('')}</ul>` : '') +
      (c.charts ? `<div class="controls"><label>${esc(c.pick)}<select>${c.charts.map((x, n) => `<option value="${n}" ${n === (old ?? c.first ?? 0) ? 'selected' : ''}>${esc(x.label)}</option>`).join('')}</select></label></div><div class="plot tall" id="pp-${key}"></div>` : '') +
      (c.table ? table(c.table) : '') +
      helpHtml(c.help, c.title) + (c.note ? `<p class="note">${esc(c.note)}</p>` : '') + (c.links || []).filter(l => l.url.startsWith('https://')).map(l => `<p class="note"><a href="${esc(l.url)}" target="_blank" rel="noopener">${esc(l.label)}</a></p>`).join('');
    UI.foldNotes(box); mark(box);
    const charts = c.charts, sel = box.querySelector('select'); if (!charts || !sel) return;
    const show = () => { const x = charts[Number(sel.value)] || charts[0]; if (x) draw('pp-' + key, x) };
    sel.onchange = () => { UI.p.ctl[key] = Number(sel.value); UI.save(); show() }; show();
  });
}
