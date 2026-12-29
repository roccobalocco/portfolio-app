// Analysis: every start date, for one holding time
import {$, input, select} from '../lib/dom';
import {MASK, esc, eur, fmtMonth, nf, num, pct, sgn} from '../lib/format';
import {forms} from '../lib/forms';
import {t} from '../lib/lang';
import {bars, chart, instead, nothing, strips} from '../lib/panes';
import type {Trace} from '../lib/plot';
import {mark} from '../lib/terms';
import {C, CUR, DASH, FILL, colorFor, shown, soft, swatch, variant} from '../lib/theme';
import * as UI from '../ui';
import type {Report} from '../lib/types';
const years = (h: string) => h === '1' ? t('1 anno') : t('{0} anni', h);
export function renderRolling(r: Report) {
  const hs = Object.keys(r.results[0]!.rolling).sort((a, b) => +a - +b), old = select('r-h').value || String(UI.p.ctl['r-h'] ?? ''), oldP = select('r-p').value;
  $('r-h').innerHTML = hs.map(h => `<option value="${h}">${years(h)}</option>`).join(''); select('r-h').value = hs.includes(old) ? old : hs.includes('10') ? '10' : hs.at(-1) ?? '';
  $('t-h').innerHTML = $('r-h').innerHTML; select('t-h').value = select('r-h').value; // same duration in both cards
  const band = select('t-band').value; $('t-band').innerHTML = r.results.map(s => `<option value="${esc(s.name)}">${esc(shown(s.name))}</option>`).join('') + '<option value="">' + t('nessuno') + '</option>';
  if (r.results.some(s => s.name === band)) select('t-band').value = band;
  $('t-h').onchange = () => { select('r-h').value = select('t-h').value; change() }; $('t-line').onchange = $('t-band').onchange = () => drawTypical(r);
  $('r-p').innerHTML = r.results.map(s => `<option value="${esc(s.name)}">${esc(shown(s.name))}</option>`).join(''); select('r-p').value = r.results.some(s => s.name === oldP) ? oldP : r.results[0]!.name;
  const change = () => { UI.p.ctl['r-h'] = select('r-h').value; UI.save(); select('t-h').value = select('r-h').value; drawRolling(r); drawTypical(r) };
  $('r-h').onchange = $('r-p').onchange = change; drawRolling(r); drawTypical(r);
}
function drawTypical(r: Report) { // growth over all the starts, by years since the start
  const h = select('t-h').value, rows = r.results.filter(s => s.rolling[h]), k = select('t-line').value as 'mean' | 'median';
  if (!rows.length) { $('t-title').textContent = t('Crescita rolling: storico troppo corto'); nothing('t-plot'); return }
  const own = r.money.initial !== 10000 || r.money.monthly, lost = UI.p.hide && own, fmt = lost ? MASK : '%{y:,.0f} €', b = rows.find(s => s.name === select('t-band').value);
  const x = rows[0]!.rolling[h]!.growth.mean.map((_, i) => i / 12), side = (q: 'p10' | 'p90', name: string, more?: Trace): Trace => ({x, y: b!.rolling[h]!.growth[q], name, type: 'scatter', mode: 'lines', line: {width: 0, color: colorFor(b!.name)}, showlegend: false, hovertemplate: fmt, ...more});
  const what = [r.money.monthly ? t('{0} più {1} al mese', eur(r.money.initial, 0), eur(r.money.monthly, 0)) : eur(r.money.initial, 0), years(h), nf(0).format(rows[0]!.rolling[h]!.n)];
  const title = k === 'mean' ? t('Crescita media di {0} in {1}: {2} partenze', ...what) : t('Crescita tipica di {0} in {1}: {2} partenze', ...what);
  $('t-title').textContent = r.money.inflation ? t('{0}, in euro del primo giorno', title) : title;
  forms('t-plot', ['linee', 'barre'], f => {
    $('t-band').parentElement!.hidden = f === 'barre'; // the bars show it for everyone
    if (f === 'barre') return void drawEnds(rows, h, k, v => lost ? MASK : nf(0).format(v), r.money.monthly ? null : r.money.initial);
    chart('t-plot', '', [...(b ? [side('p10', t('10% peggiori sotto')), side('p90', t('10% migliori sopra'), {fill: 'tonexty', fillcolor: soft(colorFor(b.name))})] : []),
      ...rows.map(s => ({x, y: s.rolling[h]!.growth[k], name: shown(s.name), type: 'scatter', mode: 'lines', line: {color: colorFor(s.name), dash: DASH[variant(s.name)], width: s.name === CUR ? 2.5 : 2}, hovertemplate: fmt}))],
      {xaxis: {title: {text: t('anni dall\'ingresso'), font: {size: 12, color: C.muted}}, gridcolor: C.line, linecolor: C.line, hoverformat: '.1f'}, yaxis: {type: input('b-log').checked ? 'log' : 'linear', gridcolor: C.line, tickformat: ',.0f', showticklabels: !lost}, legend: {orientation: 'h', y: -0.2, font: {size: 12}}});
  });
}
function drawEnds(rows: Report['results'], h: string, k: 'mean' | 'median', show: (v: number) => string, start: number | null) { // the last point of every band
  const list = rows.map(s => { const g = s.rolling[h]!.growth; return {s, lo: g.p10.at(-1) ?? 0, mid: g[k].at(-1) ?? 0, hi: g.p90.at(-1) ?? 0} }).sort((a, b) => b.mid - a.mid);
  instead('t-plot', (k === 'mean' ? t('Dove sono finite 8 partenze su 10 dopo {0}. La tacca è la media.', years(h)) : t('Dove sono finite 8 partenze su 10 dopo {0}. La tacca è la mediana.', years(h))) + (start ? ' ' + t('Le barre partono da zero: il capitale iniziale è {0} €.', show(start)) : ''),
    bars(list.map(x => ({head: swatch(x.s.name) + esc(shown(x.s.name)), value: `${show(x.lo)} – ${show(x.hi)} € · ${k === 'mean' ? t('media {0} €', show(x.mid)) : t('mediana {0} €', show(x.mid))}`, from: x.lo, to: x.hi, color: colorFor(x.s.name), mark: [x.mid, x.mid]})), Math.max(...list.map(x => x.hi))));
}
function drawRolling(r: Report) {
  const h = select('r-h').value, rows = r.results.filter(s => s.rolling[h]);
  if (!rows.length) { $('r-title').textContent = t('Storico troppo corto per le finestre mobili'); nothing('r-plot'); return }
  $('r-title').textContent = t('Rendimento medio annuo tenendo l\'investimento {0}: {1} partenze', years(h), nf(0).format(rows[0]!.rolling[h]!.n));
  forms('r-plot', ['linee', 'colonne'], f => f === 'linee' ? chart('r-plot', '', rows.map(s => ({x: r.rolling_dates.slice(0, s.rolling[h]!.cagr.length), y: s.rolling[h]!.cagr, name: shown(s.name), type: 'scatter', mode: 'lines', line: {color: colorFor(s.name), dash: DASH[variant(s.name)], width: s.name === CUR ? 2.5 : 2}, hovertemplate: '%{y:+.1%}'})),
    {xaxis: {title: {text: t('giorno di partenza'), font: {size: 12, color: C.muted}}, gridcolor: C.line, linecolor: C.line}, yaxis: {gridcolor: C.line, tickformat: '+.0%', zerolinecolor: C.muted}, legend: {orientation: 'h', y: -0.25, font: {size: 12}}}) : drawSpread(rows, h));
  const vs = r.results.find(s => s.vs)?.vs, p = (v: number | null) => `<td class="num ${sgn(v)}">${pct(v, 1)}</td>`;
  $('r-table').innerHTML = `<thead><tr><th>${t('Portafoglio')}</th><th class="num">${t('Peggiore')}</th><th>${t('partendo da')}</th><th class="num">${t('10% peggiori sotto')}</th><th class="num">${t('Mediana')}</th><th class="num">${t('10% migliori sopra')}</th><th class="num">${t('Migliore')}</th><th class="num">${t('Partenze in perdita')}</th><th class="num">${t('Prelievo annuo sicuro')}</th><th class="num">${t('Prelievo mediano')}</th><th class="num">${vs ? t('Batte {0}', esc(shown(vs))) : ''}</th></tr></thead><tbody>` +
    rows.map(s => { const x = s.rolling[h]!; return `<tr><td style="white-space:nowrap">${swatch(s.name)}${esc(shown(s.name))}</td>${p(x.min)}<td>${fmtMonth(x.worst_start)}</td>${p(x.p10)}${p(x.median)}${p(x.p90)}${p(x.max)}<td class="num">${pct(x.loss, 0, false)}</td><td class="num">${pct(x.swr_min, 1, false)}</td><td class="num">${pct(x.swr_median, 1, false)}</td><td class="num">${x.beats == null ? '' : t('{0} delle volte', pct(x.beats, 0, false))}</td></tr>` }).join('') + '</tbody>'; mark($('r-table').closest<HTMLElement>('.card')!);
  // start year x end year, from the calendar-year returns
  const s = r.results.find(x => x.name === select('r-p').value)!, Y = s.yearly.filter(y => (String(y.year) !== r.start.slice(0, 4) || r.start.slice(5) < '01-10') && (String(y.year) !== r.end.slice(0, 4) || r.end.slice(5) > '12-20')); // whole years only
  const z = Y.map((_, e) => Y.map((_, b) => b > e ? null : Math.pow(Y.slice(b, e + 1).reduce((a, y) => a * (1 + y.return), 1), 1 / (e - b + 1)) - 1));
  $('r-grid-title').textContent = t('{0}: rendimento annuo per ogni anno di entrata e di uscita', shown(s.name));
  if (!Y.length) return nothing('r-grid');
  forms('r-grid', ['mappa', 'area'], f => f === 'area' ? drawHeld(s.name, z) : chart('r-grid', '', [{type: 'heatmap', x: Y.map(y => String(y.year)), y: Y.map(y => String(y.year)), z, zmin: -0.2, zmid: 0, zmax: 0.2, xgap: 1, ygap: 1, hoverongaps: false,
    colorscale: [[0, C.dneg], [0.5, C.dmid], [1, C.dpos]], text: z.map(q => q.map(v => v == null ? '' : num(v * 100, 0))), texttemplate: Y.length > 16 && innerWidth < 900 ? '' : '%{text}', textfont: {size: 10},
    hovertemplate: t('dentro dal %{x}, fuori a fine %{y}: %{z:+.1%} annuo<extra></extra>'), colorbar: {thickness: 10, outlinewidth: 0, tickformat: '+.0%'}}],
    {hovermode: 'closest', xaxis: {type: 'category', title: {text: t('entrata'), font: {size: 12, color: C.muted}}, gridcolor: 'rgba(0,0,0,0)'}, yaxis: {type: 'category', title: {text: t('uscita'), font: {size: 12, color: C.muted}}, gridcolor: 'rgba(0,0,0,0)'}, margin: {l: 60, r: 16, t: 8, b: 56}}));
}
function drawSpread(rows: Report['results'], h: string) { // how many starts for each return
  const all = rows.map(s => s.rolling[h]!.cagr.filter(v => v != null)), flat = all.flat(), low = flat.reduce((a, b) => Math.min(a, b), 0), high = flat.reduce((a, b) => Math.max(a, b), 0);
  const step = high - low > .4 ? .02 : high - low > .15 ? .01 : .005, first = Math.floor(low / step), n = Math.floor(high / step) - first + 1, d = step < .01 ? 1 : 0;
  const share = all.map(l => { const c = Array<number>(n).fill(0); l.forEach(v => c[Math.floor(v / step) - first]!++); return c.map(x => x / l.length) });
  strips('r-plot', t('Quante partenze per ogni rendimento medio annuo: a sinistra dello zero hanno perso. A destra la mediana e quante in perdita.'), rows.map((s, i) => ({name: s.name,
    note: t('{0} · perdite {1}', pct(s.rolling[h]!.median, 1), pct(s.rolling[h]!.loss, 0, false)),
    traces: [{x: share[i]!.map((_, j) => (first + j + .5) * step), y: share[i], customdata: share[i]!.map((_, j) => t('da {0} a {1}', pct((first + j) * step, d), pct((first + j + 1) * step, d))), type: 'bar', width: step, hovertemplate: t('%{customdata}: %{y:.1%} delle partenze<extra></extra>'),
      marker: {color: colorFor(s.name), pattern: {shape: FILL[variant(s.name)], size: 5, solidity: .45}, line: {color: C.panel, width: 1}}}]})),
    84, {type: 'linear', tickformat: '+.0%', zeroline: true, zerolinecolor: C.muted}, {tickformat: '.0%', range: [0, Math.max(...share.flat()) * 1.05]}, {hovermode: 'closest'});
}
function drawHeld(name: string, z: (number | null)[][]) { // the diagonals of the grid: every entry held for the same number of years
  const held = z.map((_, n) => z.slice(n).map((row, b) => row[b]!).sort((a, b) => a - b)), x = held.map((_, n) => n + 1), last = held.findLastIndex(l => l[0]! < 0) + 1, c = colorFor(name);
  const line = (y: number[], name: string, width: number, more?: Trace): Trace => ({x, y, name, type: 'scatter', mode: 'lines+markers', marker: {size: 5}, line: {color: c, width, ...(width < 2 && {dash: 'dot'})}, hovertemplate: '%{y:+.1%}', ...more});
  chart('r-grid', [t('Dall\'entrata peggiore alla migliore, per anni di attesa.'), last === held.length ? t('Per ogni durata almeno un\'entrata ha perso.') : last ? t('Da {0} anni in su nessuna entrata ha perso.', last + 1) : t('Nessuna entrata ha perso.'), t('Per le durate lunghe i casi sono pochi.')].join(' '),
    [line(held.map(l => l[0]!), t('Entrata peggiore'), 1.5), line(held.map(l => l.at(-1)!), t('Entrata migliore'), 1.5, {fill: 'tonexty', fillcolor: soft(c)}), line(held.map(l => (l[(l.length - 1) >> 1]! + l[l.length >> 1]!) / 2), t('Mediana'), 2.5)],
    {xaxis: {type: 'linear', title: {text: t('anni tenendo l\'investimento'), font: {size: 12, color: C.muted}}, gridcolor: C.line, linecolor: C.line}, yaxis: {type: 'linear', gridcolor: C.line, tickformat: '+.0%', zerolinecolor: C.muted}, legend: {orientation: 'h', y: -0.2, font: {size: 12}}}, 0,
    held.map((l, n) => t('{0}: da {1} a {2}', years(String(n + 1)), pct(l[0], 1), pct(l.at(-1), 1))));
}
