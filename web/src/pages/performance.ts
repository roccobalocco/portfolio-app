// "Andamento"
import {api} from '../lib/api';
import {$, busy, facts, input, message, type Fact} from '../lib/dom';
import {amt, esc, eur, eurS, fmtDate, localISO, pct, sgn, type Num} from '../lib/format';
import {forms} from '../lib/forms';
import {narrow, plot, type Layout, type Trace} from '../lib/plot';
import {mark} from '../lib/terms';
import {C, series, soft} from '../lib/theme';
import type {Performance} from '../lib/types';
import * as UI from '../ui';
const PERIODS = [['1M', 'Un mese'], ['3M', '3 mesi'], ['6M', '6 mesi'], ['YTD', 'Da inizio anno'], ['1A', 'Un anno'], ['3A', '3 anni'], ['MAX', 'Tutto']] as const;
const LABEL: Record<string, string> = {'1A': '1 anno', '3A': '3 anni', MAX: 'Tutto'}, MONTHS: Record<string, number> = {'1M': 1, '3M': 3, '6M': 6, '1A': 12, '3A': 36};
const MN = ['Gen', 'Feb', 'Mar', 'Apr', 'Mag', 'Giu', 'Lug', 'Ago', 'Set', 'Ott', 'Nov', 'Dic'];
let period = String(UI.p.ctl.period || 'YTD'), last: Performance | null = null;
function periodStart(x: string) {
  const d = new Date();
  if (x === 'YTD') return `${d.getFullYear()}-01-01`;
  if (x === 'MAX') return '';
  d.setMonth(d.getMonth() - (MONTHS[x] ?? 0)); return localISO(d);
}
export function init() {
  const chips = () => $('p-chips').querySelectorAll('button');
  $('p-chips').innerHTML = PERIODS.map(([k, l]) => `<button data-p="${k}" title="${esc(l)}" class="${k === period ? 'on' : ''}">${LABEL[k] ?? k}</button>`).join('');
  chips().forEach(b => b.onclick = () => {
    period = UI.p.ctl.period = b.dataset.p!; UI.save(); input('p-start').value = periodStart(period); input('p-end').value = '';
    chips().forEach(x => x.classList.toggle('on', x === b)); load();
  });
  input('p-start').value = periodStart(period);
  $('p-go').onclick = () => { chips().forEach(x => x.classList.remove('on')); load() };
  UI.list('kpis-perf', 'andamento', 'Indicatori', [['period', 'Periodo'], ['start', 'Valore iniziale'], ['end', 'Valore finale'], ['flows', 'Versato netto'], ['gain', 'Guadagno'], ['twr', 'TWR'], ['irr', 'IRR'], ['ann', 'TWR annualizzato', false], ['dd', 'Discesa massima']], () => last && render(last));
}
export async function load() {
  const v = $('v-andamento'); busy(v, true);
  try {
    const q = new URLSearchParams(), start = input('p-start').value, end = input('p-end').value, bench = input('p-bench').value;
    if (start) q.set('start', start);
    if (end) q.set('end', end);
    if (bench) q.set('benchmark', bench.trim().toUpperCase());
    const r = await api<Performance | {empty: true}>('/api/performance?' + q);
    if (r.empty) { $('p-warn').innerHTML = '<div class="warn">Nessun movimento nel periodo.</div>'; return }
    render(r);
  } catch (e) { $('p-warn').innerHTML = `<div class="warn err">${esc(message(e))}</div>` } finally { busy(v, false) }
}
function render(r: Performance) {
  const k = r.kpi;
  const short = (Date.parse(r.end) - Date.parse(r.first_date)) / 864e5 < 30;
  $('p-warn').innerHTML = short ? `<div class="warn">Il primo movimento registrato è del ${fmtDate(r.first_date)}, quindi lo storico reale è ancora corto. Se i titoli li hai comprati prima, anticipa "Inizio dello storico" quando carichi l'estratto in "Movimenti". Intanto la pagina "Analisi" mostra come sarebbe andato negli anni il portafoglio attuale.</div>` : '';
  const year = k.annualized != null, f: Record<string, Fact> = {
    period: ['Periodo', `${fmtDate(r.start)} – ${fmtDate(r.end)}`], start: ['Valore iniziale', eur(k.start_value)], end: ['Valore finale', eur(k.end_value)],
    flows: ['Versato netto', eurS(k.flows)], gain: ['Guadagno', eurS(k.gain), sgn(k.gain)], twr: ['TWR', pct(k.twr), sgn(k.twr), 'senza l’effetto dei versamenti'],
    irr: [year ? 'IRR annuo' : 'IRR nel periodo', pct(year ? k.irr : k.irr_period), sgn(k.irr), 'conta quando hai versato'],
    ann: ['TWR annualizzato', pct(k.annualized), sgn(k.annualized)], dd: ['Discesa massima', pct(k.max_drawdown), sgn(k.max_drawdown)]};
  facts('p-kpis', UI.keys('kpis-perf').map(x => f[x]!)); last = r;
  const s = r.series, line = {type: 'scatter', mode: 'lines'};
  const step = groups(s.dates), euro = {hovertemplate: '%{y:,.2f} €'}, axis = {gridcolor: C.line, zerolinecolor: C.muted};
  const value: Trace = {...line, ...euro, x: s.dates, y: s.value, name: 'Valore', line: {color: series(0), width: 2}}, paid: Trace = {...line, ...euro, x: s.dates, y: s.invested, name: 'Capitale versato', line: {color: C.muted, width: 2, dash: 'dot', shape: 'hv'}};
  const end = (y: Num[]) => ({type: 'bar', x: step.map(g => g.name), y: step.map(g => y[g.to]), ...euro});
  forms('p-value', ['linee', 'area', 'colonne'], f => plot('p-value', f === 'colonne' ? [{...end(s.value), name: 'Valore', marker: {color: series(0)}}, {...end(s.invested), name: 'Capitale versato', marker: {color: C.muted}}]
    : f === 'area' ? [paid, {...value, fill: 'tonexty', fillcolor: soft(series(0))}] : [value, paid], f === 'colonne' ? {xaxis: CATS} : {}));
  const tr: Trace[] = [{...line, x: s.dates, y: s.twr, name: 'Portafoglio', line: {color: series(0), width: 2}, hovertemplate: '%{y:+.2%}'}];
  if (r.benchmark) tr.push({...line, x: s.dates, y: r.benchmark.values, name: r.benchmark.symbol, line: {color: series(2), width: 2}, hovertemplate: '%{y:+.2%}'});
  forms('p-ret', ['linee', 'area'], f => plot('p-ret', f === 'area' ? tr.toReversed().map((t, i, a) => i < a.length - 1 ? t : {...t, fill: i ? 'tonexty' : 'tozeroy', fillcolor: soft(series(0))}) : tr, {yaxis: {...axis, tickformat: '+.1%'}, showlegend: tr.length > 1}));
  forms('p-dd', ['area', 'colonne'], f => plot('p-dd', [f === 'colonne' ? {type: 'bar', x: step.map(g => g.name), y: step.map(g => Math.min(...s.drawdown.slice(g.from, g.to + 1).map(v => v ?? 0))), marker: {color: C.dneg}, hovertemplate: 'fino a %{y:.1%}<extra></extra>'}
    : {...line, x: s.dates, y: s.drawdown, fill: 'tozeroy', line: {color: C.dneg, width: 1.5}, hovertemplate: '%{y:.1%}<extra></extra>'}], {yaxis: {...axis, tickformat: '.0%'}, ...(f === 'colonne' && {xaxis: CATS})}));
  // per asset
  $('p-assets').innerHTML = `<thead><tr><th>Titolo</th><th class="num">Guadagno €</th><th class="num">Rendimento</th><th class="num">Contributo</th><th class="num">Valore inizio</th><th class="num">Versato netto</th><th class="num">Valore fine</th></tr></thead><tbody>` +
    r.per_asset.map(a => `<tr><td class="name"><b>${esc(a.name)}</b><small>${esc((a.symbol || 'manuale').replace('BIT:', ''))}</small></td><td class="num ${sgn(a.gain)}">${eurS(a.gain)}</td><td class="num ${sgn(a.return)}">${pct(a.return)}</td><td class="num ${sgn(a.contribution)}">${pct(a.contribution)}</td>
      <td class="num">${amt(a.start_value)}</td><td class="num">${amt(a.flows)}</td><td class="num">${amt(a.end_value)}</td></tr>`).join('') + '</tbody>';
  heat(r);
  $('p-years').innerHTML = `<thead><tr><th>Anno</th><th class="num">Valore a fine anno</th><th class="num">Versato netto</th><th class="num">Guadagno €</th><th class="num">TWR</th></tr></thead><tbody>` +
    r.yearly.toReversed().map(y => `<tr><td>${y.year}</td><td class="num">${eur(y.value)}</td><td class="num">${eurS(y.flows)}</td><td class="num ${sgn(y.gain)}">${eurS(y.gain)}</td><td class="num ${sgn(y.return)}">${pct(y.return)}</td></tr>`).join('') + '</tbody>';
  const signed = (v: Num[]) => ({color: v.map(x => (x ?? 0) < 0 ? C.dneg : C.dpos)}), months = r.monthly.map(m => m.return), years = r.yearly.map(y => y.gain);
  swap('p-heat', {type: 'bar', x: r.monthly.map(m => monthName(m.month)), y: months, marker: signed(months), hovertemplate: '%{y:+.2%}<extra></extra>'}, {xaxis: CATS, yaxis: {...axis, tickformat: '+.1%'}});
  swap('p-years', {type: 'bar', name: 'Guadagno', x: r.yearly.map(y => String(y.year)), y: years, marker: signed(years), hovertemplate: 'Guadagno %{y:+,.2f} €<extra></extra>'}, {margin: {l: 76, r: 16, t: 8, b: 36}, xaxis: CATS, yaxis: {...axis, tickformat: ',.0f', title: {text: 'Guadagno €'}}});
  mark($('v-andamento'));
}
const CATS = {type: 'category', nticks: narrow() ? 4 : 6, tickangle: 0, gridcolor: 'rgba(0,0,0,0)'}, monthName = (m: string) => `${MN[Number(m.slice(5, 7)) - 1]} ${m.slice(0, 4)}`;
/** The days of each month, of each year when the months are more than three years: positions of the first and the last one. */
function groups(dates: string[]) {
  const by = (n: number) => { const out: {key: string; from: number; to: number}[] = []; dates.forEach((d, i) => { const key = d.slice(0, n), l = out.at(-1); if (l?.key === key) l.to = i; else out.push({key, from: i, to: i}) }); return out };
  const m = by(7); return (m.length > 36 ? by(4) : m).map(g => ({...g, name: g.key.length > 4 ? monthName(g.key) : g.key}));
}
/** A table that can also be columns: the plot with the same name stands before it. */
const swap = (id: string, bars: Trace, layout: Layout) => forms(id + '-plot', ['tabella', 'colonne'], f => {
  const on = f === 'colonne'; $(id).closest<HTMLElement>('.scroll')!.hidden = on; $(id + '-plot').hidden = !on; if (on) plot(id + '-plot', [bars], layout);
});
function heat(r: Performance) {
  const byY: Record<string, Record<number, Performance['monthly'][number]>> = {};
  r.monthly.forEach(m => { const [y = '', mo] = m.month.split('-'); (byY[y] ??= {})[Number(mo)] = m });
  const yr = new Map(r.yearly.map(y => [String(y.year), y])), mn = MN;
  $('p-heat').innerHTML = `<thead><tr><th>Anno</th>${mn.map(m => `<th>${m}</th>`).join('')}<th>Anno</th></tr></thead><tbody>` +
    Object.entries(byY).sort().reverse().map(([y, ms]) => `<tr><th>${y}</th>${mn.map((_, i) => { const m = ms[i + 1]; return heatCell(m?.return, m ? `${m.month}: ${eurS(m.gain)}` : '') }).join('')}${heatCell(yr.get(y)?.return, '', true)}</tr>`).join('') + '</tbody>';
}
// diverging cell: red ← grey → blue, intensity capped at ±8% per month
function mix(a: string, b: string, t: number) {
  const n = (s: string) => (s.match(/\d+(\.\d+)?/g) ?? []).map(Number), y = n(b);
  return `rgb(${n(a).slice(0, 3).map((v, i) => Math.round(v + ((y[i] ?? v) - v) * t)).join(',')})`;
}
function heatCell(v: Num, title: string, bold = false) {
  if (v == null) return '<td></td>';
  const t = Math.min(Math.abs(v) / (bold ? 0.25 : 0.08), 1), bg = mix(C.dmid, v >= 0 ? C.dpos : C.dneg, t), ink = t > 0.55 ? '#fff' : C.ink;
  return `<td title="${esc(title)}" style="background:${bg};color:${ink};${bold ? 'font-weight:700' : ''}">${pct(v, 1)}</td>`;
}
