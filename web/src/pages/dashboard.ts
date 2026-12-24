// "Riepilogo"
import {$, facts, message, type Fact} from '../lib/dom';
import {amt, esc, eur, eurS, num, pct, sgn} from '../lib/format';
import {api} from '../lib/api';
import {forms, type Form} from '../lib/forms';
import {narrow} from '../lib/plot';
import {blocks, pie, table} from '../lib/shapes';
import {S} from '../lib/state';
import {mark} from '../lib/terms';
import {series} from '../lib/theme';
import * as onboarding from '../onboarding';
import * as UI from '../ui';
import {renderRibbon} from './ribbon';
import {drawMe} from '../me';
import {invest, refreshStrategy, useStrategy} from './strategy';
import type {Portfolio, Position, Share, Totals} from '../lib/types';
let sortKey = 'value', sortDir = -1;
/** S.pf stays the same object when nothing changed, and nothing is drawn again. */
export async function loadPortfolio(answer = api<Portfolio>('/api/portfolio')) {
  try {
    const next = await answer, text = (pf: Portfolio | null) => JSON.stringify({...pf, updated: ''});
    if (text(next) !== text(S.pf)) { S.pf = next; renderDashboard(); drawMe() }
    onboarding.update(next);
    $('updated').textContent = 'Aggiornato ' + new Date().toLocaleTimeString('it-IT', {hour: '2-digit', minute: '2-digit'});
  } catch (e) { $('updated').textContent = 'Errore: ' + message(e); return e }
}
export function renderDashboard() {
  const {pf} = S; if (!pf) return;
  const late = pf.late ?? []; $('late').hidden = !late.length;
  $('late').textContent = late.length ? `Yahoo Finance non dà prezzi nuovi per ${late.length > 3 ? late.length + ' titoli' : late.join(', ')}. Vedi l'ultimo prezzo conosciuto o, se manca, quello di acquisto. L'app riprova al prossimo aggiornamento.` : '';
  const t = pf.totals;
  $('h-value').textContent = eur(t.value);
  $('h-pnl').textContent = `${eurS(t.pnl)} (${pct(t.pnl_pct)})`;
  $('h-day').textContent = `${eurS(t.day_change)} (${pct(t.day_change_pct)})`;
  const k: Record<string, Fact> = {
    cost: ['Valore di carico', eur(t.cost)], net: ['Netto se vendi oggi', eur(t.net), '', 'stima, dopo le imposte'],
    tax: ['Imposte stimate', eur(t.tax), '', 'le perdite non le riducono'],
    ter: ['Costo annuo degli ETF', eur(t.ter_cost), '', t.ter_missing ? `TER da inserire in ${t.ter_missing} titoli` : 'già dentro i prezzi'],
    stamp: ['Bollo annuo stimato', eur(t.stamp), '', '0,2% del valore'],
    accrued: ['Rateo maturato', eur(t.accrued), '', 'escluso dal valore'], gross: ['Valore con rateo', eur(t.value + t.accrued)],
    realized: ['Plusvalenze realizzate', eurS(t.realized), sgn(t.realized)], income: ['Dividendi e cedole incassati', eur(t.income), '', S.due.items.length ? `${S.due.items.length} da confermare` : ''],
    n: ['Posizioni aperte', t.n_positions]};
  facts('kpis', UI.keys('kpis').map(x => k[x]!));
  renderRibbon();
  renderPosTable();
  const bars = (id: string, arr: Share[]) => {
    $(id).innerHTML = arr.map(a => `<div class="r"><span title="${esc(a.label)}" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(a.label)}</span>
      <div class="t" title="${esc(eur(a.value))}"><div class="f" style="width:${(a.weight * 100).toFixed(2)}%;background:${series(0)}"></div></div>
      <span class="num">${pct(a.weight, 1, false)}</span></div>`).join('');
  };
  const draw = (id: string, arr: Share[], f: Form, head: string) => {
    const parts = arr.filter(a => a.weight > 0).sort((a, b) => b.weight - a.weight); // the server's order, unless a price is negative or missing
    if (f === 'barre' || !parts.length) bars(id, arr); else $(id).innerHTML = f === 'torta' ? pie(parts) : f === 'mappa' ? blocks($(id), parts) : table(arr, head);
  };
  refreshStrategy();
  forms('al-area', ['barre', 'torta', 'tabella'], f => draw('al-area', pf.allocation.area, f, 'Area'));
  forms('al-region', ['barre', 'torta', 'mappa', 'tabella'], f => draw('al-region', pf.allocation.region, f, 'Regione'));
  forms('al-class', ['barre', 'torta', 'tabella'], f => { draw('al-class', pf.allocation.asset_class, f, 'Classe'); draw('al-instr', pf.allocation.instrument, f, 'Strumento') });
}
const px = (r: Position) => r.price_mult === 0.01 ? 2 : r.last < 20 ? 3 : 2;
type Column = [label: string, cell: (r: Position, max: number) => string, total?: (t: Totals) => string, signed?: 'pnl_pct' | 'pnl' | 'day_change_pct'];
const POS_COLS: Record<string, Column> = { // signed: the value that gives the colour
  name: ['Titolo', r => `<b title="${esc(r.name)}">${esc(r.name)}</b><small>${esc(r.price_source === 'fixed' ? 'prezzo fisso' : r.symbol ? r.symbol.replace('BIT:', 'Borsa Italiana ') : 'prezzo manuale')}</small>`, () => '<b>Totale</b>'],
  value: ['Valore €', r => `<b>${amt(r.value)}</b>`, t => `<b>${amt(t.value)}</b>`],
  pnl_pct: ['Var %', r => pct(r.pnl_pct), t => pct(t.pnl_pct), 'pnl_pct'], pnl: ['Var €', r => eurS(r.pnl), t => eurS(t.pnl), 'pnl'],
  day_change_pct: ['Oggi', r => pct(r.day_change_pct), t => pct(t.day_change_pct), 'day_change_pct'],
  weight: ['Peso', (r, max) => `<div style="display:flex;gap:6px;align-items:center;justify-content:flex-end">${pct(r.weight, 1, false)}<div class="wbar" style="width:${(r.weight / max * 40).toFixed(1)}px"></div></div>`, () => '100%'],
  qty: ['Quantità', r => amt(r.qty, r.qty % 1 ? 3 : 0)], avg_price: ['P.zo medio', r => num(r.avg_price, px(r) + 1)], last: ['Prezzo', r => num(r.last, px(r))],
  cost: ['Carico €', r => amt(r.cost), t => amt(t.cost)], accrued: ['Rateo €', r => r.accrued ? amt(r.accrued, 2) : '', t => amt(t.accrued, 2)],
  tax: ['Imposte stimate €', r => amt(r.tax), t => amt(t.tax)], net: ['Netto stimato €', r => amt(r.net), t => amt(t.net)],
  ter: ['TER %', r => num(r.ter)], ter_cost: ['Costo annuo €', r => amt(r.ter_cost, 2), t => amt(t.ter_cost, 2)],
  region: ['Regione', r => esc(r.region)], isin: ['ISIN', r => esc(r.isin)]};
function renderPosTable() {
  const {pf} = S; if (!pf) return;
  const rows = pf.positions.filter(p => p.qty > 0).sort((a, b) => {
    const x = a[sortKey as keyof Position], y = b[sortKey as keyof Position];
    return typeof x === 'string' ? sortDir * x.localeCompare(String(y)) : sortDir * (Number(x ?? -1e18) - Number(y ?? -1e18));
  });
  const max = Math.max(...rows.map(r => r.weight), 0.0001), cols = UI.keys('cols-pos'), left: Record<string, string> = {name: 'name', region: '', isin: ''};
  const td = (k: string, r: Position | Totals, html: string) => { const s = POS_COLS[k]![3]; return `<td class="${left[k] ?? 'num'} ${s ? sgn(r[s]) : ''}">${html}</td>` };
  $('pos-table').innerHTML = `<thead><tr>${cols.map(k => `<th class="${k in left ? '' : 'num'}" aria-sort="${sortKey === k ? sortDir > 0 ? 'ascending' : 'descending' : 'none'}"><button class="th" data-k="${k}">${POS_COLS[k]![0]}${sortKey === k ? (sortDir > 0 ? ' ▲' : ' ▼') : ''}</button></th>`).join('')}</tr></thead>
    <tbody>${rows.map(r => `<tr>${cols.map(k => td(k, r, POS_COLS[k]![1](r, max))).join('')}</tr>`).join('')}</tbody>
    <tfoot><tr>${cols.map(k => td(k, pf.totals, POS_COLS[k]![2]?.(pf.totals) ?? '')).join('')}</tr></tfoot>`; mark($('pos-table'));
  $('pos-table').querySelectorAll<HTMLElement>('[data-k]').forEach(b => b.onclick = () => {
    const k = b.dataset.k!; if (sortKey === k) sortDir = -sortDir; else { sortKey = k; sortDir = k in left ? 1 : -1 }
    UI.p.ctl.sort = [sortKey, sortDir]; UI.save(); renderPosTable(); $('pos-table').querySelector<HTMLElement>(`[data-k="${k}"]`)?.focus();
  });
}

export function init() {
  if (Array.isArray(UI.p.ctl.sort)) [sortKey, sortDir] = UI.p.ctl.sort;
  useStrategy(0);
  UI.list('cols-pos', 'dashboard', 'Colonne delle posizioni', Object.entries(POS_COLS).map(([k, c]) => [k, c[0], narrow() ? ['name', 'value', 'pnl_pct'].includes(k) : !['tax', 'net', 'ter', 'ter_cost', 'region', 'isin'].includes(k)]), () => S.pf && renderPosTable(),
    {locked: ['name'], presets: {Essenziale: ['name', 'value', 'pnl_pct'], Completo: ['name', 'value', 'pnl_pct', 'pnl', 'day_change_pct', 'weight', 'qty', 'avg_price', 'last', 'cost', 'accrued'], 'Tasse e costi': ['name', 'value', 'pnl', 'tax', 'net', 'ter', 'ter_cost']}});
  UI.list('kpis', 'dashboard', 'Indicatori', [['cost', 'Valore di carico'], ['net', 'Netto se vendi oggi'], ['tax', 'Imposte stimate'], ['ter', 'Costo annuo degli ETF'], ['income', 'Dividendi e cedole incassati'], ['accrued', 'Rateo maturato', false], ['gross', 'Valore con rateo', false], ['realized', 'Plusvalenze realizzate', false], ['stamp', 'Bollo annuo stimato', false], ['n', 'Posizioni aperte', false]], () => S.pf && renderDashboard());
  $('inv-form').onsubmit = invest;
}
