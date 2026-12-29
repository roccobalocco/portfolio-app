// "Simulazioni": laboratory of weights and Monte Carlo
import {api} from '../lib/api';
import {$, busy, facts, input, message, select} from '../lib/dom';
import {esc, eur, fmtDate, localISO, num, pct, type Num} from '../lib/format';
import {forms} from '../lib/forms';
import {t} from '../lib/lang';
import {chart, instead, yearColumns} from '../lib/panes';
import type {Trace} from '../lib/plot';
import {loadComponents, riskFree} from '../lib/portfolios';
import {limited, substitutes, ownOnly} from '../lib/substitutes';
import {LAB_KEY, S} from '../lib/state';
import {mark} from '../lib/terms';
import {C, CUR, LAB, colorFor, series, shown, soft} from '../lib/theme';
import type {Backtest, Component, Failed, LabRow, Metric, MonteCarlo, Owned} from '../lib/types';
import * as frontier from './frontier';
let lab: LabRow[] = [];
const save = () => { try { localStorage.setItem(LAB_KEY, JSON.stringify(lab)) } catch {} };
const reset = () => { lab = S.comps.map(c => { const w = Number((c.weight * 100).toFixed(2)); return {label: c.label, chain: c.chain, w, cur: w} }); try { localStorage.removeItem(LAB_KEY) } catch {} }; // only weights changed by hand are kept in the browser
export function init() {
  $('lab-go').onclick = runLab;
  $('lab-reset').onclick = () => { reset(); render(); runLab() };
  $('lab-norm').onclick = () => { const s = total(); if (s > 0) lab.forEach(r => r.w = Number(((r.w || 0) * 100 / s).toFixed(2))); save(); render() };
  $('lab-add').onclick = () => {
    const s = input('lab-sym').value.trim().toUpperCase(); if (!s) return;
    lab.push({label: s, chain: [s], w: Number(input('lab-w').value) || 0, cur: null}); input('lab-sym').value = ''; save(); render();
  };
  $('mc-go').onclick = runMC; frontier.init(() => lab);
}
export async function load() {
  await loadComponents();
  let old: LabRow[] | null = null; try { old = JSON.parse(localStorage.getItem(LAB_KEY) || 'null') } catch {}
  if (old) { // only the new weights are remembered: the current ones, the securities held and the substitutes may have changed since
    const cur = (c: Owned) => Number((c.weight * 100).toFixed(2)), rows = old;
    lab = rows.map(r => { const c = S.comps.find(c => c.label === r.label); return {...r, chain: c?.chain ?? r.chain, cur: c ? cur(c) : null} });
    S.comps.filter(c => !rows.some(r => r.label === c.label)).forEach(c => lab.push({label: c.label, chain: c.chain, w: 0, cur: cur(c)}));
  } else reset();
  render();
  if (S.pf) input('mc-init').value = String(Math.round(S.pf.totals.value));
  runLab(); runMC(); frontier.draw();
}
const total = () => lab.reduce((a, b) => a + (b.w || 0), 0);
function render() {
  $('lab-table').innerHTML = `<thead><tr><th>${t('Titolo')}</th><th class="num">${t('Attuale')}</th><th class="num">${t('Nuovo %')}</th><th></th></tr></thead><tbody>` +
    lab.map((r, i) => `<tr><td class="name"><b title="${esc(r.label)}">${esc(r.label)}</b><small>${esc(r.chain.map(x => x.replace('+', '')).join(' → ') || t('senza storico'))}</small></td><td class="num">${r.cur == null ? '–' : num(r.cur, 1)}</td>
      <td class="num"><input type="number" inputmode="decimal" step="0.5" min="0" data-i="${i}" value="${r.w}" style="width:90px" aria-label="${esc(t('Peso {0}', r.label))}"></td>
      <td><button class="ghost danger" data-del="${i}" title="${esc(t('Rimuovi'))}" aria-label="${esc(t('Rimuovi'))}">✕</button></td></tr>`).join('') + '</tbody>';
  renderSum();
  $('lab-table').querySelectorAll('input').forEach(x => x.oninput = () => { lab[Number(x.dataset.i)]!.w = Number(x.value); save(); renderSum() });
  $('lab-table').querySelectorAll<HTMLElement>('[data-del]').forEach(b => b.onclick = () => { lab.splice(Number(b.dataset.del), 1); save(); render() });
}
function renderSum() { const s = total(); $('lab-sum').innerHTML = t('Totale: <b class="{0}">{1}%</b>. Se non è 100 i pesi vengono normalizzati nel calcolo.', Math.abs(s - 100) > 0.05 ? 'neg' : '', num(s, 1)) }
const components = (): Component[] => lab.filter(r => r.w > 0).map(r => ({chain: r.chain, weight: r.w, label: r.label}));
const METRICS: [string, Metric, (v: Num) => string][] = [['CAGR', 'cagr', v => pct(v)], [t('Volatilità'), 'vol', v => pct(v, 1, false)], ['Sharpe', 'sharpe', v => num(v)], [t('Max drawdown'), 'max_dd', v => pct(v)], [t('Anno peggiore'), 'worst_year', v => pct(v)]];
async function runLab() {
  const card = $('lab-plot').parentElement; busy(card, true);
  try {
    const r = await api<Backtest | Failed>('/api/backtest', {method: 'POST', body: {portfolios: [
      {name: CUR, components: S.comps.map(c => ({chain: c.chain, weight: c.weight, label: c.label}))},
      {name: LAB, components: components()}], rebalance: 'Y', rf: riskFree(), rolls: false, own_only: ownOnly()}});
    if (r.error !== undefined) throw new Error(r.error);
    $('lab-from').textContent = t('dal {0}', fmtDate(r.start));
    forms('lab-plot', ['linee', 'colonne', 'area'], f => f === 'colonne' ? yearColumns('lab-plot', t('Il rendimento di ogni anno solare: a sinistra i pesi attuali, a destra, a righe, il laboratorio.'), r.results, (_, i) => i) : f === 'area' ? drawGap(r) :
      chart('lab-plot', '', r.results.map(s => ({x: r.dates, y: s.index.map(v => (v ?? 0) * 10000), name: shown(s.name), type: 'scatter', mode: 'lines', line: {color: colorFor(s.name), width: 2}, hovertemplate: '%{y:,.0f} €'})), {margin: {l: 56, r: 16, t: 8, b: 30}}));
    $('lab-metrics').innerHTML = `<thead><tr><th></th>${r.results.map(s => `<th class="num"><span class="sw" style="background:${colorFor(s.name)}"></span>${esc(shown(s.name))}</th>`).join('')}</tr></thead><tbody>` +
      METRICS.map(([l, k, f]) => `<tr><td>${l}</td>${r.results.map(s => `<td class="num">${esc(f(s.metrics[k]))}</td>`).join('')}</tr>`).join('') +
      `<tr><td colspan="${r.results.length + 1}" class="small muted">${t('Dal {0}, ribilanciamento annuale', fmtDate(r.start))}${r.warnings.map(w => `<div class="warn">${esc(w)}</div>`).join('') || '<br>'}${limited(r)}${substitutes(r)}</td></tr></tbody>`; mark($('lab-metrics'));
  } catch (e) { $('lab-metrics').innerHTML = `<tr><td class="err">${esc(message(e))}</td></tr>` } finally { busy(card, false) }
}
function drawGap(r: Backtest) { // how far the laboratory is from the current weights
  const [now, next] = r.results as [Backtest['results'][number], Backtest['results'][number]], gap = next.index.map((v, i) => v == null || !now.index[i] ? null : v / now.index[i]! - 1), c = colorFor(next.name);
  const all = gap.filter(v => v != null), end = all.at(-1) ?? 0;
  chart('lab-plot', t('Di quanto il laboratorio vale più (sopra zero) o meno (sotto) dei pesi attuali. Alla fine: {0}.', Math.abs(end) < .0005 ? t('nessuna differenza') : pct(end, 1)),
    [{x: r.dates, y: gap, name: t('Differenza'), type: 'scatter', mode: 'lines', fill: 'tozeroy', fillcolor: soft(c), line: {color: c, width: 2}, hovertemplate: '%{y:+.1%}<extra></extra>'}],
    {showlegend: false, margin: {l: 56, r: 16, t: 8, b: 30}, yaxis: {gridcolor: C.line, tickformat: '+.1~%', zerolinecolor: C.muted, range: [Math.min(-.005, ...all) * 1.1, Math.max(.005, ...all) * 1.1]}});
}
const optional = (id: string, scale = 1) => input(id).value === '' ? null : Number(input(id).value) / scale;
async function runMC() {
  const v = $('mc-fan').closest('.grid'); busy(v, true);
  try {
    const r = await api<MonteCarlo | Failed>('/api/montecarlo', {method: 'POST', body: {
      years: Number(input('mc-years').value) || 10, monthly: Number(input('mc-month').value) || 0, method: select('mc-method').value,
      initial: optional('mc-init'), inflation: (Number(input('mc-infl').value) || 0) / 100, n: 5000, exp_return: optional('mc-ret', 100), exp_vol: optional('mc-vol', 100), own_only: ownOnly(),
      ...(select('mc-alloc').value === 'lab' && {components: components()})}});
    if (r.error !== undefined) throw new Error(r.error);
    drawMC(r);
  } catch (e) { $('mc-note').innerHTML = `<span class="err">${esc(message(e))}</span>` } finally { busy(v, false) }
}
function drawMC(r: MonteCarlo) {
  const now = new Date(), xs = Array.from({length: r.months + 1}, (_, i) => localISO(new Date(now.getFullYear(), now.getMonth() + i, 1)));
  const b = r.bands, band = series(0), fill = (a: number) => band.replace('rgb', 'rgba').replace(')', `,${a})`);
  const line = (y: Num[], more: Trace): Trace => ({x: xs, y, type: 'scatter', line: {width: 0}, hovertemplate: '%{y:,.0f} €', ...more}), edge = {hoverinfo: 'skip', hovertemplate: undefined, showlegend: false};
  forms('mc-fan', ['area', 'tabella'], f => f === 'tabella' ? fanTable(r) : chart('mc-fan', '', [
    line(b['95'], edge), line(b['5'], {...edge, showlegend: true, fill: 'tonexty', fillcolor: fill(0.15), name: t('5–95° percentile')}),
    line(b['75'], edge), line(b['25'], {...edge, showlegend: true, fill: 'tonexty', fillcolor: fill(0.3), name: t('25–75° percentile')}),
    line(b['95'], {name: t('95°'), showlegend: false}), line(b['75'], {name: t('75°'), showlegend: false}), // the tooltip: a row for each edge
    line(b['50'], {line: {color: band, width: 2.5}, name: t('Mediana')}), line(b['25'], {name: t('25°'), showlegend: false}), line(b['5'], {name: t('5°'), showlegend: false}), line(r.invested, {line: {color: C.muted, width: 2, dash: 'dot'}, name: t('Versato')}),
  ], {}));
  const paid = r.invested.at(-1), e = r.histogram.edges, mids = e.slice(0, -1).map((x, i) => (x + e[i + 1]!) / 2);
  const paidLine = {shapes: [{type: 'line', x0: paid, x1: paid, yref: 'paper', y0: 0, y1: 1, line: {color: C.muted, dash: 'dot', width: 2}}],
    annotations: [{x: paid, yref: 'paper', y: 1, text: t('versato'), showarrow: false, xanchor: 'left', font: {color: C.muted}}]};
  let sum = 0; const below = [0, ...r.histogram.counts.map(c => (sum += c) / r.n)];
  forms('mc-hist', ['colonne', 'linee'], f => f === 'linee' ?
    chart('mc-hist', t('Quante simulazioni finiscono sotto ogni valore. Sotto il totale versato: {0}.', pct(r.prob_loss, 1, false)), [{x: e, y: below, type: 'scatter', mode: 'lines', fill: 'tozeroy', fillcolor: soft(band), line: {color: band, width: 2.5}, hovertemplate: t('%{y:.0%} sotto %{x:,.0f} €<extra></extra>')}],
      {hovermode: 'x', yaxis: {gridcolor: C.line, tickformat: '.0%', range: [0, 1.02]}, xaxis: {gridcolor: C.line, tickformat: ',.0f'}, showlegend: false, ...paidLine}) :
    chart('mc-hist', '', [{x: mids, y: r.histogram.counts.map(c => c / r.n), type: 'bar', marker: {color: band, line: {color: C.panel, width: 1}}, name: t('Probabilità'), hovertemplate: '%{x:,.0f} €: %{y:.1%}<extra></extra>'}],
    {hovermode: 'closest', bargap: 0.05, yaxis: {gridcolor: C.line, tickformat: '.0%'}, xaxis: {gridcolor: C.line, tickformat: ',.0f'}, showlegend: false, ...paidLine}));
  const f = r.final;
  facts('mc-kpis', [
    [t('Mediana finale'), eur(f['50'], 0)], [t('Scenario sfavorevole (5%)'), eur(f['5'], 0)], [t('Scenario favorevole (95%)'), eur(f['95'], 0)],
    [t('Versato totale'), eur(paid, 0)], [t('Probabilità di perdere'), pct(r.prob_loss, 1, false)],
    [t('Probabilità di raddoppiare'), pct(r.prob_double, 1, false)], [t('Drawdown tipico lungo il percorso'), pct(r.worst_path_dd, 1), 'neg'],
  ]);
  const used = [num(r.n, 0), r.months, r.history_months, fmtDate(r.history_from), pct(r.hist_cagr), pct(r.hist_vol, 1, false)];
  $('mc-note').textContent = (r.method === 'bootstrap' ? t('{0} simulazioni su {1} mesi. Metodo: blocchi di 6 mesi estratti a caso dallo storico ({2} mesi di storico dal {3}: CAGR {4}, volatilità {5}).', ...used)
    : t('{0} simulazioni su {1} mesi. Metodo: rendimenti lognormali ({2} mesi di storico dal {3}: CAGR {4}, volatilità {5}).', ...used)) +
    (r.inflation ? ' ' + t('Valori in euro di oggi, al netto di un\'inflazione del {0}%.', num(r.inflation * 100, 1)) : '') + ' ' + t('Il passato non garantisce i rendimenti futuri.'); $('mc-note').insertAdjacentHTML('beforeend', `<br>${limited(r)}${substitutes(r)}`); mark($('mc-note').parentElement!);
}
function fanTable(r: MonteCarlo) {
  const MEDIAN = t('Mediana'), last = r.months / 12, at = [1, 2, 3, 5, 10, 15, 20, 25, 30, 35].filter(y => y < last).concat(last), cols: [string, (i: number) => Num][] = [[t('Versato'), i => r.invested[i]], [t('Sfavorevole (5%)'), i => r.bands['5'][i]], ['25%', i => r.bands['25'][i]], [MEDIAN, i => r.bands['50'][i]], ['75%', i => r.bands['75'][i]], [t('Favorevole (95%)'), i => r.bands['95'][i]]];
  instead('mc-fan', t('Quanto potresti avere dopo un certo numero di anni. La percentuale dice quante simulazioni finiscono sotto quella cifra.'),
    `<div class="scroll"><table class="pin"><thead><tr><th>${t('Dopo')}</th>${cols.map(c => `<th class="num">${c[0]}</th>`).join('')}</tr></thead><tbody>${at.map(y =>
      `<tr><td class="nowrap">${y === 1 ? t('1 anno') : t('{0} anni', num(y, 0))}</td>${cols.map(([l, v]) => `<td class="num">${l === MEDIAN ? `<b>${eur(v(y * 12), 0)}</b>` : eur(v(y * 12), 0)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`);
}
