// "Analisi"
import {$, busy, input, message, select} from '../lib/dom';
import {MASK, esc, eur, fmtDate, nf, num, pct, sgn} from '../lib/format';
import {api} from '../lib/api';
import {forms} from '../lib/forms';
import {label, t} from '../lib/lang';
import {bars, chart, heat, instead, strips, yearColumns} from '../lib/panes';
import {S} from '../lib/state';
import {mark} from '../lib/terms';
import {C, CUR, CUR_EQ, DASH, colorFor, shown, soft, swatch, variant} from '../lib/theme';
import {strategyPortfolio} from '../lib/portfolios';
import {limited, substitutes, ownOnly, initPast} from '../lib/substitutes';
import * as UI from '../ui';
import {renderCorr} from './correlation';
import {renderRolling} from './rolling';
import type {Backtest, Component, Correlation, DateMetric, Failed, Metric, Owned, Report} from '../lib/types';
let lastBT: Report | null = null;
function initBenchChecks() {
  const box = (value: string, name: string, on: boolean) => `<label><input type="checkbox" value="${esc(value)}" ${UI.p.ctl['b:' + value] ?? on ? 'checked' : ''}>${swatch(name)}${esc(shown(name))}</label>`;
  const bonds = (S.pf?.positions || []).some(p => p.qty > 0 && p.asset_class === 'Obbligazionario');
  $('b-strats').innerHTML = (bonds ? box('eq', CUR_EQ, true) : '') + S.strats.map(s => box('s:' + s.name, s.name, true)).join('');
  $('b-benchs').innerHTML = S.bench.map(b => box(b.id, b.name, ['world', '6040'].includes(b.id))).join('');
}
const pickBench = (e: Event) => { const x = e.target as HTMLInputElement; UI.p.ctl['b:' + x.value] = x.checked; UI.save(); run() };
async function run() {
  const v = $('v-analisi'); busy(v, true); $('b-warn').innerHTML = '';
  try {
    S.comps = await api<Owned[]>('/api/components');
    const ports: {name: string; components: Component[]; is_benchmark?: boolean}[] = [{name: CUR, components: S.comps.map(c => ({chain: c.chain, weight: c.weight, label: c.label}))}];
    const warn: string[] = [], mine = [...$('b-strats').querySelectorAll<HTMLInputElement>('input:checked')].map(i => i.value);
    if (mine.includes('eq')) ports.push({name: CUR_EQ, components: S.comps.filter(c => c.class !== 'Obbligazionario').map(c => ({chain: c.chain, weight: c.weight, label: c.label}))});
    S.strats.filter(s => mine.includes('s:' + s.name)).forEach(s => { const p = strategyPortfolio(s, warn); if (p.components.length) ports.push(p) });
    const sel = [...$('b-benchs').querySelectorAll<HTMLInputElement>('input:checked')].map(i => i.value);
    S.bench.filter(b => sel.includes(b.id)).forEach(b => ports.push({name: b.name, components: b.components, is_benchmark: true}));
    const cust = input('b-custom').value.trim().toUpperCase();
    if (cust) ports.push({name: cust, components: [{chain: [cust], weight: 1}], is_benchmark: true});
    const r = await api<Backtest | Failed>('/api/backtest', {method: 'POST', body: {portfolios: ports, start: input('b-start').value || null, end: input('b-end').value || null, rebalance: select('b-reb').value, rf: (+input('b-rf').value || 0) / 100,
      band: (+input('b-band').value || 0) / 100, band_rel: (+input('b-bandr').value || 0) / 100, initial: +input('b-init').value || 10000, monthly: +input('b-month').value || 0, inflation: (+input('b-infl').value || 0) / 100, own_only: ownOnly()}});
    if (r.error !== undefined) throw new Error(r.error);
    const money = {initial: +input('b-init').value || 10000, monthly: +input('b-month').value || 0, inflation: +input('b-infl').value || 0};
    v.querySelector<HTMLElement>('.cards')!.hidden = false;
    renderBacktest(lastBT = {...r, warnings: [...warn, ...r.warnings], money});
    api<Correlation>(`/api/correlation?own_only=${ownOnly()}${input('b-start').value && '&start=' + input('b-start').value}`).then(renderCorr).catch(() => {});
  } catch (e) { v.querySelector<HTMLElement>('.cards')!.hidden = true; /* the old numbers would look like the answer */ $('b-warn').innerHTML = `<div class="warn err">${esc(message(e))}</div>` } finally { busy(v, false) }
}
function histNote(r: Report) {
  const n = Object.keys(r.repairs).length;
  return `<p class="note" style="margin:0 0 10px">${limited(r)}${n ? ' ' + t('Corretti salti di prezzo falsi di Yahoo in {0} titoli ({1}).', n, Object.entries(r.repairs).map(([k, v]) => `${esc(k)}: ${v}`).join(', ')) : ''}</p>`;
}
const METRICS: Record<Metric, [label: string, show: (v: number) => string]> & Record<DateMetric, [label: string, show: (v: string) => string]> = {total: [t('Rendimento totale'), pct], cagr: [t('Rendimento medio annuo (CAGR)'), pct], final: [t('Capitale finale'), v => eur(v, 0)], invested: [t('Versato in tutto'), v => eur(v, 0)], irr: [t('IRR annuo con i versamenti'), pct],
  vol: [t('Volatilità annua'), v => pct(v, 1, false)], sharpe: ['Sharpe', v => num(v)], sortino: ['Sortino', v => num(v)],
  max_dd: [t('Drawdown massimo'), pct], dd_peak: [t('Dal picco del'), fmtDate], dd_trough: [t('Al minimo del'), fmtDate], dd_recovery: [t('Recuperato il'), v => v ? fmtDate(v) : t('non ancora')],
  underwater: [t('Più lungo tempo sotto il massimo'), v => t('{0} anni', num(v / 365.25, 1))], ulcer: [t('Indice Ulcer (discese, in media)'), v => pct(v, 1, false)], upi: [t('Rendimento per unità di Ulcer'), v => num(v)], calmar: ['Calmar', v => num(v)],
  best_month: [t('Mese migliore'), pct], worst_month: [t('Mese peggiore'), pct], pos_months: [t('Mesi positivi'), v => pct(v, 0, false)], best_year: [t('Anno migliore'), pct], worst_year: [t('Anno peggiore'), pct],
  rebalances: [t('Ribilanciamenti'), v => num(v, 0)], beta: ['Beta', v => num(v)], corr: [t('Correlazione'), v => num(v)], tracking_error: [t('Tracking error'), v => pct(v, 1, false)],
  excess_cagr: [t('Extra rendimento annuo'), pct], info_ratio: [t('Information ratio'), v => num(v)]};
function renderBacktest(r: Report) {
  $('b-warn').innerHTML = r.warnings.map(w => `<div class="warn">${esc(w)}</div>`).join('') + substitutes(r, true) + histNote(r);
  document.querySelectorAll('#v-analisi [data-from]').forEach(x => x.textContent = t('dal {0}', fmtDate(r.start)));
  const log = input('b-log').checked;
  // a new array each time: Plotly leaves the axes alone when it gets the same one
  const lines = (key: 'wealth' | 'drawdown', fmt: string) => r.results.map(s => ({x: r.dates, y: [...s[key]], name: shown(s.name), type: 'scatter', mode: 'lines',
    line: {color: colorFor(s.name), dash: DASH[variant(s.name)], width: s.name === CUR ? 2.5 : 2}, hovertemplate: fmt}));
  const own = r.money.initial !== 10000 || r.money.monthly, lost = UI.p.hide && own;
  const title = t('Crescita di {0}', r.money.monthly ? t('{0} più {1} al mese', eur(r.money.initial, 0), eur(r.money.monthly, 0)) : eur(r.money.initial, 0));
  $('b-growth-title').textContent = r.money.inflation ? t('{0}, in euro del primo giorno', title) : title;
  forms('b-growth', ['linee', 'barre'], f => {
    input('b-log').closest('label')!.hidden = f === 'barre'; // bars start from zero
    if (f === 'linee') return void chart('b-growth', '', lines('wealth', lost ? MASK : '%{y:,.0f} €'), {yaxis: {type: log ? 'log' : 'linear', gridcolor: C.line, tickformat: ',.0f', showticklabels: !lost}});
    const end = r.results.map(s => ({name: s.name, v: s.wealth.findLast(v => v != null) ?? 0, paid: s.metrics.invested})).sort((a, b) => b.v - a.v), paid = r.money.inflation ? null : end[0]!.paid; // paid is not in euros of the first day
    instead('b-growth', t('Quanto vale ogni portafoglio il {0}, dal più alto.', fmtDate(r.end)) + (paid ? ' ' + t('La tacca è il totale versato.') : ''),
      bars(end.map(s => ({head: swatch(s.name) + esc(shown(s.name)), value: (lost ? MASK : nf(0).format(s.v)) + ' €', to: s.v, color: colorFor(s.name), ...(paid && {mark: [paid, paid] as [number, number]})})), Math.max(end[0]!.v, paid ?? 0)));
  });
  forms('b-dd', ['linee', 'area'], f => {
    if (f === 'linee') return void chart('b-dd', '', lines('drawdown', '%{y:.1%}'), {yaxis: {gridcolor: C.line, tickformat: '.0%', zerolinecolor: C.muted}});
    strips('b-dd', t('Una striscia per portafoglio: più l\'area è larga, più tempo è rimasto sotto il massimo. A destra la discesa più profonda e il periodo più lungo sotto il massimo.'),
      r.results.map(s => ({name: s.name, note: `${pct(s.metrics.max_dd, 1)} · ${t('{0} anni', num((s.metrics.underwater ?? 0) / 365.25, 1))}`,
        traces: [{x: r.dates, y: s.drawdown, type: 'scatter', mode: 'lines', fill: 'tozeroy', fillcolor: soft(colorFor(s.name)), line: {color: colorFor(s.name), width: 1.5}, hovertemplate: '%{y:.1%}'}]})),
      84, {type: 'date'}, {tickformat: '.0%', range: [Math.min(...r.results.flatMap(s => s.drawdown.map(v => v ?? 0))) * 1.05, 0]}, {hoversubplots: 'axis'});
  });
  renderRolling(r);
  forms('b-years', ['colonne', 'tabella', 'punti'], f => {
    if (f === 'colonne') yearColumns('b-years', '', r.results, variant);
    else if (f === 'tabella') yearTable(r); else yearDots(r);
  });
  const M = (UI.keys('rows-metrics') as (Metric | DateMetric)[]).map(k => { const [l, f] = METRICS[k]; return [l, k, f as (v: unknown) => string] as const });
  const signed = new Set<string>(['total', 'cagr', 'irr', 'max_dd', 'best_month', 'worst_month', 'best_year', 'worst_year', 'excess_cagr']);
  $('b-metrics').innerHTML = `<thead><tr><th>${t('Metrica')}</th>${r.results.map(s => `<th class="num">${swatch(s.name)}${esc(shown(s.name))}</th>`).join('')}</tr></thead><tbody>` +
    M.map(([l, k, f]) => `<tr><td>${esc(l)}</td>${r.results.map(s => `<td class="num ${signed.has(k) ? sgn(s.metrics[k] as number | null) : ''}">${esc(s.metrics[k] == null && k !== 'dd_recovery' ? '–' : f(s.metrics[k]))}</td>`).join('')}</tr>`).join('') + '</tbody>';
  const vs = r.results.find(s => s.vs)?.vs;
  $('b-note').textContent = t('Periodo {0} – {1}.', fmtDate(r.start), fmtDate(r.end)) + ' ' + (vs ? t('Beta, correlazione, tracking error ed extra rendimento sono calcolati rispetto a {0}, su rendimenti settimanali.', shown(vs)) : t('Seleziona un benchmark per avere beta e correlazione.'));
  const sc = r.results[0]!.scenarios;
  $('b-scen').innerHTML = `<thead><tr><th>${t('Scenario')}</th>${r.results.map(s => `<th class="num">${esc(shown(s.name))}</th>`).join('')}</tr></thead><tbody>` +
    sc.map((x, i) => `<tr><td><b>${esc(label(x.name))}</b><br><small class="muted">${fmtDate(x.from)} – ${fmtDate(x.to)}</small></td>${r.results.map(s => { const v = s.scenarios[i]!.return; return `<td class="num ${sgn(v)}">${v == null ? t('n.d.') : pct(v, 1)}</td>` }).join('')}</tr>`).join('') + '</tbody>';
  mark($('v-analisi'));
}
function yearTable(r: Report) {
  const of = r.results.map(s => new Map(s.yearly.map(y => [y.year, y.return]))), years = [...new Set(of.flatMap(m => [...m.keys()]))].sort((a, b) => b - a);
  instead('b-years', t('Una riga per anno, dal più recente. Blu guadagno, rosso perdita, colore pieno da 25% in su.'),
    `<div class="scroll"><table class="heat pin"><thead><tr><th>${t('Anno')}</th>${r.results.map(s => `<th class="num">${swatch(s.name)}${esc(shown(s.name))}</th>`).join('')}</tr></thead><tbody>${years.map(y =>
      `<tr><td><b>${y}</b></td>${of.map(m => heat(m.get(y), .25, pct(m.get(y), 1))).join('')}</tr>`).join('')}</tbody></table></div>`);
}
function yearDots(r: Report) {
  strips('b-years', t('Ogni punto è un anno: a sinistra dello zero ha perso. La tacca è l\'anno mediano, le etichette sono l\'anno peggiore e il migliore.'), r.results.map(s => {
    const y = s.yearly.toSorted((a, b) => a.return - b.return), n = y.length, mid = n ? (y[(n - 1) >> 1]!.return + y[n >> 1]!.return) / 2 : null, zero = (l: unknown[]) => l.map(() => 0);
    return {name: s.name, note: t('{0} su {1} in perdita', y.filter(v => v.return < 0).length, n), traces: [
      {x: [mid], y: [0], type: 'scatter', mode: 'markers', marker: {symbol: 'line-ns', size: 26, line: {width: 3, color: C.ink}}, hovertemplate: t('anno mediano: %{x:+.1%}<extra></extra>')},
      {x: y.map(v => v.return), y: zero(y), customdata: y.map(v => v.year), text: y.map((v, i) => i === 0 || i === n - 1 ? String(v.year) : ''), textposition: 'bottom center', textfont: {size: 11, color: C.muted}, type: 'scatter', mode: 'markers+text', cliponaxis: false,
        marker: {color: colorFor(s.name), size: 11, opacity: .65, line: {color: C.panel, width: 1}}, hovertemplate: '%{customdata}: %{x:+.1%}<extra></extra>'}]};
  }), 76, {tickformat: '+.0%', type: 'linear', zeroline: true, zerolinecolor: C.muted}, {range: [-1.3, .8], showticklabels: false, showgrid: false, zeroline: false}, {hovermode: 'closest'});
}

export const load = () => { initBenchChecks(); return run() };
export function init() {
  UI.list('rows-metrics', 'analisi', t('Metriche'), Object.entries(METRICS).map(([k, m]) => [k, m[0], !['irr', 'invested', 'dd_peak', 'dd_trough', 'calmar', 'upi', 'info_ratio'].includes(k)]), () => lastBT && renderBacktest(lastBT),
    {presets: {[t('Essenziale')]: ['cagr', 'final', 'vol', 'max_dd', 'underwater', 'worst_year'], [t('Tutte')]: Object.keys(METRICS)}});
  const bands = () => document.querySelectorAll<HTMLElement>('.band').forEach(x => x.hidden = select('b-reb').value !== 'B'); $('b-reb').addEventListener('change', bands); bands();
  $('b-go').onclick = run; initPast(run);
  $('b-log').onchange = () => lastBT && renderBacktest(lastBT);
  $('b-benchs').onchange = $('b-strats').onchange = pickBench;
}
