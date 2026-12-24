// Analysis: every start date, for one holding time
import {$, input, select} from '../lib/dom';
import {MASK, esc, eur, nf, num, pct, sgn} from '../lib/format';
import {plot, purge, type Trace} from '../lib/plot';
import {mark} from '../lib/terms';
import {C, CUR, DASH, colorFor, soft, swatch, variant} from '../lib/theme';
import * as UI from '../ui';
import type {Report} from '../lib/types';
const years = (h: string) => h === '1' ? '1 anno' : h + ' anni';
export function renderRolling(r: Report) {
  const hs = Object.keys(r.results[0]!.rolling).sort((a, b) => +a - +b), old = select('r-h').value || String(UI.p.ctl['r-h'] ?? ''), oldP = select('r-p').value;
  $('r-h').innerHTML = hs.map(h => `<option value="${h}">${years(h)}</option>`).join(''); select('r-h').value = hs.includes(old) ? old : hs.includes('10') ? '10' : hs.at(-1) ?? '';
  $('t-h').innerHTML = $('r-h').innerHTML; select('t-h').value = select('r-h').value; // same duration in both cards
  const band = select('t-band').value; $('t-band').innerHTML = r.results.map(s => `<option>${esc(s.name)}</option>`).join('') + '<option value="">nessuno</option>';
  if (r.results.some(s => s.name === band)) select('t-band').value = band;
  $('t-h').onchange = () => { select('r-h').value = select('t-h').value; change() }; $('t-line').onchange = $('t-band').onchange = () => drawTypical(r);
  $('r-p').innerHTML = r.results.map(s => `<option>${esc(s.name)}</option>`).join(''); select('r-p').value = r.results.some(s => s.name === oldP) ? oldP : r.results[0]!.name;
  const change = () => { UI.p.ctl['r-h'] = select('r-h').value; UI.save(); select('t-h').value = select('r-h').value; drawRolling(r); drawTypical(r) };
  $('r-h').onchange = $('r-p').onchange = change; drawRolling(r); drawTypical(r);
}
function drawTypical(r: Report) { // growth over all the starts, by years since the start
  const h = select('t-h').value, rows = r.results.filter(s => s.rolling[h]), k = select('t-line').value as 'mean' | 'median';
  if (!rows.length) { $('t-title').textContent = 'Crescita rolling: storico troppo corto'; purge('t-plot'); return }
  const own = r.money.initial !== 10000 || r.money.monthly, lost = UI.p.hide && own, fmt = lost ? MASK : '%{y:,.0f} €', b = rows.find(s => s.name === select('t-band').value);
  const x = rows[0]!.rolling[h]!.growth.mean.map((_, i) => i / 12), side = (q: 'p10' | 'p90', name: string, more?: Trace): Trace => ({x, y: b!.rolling[h]!.growth[q], name, type: 'scatter', mode: 'lines', line: {width: 0, color: colorFor(b!.name)}, showlegend: false, hovertemplate: fmt, ...more});
  $('t-title').textContent = `Crescita ${k === 'mean' ? 'media' : 'tipica'} di ${eur(r.money.initial, 0)}${r.money.monthly ? ` più ${eur(r.money.monthly, 0)} al mese` : ''} in ${years(h)}: ${nf(0).format(rows[0]!.rolling[h]!.n)} partenze${r.money.inflation ? ', in euro del primo giorno' : ''}`;
  plot('t-plot', [...(b ? [side('p10', '10% peggiori sotto'), side('p90', '10% migliori sopra', {fill: 'tonexty', fillcolor: soft(colorFor(b.name))})] : []),
    ...rows.map(s => ({x, y: s.rolling[h]!.growth[k], name: s.name, type: 'scatter', mode: 'lines', line: {color: colorFor(s.name), dash: DASH[variant(s.name)], width: s.name === CUR ? 2.5 : 2}, hovertemplate: fmt}))],
    {xaxis: {title: {text: "anni dall'ingresso", font: {size: 12, color: C.muted}}, gridcolor: C.line, linecolor: C.line, hoverformat: '.1f'}, yaxis: {type: input('b-log').checked ? 'log' : 'linear', gridcolor: C.line, tickformat: ',.0f', showticklabels: !lost}, legend: {orientation: 'h', y: -0.2, font: {size: 12}}});
}
function drawRolling(r: Report) {
  const h = select('r-h').value, rows = r.results.filter(s => s.rolling[h]);
  if (!rows.length) { $('r-title').textContent = 'Storico troppo corto per le finestre mobili'; return }
  $('r-title').textContent = `Rendimento medio annuo tenendo l'investimento ${years(h)}: ${nf(0).format(rows[0]!.rolling[h]!.n)} partenze`;
  plot('r-plot', rows.map(s => ({x: r.rolling_dates.slice(0, s.rolling[h]!.cagr.length), y: s.rolling[h]!.cagr, name: s.name, type: 'scatter', mode: 'lines', line: {color: colorFor(s.name), dash: DASH[variant(s.name)], width: s.name === CUR ? 2.5 : 2}, hovertemplate: '%{y:+.1%}'})),
    {xaxis: {title: {text: 'giorno di partenza', font: {size: 12, color: C.muted}}, gridcolor: C.line, linecolor: C.line}, yaxis: {gridcolor: C.line, tickformat: '+.0%', zerolinecolor: C.muted}, legend: {orientation: 'h', y: -0.25, font: {size: 12}}});
  const vs = r.results.find(s => s.vs)?.vs, p = (v: number | null) => `<td class="num ${sgn(v)}">${pct(v, 1)}</td>`;
  $('r-table').innerHTML = `<thead><tr><th>Portafoglio</th><th class="num">Peggiore</th><th>partendo da</th><th class="num">10% peggiori sotto</th><th class="num">Mediana</th><th class="num">10% migliori sopra</th><th class="num">Migliore</th><th class="num">Partenze in perdita</th><th class="num">Prelievo annuo sicuro</th><th class="num">Prelievo mediano</th><th class="num">${vs ? 'Batte ' + esc(vs) : ''}</th></tr></thead><tbody>` +
    rows.map(s => { const x = s.rolling[h]!; return `<tr><td style="white-space:nowrap">${swatch(s.name)}${esc(s.name)}</td>${p(x.min)}<td>${x.worst_start.slice(5, 7)}/${x.worst_start.slice(0, 4)}</td>${p(x.p10)}${p(x.median)}${p(x.p90)}${p(x.max)}<td class="num">${pct(x.loss, 0, false)}</td><td class="num">${pct(x.swr_min, 1, false)}</td><td class="num">${pct(x.swr_median, 1, false)}</td><td class="num">${x.beats == null ? '' : pct(x.beats, 0, false) + ' delle volte'}</td></tr>` }).join('') + '</tbody>'; mark($('r-table').closest<HTMLElement>('.card')!);
  // start year x end year, from the calendar-year returns
  const s = r.results.find(x => x.name === select('r-p').value)!, Y = s.yearly.filter(y => String(y.year) !== r.start.slice(0, 4) || r.start.slice(5) < '01-10');
  const z = Y.map((_, e) => Y.map((_, b) => b > e ? null : Math.pow(Y.slice(b, e + 1).reduce((a, y) => a * (1 + y.return), 1), 1 / (e - b + 1)) - 1));
  $('r-grid-title').textContent = `${s.name}: rendimento annuo per ogni anno di entrata e di uscita`;
  plot('r-grid', [{type: 'heatmap', x: Y.map(y => String(y.year)), y: Y.map(y => String(y.year)), z, zmin: -0.2, zmid: 0, zmax: 0.2, xgap: 1, ygap: 1, hoverongaps: false,
    colorscale: [[0, C.dneg], [0.5, C.dmid], [1, C.dpos]], text: z.map(q => q.map(v => v == null ? '' : num(v * 100, 0))), texttemplate: Y.length > 16 && innerWidth < 900 ? '' : '%{text}', textfont: {size: 10},
    hovertemplate: 'dentro dal %{x}, fuori a fine %{y}: %{z:+.1%} annuo<extra></extra>', colorbar: {thickness: 10, outlinewidth: 0, tickformat: '+.0%'}}],
    {hovermode: 'closest', xaxis: {type: 'category', title: {text: 'entrata', font: {size: 12, color: C.muted}}, gridcolor: 'rgba(0,0,0,0)'}, yaxis: {type: 'category', title: {text: 'uscita', font: {size: 12, color: C.muted}}, gridcolor: 'rgba(0,0,0,0)'}, margin: {l: 60, r: 16, t: 8, b: 56}});
}
