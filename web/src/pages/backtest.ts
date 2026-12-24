// "Analisi"
import {$, busy, input, message, select} from '../lib/dom';
import {MASK, esc, eur, fmtDate, num, pct, sgn} from '../lib/format';
import {api} from '../lib/api';
import {plot} from '../lib/plot';
import {S} from '../lib/state';
import {mark} from '../lib/terms';
import {C, CUR, CUR_EQ, DASH, FILL, colorFor, swatch, variant} from '../lib/theme';
import {strategyPortfolio} from '../lib/portfolios';
import * as UI from '../ui';
import {renderCorr} from './correlation';
import {renderRolling} from './rolling';
import type {Backtest, Component, Correlation, DateMetric, Failed, Metric, Owned, Report} from '../lib/types';
let lastBT: Report | null = null;
function initBenchChecks() {
  const box = (value: string, name: string, on: boolean) => `<label><input type="checkbox" value="${esc(value)}" ${UI.p.ctl['b:' + value] ?? on ? 'checked' : ''}>${swatch(name)}${esc(name)}</label>`;
  const bonds = (S.pf?.positions || []).some(p => p.qty > 0 && p.asset_class === 'Obbligazionario');
  $('b-strats').innerHTML = (bonds ? box('eq', CUR_EQ, true) : '') + S.strats.map(s => box('s:' + s.name, s.name, true)).join('');
  $('b-benchs').innerHTML = S.bench.map(b => box(b.id, b.name, ['world', '6040'].includes(b.id))).join('');
}
const pickBench = (e: Event) => { const x = e.target as HTMLInputElement; UI.p.ctl['b:' + x.value] = x.checked; UI.save(); run() };
async function run() {
  const v = $('v-analisi'); busy(v, true); $('b-warn').innerHTML = '';
  try {
    S.comps = await api<Owned[]>('/api/components');
    const ports: {name: string; components: Component[]; is_benchmark?: boolean}[] = [{name: 'Attuale', components: S.comps.map(c => ({chain: c.chain, weight: c.weight, label: c.label}))}];
    const warn: string[] = [], mine = [...$('b-strats').querySelectorAll<HTMLInputElement>('input:checked')].map(i => i.value);
    if (mine.includes('eq')) ports.push({name: CUR_EQ, components: S.comps.filter(c => c.class !== 'Obbligazionario').map(c => ({chain: c.chain, weight: c.weight, label: c.label}))});
    S.strats.filter(s => mine.includes('s:' + s.name)).forEach(s => { const p = strategyPortfolio(s, warn); if (p.components.length) ports.push(p) });
    const sel = [...$('b-benchs').querySelectorAll<HTMLInputElement>('input:checked')].map(i => i.value);
    S.bench.filter(b => sel.includes(b.id)).forEach(b => ports.push({name: b.name, components: b.components, is_benchmark: true}));
    const cust = input('b-custom').value.trim().toUpperCase();
    if (cust) ports.push({name: cust, components: [{chain: [cust], weight: 1}], is_benchmark: true});
    const r = await api<Backtest | Failed>('/api/backtest', {method: 'POST', body: {portfolios: ports, start: input('b-start').value || null, end: input('b-end').value || null, rebalance: select('b-reb').value, rf: (+input('b-rf').value || 0) / 100,
      band: (+input('b-band').value || 0) / 100, band_rel: (+input('b-bandr').value || 0) / 100, initial: +input('b-init').value || 10000, monthly: +input('b-month').value || 0, inflation: (+input('b-infl').value || 0) / 100}});
    if (r.error !== undefined) throw new Error(r.error);
    const money = {initial: +input('b-init').value || 10000, monthly: +input('b-month').value || 0, inflation: +input('b-infl').value || 0};
    renderBacktest(lastBT = {...r, warnings: [...warn, ...r.warnings], money});
    api<Correlation>('/api/correlation' + (input('b-start').value ? '?start=' + input('b-start').value : '')).then(renderCorr).catch(() => {});
  } catch (e) { $('b-warn').innerHTML = `<div class="warn err">${esc(message(e))}</div>` } finally { busy(v, false) }
}
function proxyNote(r: Report) {
  const px = r.proxies.filter(x => x.portfolio === 'Attuale' || x.portfolio === 'Laboratorio');
  if (!px.length) return '';
  return `<details class="note" style="margin:6px 0 10px"><summary>Storico allungato con le alternative più vicine: ${px.length} tratti con proxy (clic per i dettagli)</summary>
    <div class="scroll"><table><thead><tr><th>Titolo</th><th>Proxy usato</th><th>Dal</th><th>Al</th></tr></thead><tbody>${px.map(x =>
      `<tr><td class="name"><b>${esc(x.asset)}</b></td><td>${esc(x.proxy)}</td><td>${fmtDate(x.from)}</td><td>${fmtDate(x.to)}</td></tr>`).join('')}</tbody></table></div></details>`;
}
function histNote(r: Report) {
  const n = Object.keys(r.repairs).length;
  return `<p class="note" style="margin:0 0 10px">Storico comune dal ${fmtDate(r.limit.date)}: il limite è ${esc(r.limit.label)}.${n ? ` Corretti salti di prezzo falsi di Yahoo in ${n} titoli (${Object.entries(r.repairs).map(([k, v]) => `${esc(k)}: ${v}`).join(', ')}).` : ''}</p>`;
}
const METRICS: Record<Metric, [label: string, show: (v: number) => string]> & Record<DateMetric, [label: string, show: (v: string) => string]> = {total: ['Rendimento totale', pct], cagr: ['Rendimento medio annuo (CAGR)', pct], final: ['Capitale finale', v => eur(v, 0)], invested: ['Versato in tutto', v => eur(v, 0)], irr: ['IRR annuo con i versamenti', pct],
  vol: ['Volatilità annua', v => pct(v, 1, false)], sharpe: ['Sharpe', v => num(v)], sortino: ['Sortino', v => num(v)],
  max_dd: ['Drawdown massimo', pct], dd_peak: ['Dal picco del', fmtDate], dd_trough: ['Al minimo del', fmtDate], dd_recovery: ['Recuperato il', v => v ? fmtDate(v) : 'non ancora'],
  underwater: ['Più lungo tempo sotto il massimo', v => num(v / 365.25, 1) + ' anni'], ulcer: ['Indice Ulcer (discese, in media)', v => pct(v, 1, false)], upi: ['Rendimento per unità di Ulcer', v => num(v)], calmar: ['Calmar', v => num(v)],
  best_month: ['Mese migliore', pct], worst_month: ['Mese peggiore', pct], pos_months: ['Mesi positivi', v => pct(v, 0, false)], best_year: ['Anno migliore', pct], worst_year: ['Anno peggiore', pct],
  rebalances: ['Ribilanciamenti', v => num(v, 0)], beta: ['Beta', v => num(v)], corr: ['Correlazione', v => num(v)], tracking_error: ['Tracking error', v => pct(v, 1, false)],
  excess_cagr: ['Extra rendimento annuo', pct], info_ratio: ['Information ratio', v => num(v)]};
function renderBacktest(r: Report) {
  $('b-warn').innerHTML = r.warnings.map(w => `<div class="warn">${esc(w)}</div>`).join('') + proxyNote(r) + histNote(r);
  const log = input('b-log').checked;
  // a new array each time: Plotly leaves the axes alone when it gets the same one
  const lines = (key: 'wealth' | 'drawdown', fmt: string) => r.results.map(s => ({x: r.dates, y: [...s[key]], name: s.name, type: 'scatter', mode: 'lines',
    line: {color: colorFor(s.name), dash: DASH[variant(s.name)], width: s.name === CUR ? 2.5 : 2}, hovertemplate: fmt}));
  const own = r.money.initial !== 10000 || r.money.monthly, lost = UI.p.hide && own;
  $('b-growth-title').textContent = `Crescita di ${eur(r.money.initial, 0)}${r.money.monthly ? ` più ${eur(r.money.monthly, 0)} al mese` : ''}${r.money.inflation ? ', in euro del primo giorno' : ''}`;
  plot('b-growth', lines('wealth', lost ? MASK : '%{y:,.0f} €'), {yaxis: {type: log ? 'log' : 'linear', gridcolor: C.line, tickformat: ',.0f', showticklabels: !lost}});
  plot('b-dd', lines('drawdown', '%{y:.1%}'), {yaxis: {gridcolor: C.line, tickformat: '.0%', zerolinecolor: C.muted}});
  renderRolling(r);
  plot('b-years', r.results.map(s => ({x: s.yearly.map(y => String(y.year)), y: s.yearly.map(y => y.return), name: s.name, type: 'bar',
    marker: {color: colorFor(s.name), pattern: {shape: FILL[variant(s.name)], size: 5, solidity: 0.45}, line: {color: C.panel, width: 1}}, hovertemplate: '%{y:+.1%}'})),
    {barmode: 'group', bargap: 0.25, bargroupgap: 0.08, yaxis: {gridcolor: C.line, tickformat: '+.0%', zerolinecolor: C.muted}, xaxis: {type: 'category', gridcolor: 'rgba(0,0,0,0)'}});
  const M = (UI.keys('rows-metrics') as (Metric | DateMetric)[]).map(k => { const [l, f] = METRICS[k]; return [l, k, f as (v: unknown) => string] as const });
  const signed = new Set<string>(['total', 'cagr', 'irr', 'max_dd', 'best_month', 'worst_month', 'best_year', 'worst_year', 'excess_cagr']);
  $('b-metrics').innerHTML = `<thead><tr><th>Metrica</th>${r.results.map(s => `<th class="num">${swatch(s.name)}${esc(s.name)}</th>`).join('')}</tr></thead><tbody>` +
    M.map(([l, k, f]) => `<tr><td>${esc(l)}</td>${r.results.map(s => `<td class="num ${signed.has(k) ? sgn(s.metrics[k] as number | null) : ''}">${esc(s.metrics[k] == null && k !== 'dd_recovery' ? '–' : f(s.metrics[k]))}</td>`).join('')}</tr>`).join('') + '</tbody>';
  const vs = r.results.find(s => s.vs)?.vs;
  $('b-note').textContent = `Periodo ${fmtDate(r.start)} – ${fmtDate(r.end)}. ` + (vs ? `Beta, correlazione, tracking error ed extra rendimento sono calcolati rispetto a ${vs}, su rendimenti settimanali.` : 'Seleziona un benchmark per avere beta e correlazione.');
  const sc = r.results[0]!.scenarios;
  $('b-scen').innerHTML = `<thead><tr><th>Scenario</th>${r.results.map(s => `<th class="num">${esc(s.name)}</th>`).join('')}</tr></thead><tbody>` +
    sc.map((x, i) => `<tr><td><b>${esc(x.name)}</b><br><small class="muted">${fmtDate(x.from)} – ${fmtDate(x.to)}</small></td>${r.results.map(s => { const v = s.scenarios[i]!.return; return `<td class="num ${sgn(v)}">${v == null ? 'n.d.' : pct(v, 1)}</td>` }).join('')}</tr>`).join('') + '</tbody>';
  mark($('v-analisi'));
}

export const load = () => { initBenchChecks(); return run() };
export function init() {
  UI.list('rows-metrics', 'analisi', 'Metriche', Object.entries(METRICS).map(([k, m]) => [k, m[0], !['irr', 'invested', 'dd_peak', 'dd_trough', 'calmar', 'upi', 'info_ratio'].includes(k)]), () => lastBT && renderBacktest(lastBT),
    {presets: {Essenziale: ['cagr', 'final', 'vol', 'max_dd', 'underwater', 'worst_year'], Tutte: Object.keys(METRICS)}});
  const bands = () => document.querySelectorAll<HTMLElement>('.band').forEach(x => x.hidden = select('b-reb').value !== 'B'); $('b-reb').addEventListener('change', bands); bands();
  $('b-go').onclick = run;
  $('b-log').onchange = () => lastBT && renderBacktest(lastBT);
  $('b-benchs').onchange = $('b-strats').onchange = pickBench;
}
