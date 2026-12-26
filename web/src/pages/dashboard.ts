// "Riepilogo"
import {$, facts, message, type Fact} from '../lib/dom';
import {amt, esc, eur, eurS, num, pct, sgn} from '../lib/format';
import {api} from '../lib/api';
import {forms, type Form} from '../lib/forms';
import {LOCALE, label, t} from '../lib/lang';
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
    $('updated').textContent = t('Aggiornato {0}', new Date().toLocaleTimeString(LOCALE, {hour: '2-digit', minute: '2-digit'}));
  } catch (e) { $('updated').textContent = t('Errore: {0}', message(e)); return e }
}
export function renderDashboard() {
  const {pf} = S; if (!pf) return;
  const late = pf.late ?? []; $('late').hidden = !late.length;
  $('late').textContent = !late.length ? '' : late.length > 3 ? t('Yahoo Finance non dà prezzi nuovi per {0} titoli. Vedi l\'ultimo prezzo conosciuto o, se manca, quello di acquisto. L\'app riprova al prossimo aggiornamento.', late.length)
    : t('Yahoo Finance non dà prezzi nuovi per {0}. Vedi l\'ultimo prezzo conosciuto o, se manca, quello di acquisto. L\'app riprova al prossimo aggiornamento.', late.join(', '));
  const tot = pf.totals;
  $('h-value').textContent = eur(tot.value);
  $('h-pnl').textContent = `${eurS(tot.pnl)} (${pct(tot.pnl_pct)})`;
  $('h-day').textContent = `${eurS(tot.day_change)} (${pct(tot.day_change_pct)})`;
  const k: Record<string, Fact> = {
    cost: [t('Valore di carico'), eur(tot.cost)], net: [t('Netto se vendi oggi'), eur(tot.net), '', t('stima, dopo le imposte')],
    tax: [t('Imposte stimate'), eur(tot.tax), '', t('le perdite non le riducono')],
    ter: [t('Costo annuo degli ETF'), eur(tot.ter_cost), '', tot.ter_missing ? t('TER da inserire in {0} titoli', tot.ter_missing) : t('già dentro i prezzi')],
    stamp: [t('Bollo annuo stimato'), eur(tot.stamp), '', t('0,2% del valore')],
    accrued: [t('Rateo maturato'), eur(tot.accrued), '', t('escluso dal valore')], gross: [t('Valore con rateo'), eur(tot.value + tot.accrued)],
    realized: [t('Plusvalenze realizzate'), eurS(tot.realized), sgn(tot.realized)], income: [t('Dividendi e cedole incassati'), eur(tot.income), '', S.due.items.length ? t('{0} da confermare', S.due.items.length) : ''],
    n: [t('Posizioni aperte'), tot.n_positions]};
  facts('kpis', UI.keys('kpis').map(x => k[x]!));
  renderRibbon();
  renderPosTable();
  const bars = (id: string, arr: Share[]) => {
    $(id).innerHTML = arr.map(a => `<div class="r"><span title="${esc(a.label)}" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(a.label)}</span>
      <div class="t" title="${esc(eur(a.value))}"><div class="f" style="width:${(a.weight * 100).toFixed(2)}%;background:${series(0)}"></div></div>
      <span class="num">${pct(a.weight, 1, false)}</span></div>`).join('');
  };
  const draw = (id: string, list: Share[], f: Form, head: string) => {
    const arr = list.map(a => ({...a, label: label(a.label)}));
    const parts = arr.filter(a => a.weight > 0).sort((a, b) => b.weight - a.weight); // the server's order, unless a price is negative or missing
    if (f === 'barre' || !parts.length) bars(id, arr); else $(id).innerHTML = f === 'torta' ? pie(parts) : f === 'mappa' ? blocks($(id), parts) : table(arr, head);
  };
  refreshStrategy();
  forms('al-area', ['barre', 'torta', 'tabella'], f => draw('al-area', pf.allocation.area, f, t('Area')));
  forms('al-region', ['barre', 'torta', 'mappa', 'tabella'], f => draw('al-region', pf.allocation.region, f, t('Regione')));
  forms('al-class', ['barre', 'torta', 'tabella'], f => { draw('al-class', pf.allocation.asset_class, f, t('Classe')); draw('al-instr', pf.allocation.instrument, f, t('Strumento')) });
}
const px = (r: Position) => r.price_mult === 0.01 ? 2 : r.last < 20 ? 3 : 2;
type Column = [label: string, cell: (r: Position, max: number) => string, total?: (t: Totals) => string, signed?: 'pnl_pct' | 'pnl' | 'day_change_pct'];
const POS_COLS: Record<string, Column> = { // signed: the value that gives the colour
  name: [t('Titolo'), r => `<b title="${esc(r.name)}">${esc(r.name)}</b><small>${esc(r.price_source === 'fixed' ? t('prezzo fisso') : r.symbol ? r.symbol.replace('BIT:', 'Borsa Italiana ') : t('prezzo manuale'))}</small>`, () => `<b>${t('Totale')}</b>`],
  value: [t('Valore €'), r => `<b>${amt(r.value)}</b>`, t => `<b>${amt(t.value)}</b>`],
  pnl_pct: [t('Var %'), r => pct(r.pnl_pct), t => pct(t.pnl_pct), 'pnl_pct'], pnl: [t('Var €'), r => eurS(r.pnl), t => eurS(t.pnl), 'pnl'],
  day_change_pct: [t('Oggi'), r => pct(r.day_change_pct), t => pct(t.day_change_pct), 'day_change_pct'],
  weight: [t('Peso'), (r, max) => `<div style="display:flex;gap:6px;align-items:center;justify-content:flex-end">${pct(r.weight, 1, false)}<div class="wbar" style="width:${(r.weight / max * 40).toFixed(1)}px"></div></div>`, () => '100%'],
  qty: [t('Quantità'), r => amt(r.qty, r.qty % 1 ? 3 : 0)], avg_price: [t('P.zo medio'), r => num(r.avg_price, px(r) + 1)], last: [t('Prezzo'), r => num(r.last, px(r))],
  cost: [t('Carico €'), r => amt(r.cost), t => amt(t.cost)], accrued: [t('Rateo €'), r => r.accrued ? amt(r.accrued, 2) : '', t => amt(t.accrued, 2)],
  tax: [t('Imposte stimate €'), r => amt(r.tax), t => amt(t.tax)], net: [t('Netto stimato €'), r => amt(r.net), t => amt(t.net)],
  ter: ['TER %', r => num(r.ter)], ter_cost: [t('Costo annuo €'), r => amt(r.ter_cost, 2), t => amt(t.ter_cost, 2)],
  region: [t('Regione'), r => esc(label(r.region))], isin: ['ISIN', r => esc(r.isin)]};
function renderPosTable() {
  const {pf} = S; if (!pf) return;
  const rows = pf.positions.filter(p => p.qty > 0).sort((a, b) => {
    const [x, y] = [a, b].map(p => sortKey === 'region' ? label(p.region) : p[sortKey as keyof Position]);
    return typeof x === 'string' ? sortDir * x.localeCompare(String(y), LOCALE) : sortDir * (Number(x ?? -1e18) - Number(y ?? -1e18));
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
  UI.list('cols-pos', 'dashboard', t('Colonne delle posizioni'), Object.entries(POS_COLS).map(([k, c]) => [k, c[0], narrow() ? ['name', 'value', 'pnl_pct'].includes(k) : !['tax', 'net', 'ter', 'ter_cost', 'region', 'isin'].includes(k)]), () => S.pf && renderPosTable(),
    {locked: ['name'], presets: {[t('Essenziale')]: ['name', 'value', 'pnl_pct'], [t('Completo')]: ['name', 'value', 'pnl_pct', 'pnl', 'day_change_pct', 'weight', 'qty', 'avg_price', 'last', 'cost', 'accrued'], [t('Tasse e costi')]: ['name', 'value', 'pnl', 'tax', 'net', 'ter', 'ter_cost']}});
  UI.list('kpis', 'dashboard', t('Indicatori'), [['cost', t('Valore di carico')], ['net', t('Netto se vendi oggi')], ['tax', t('Imposte stimate')], ['ter', t('Costo annuo degli ETF')], ['income', t('Dividendi e cedole incassati')], ['accrued', t('Rateo maturato'), false], ['gross', t('Valore con rateo'), false], ['realized', t('Plusvalenze realizzate'), false], ['stamp', t('Bollo annuo stimato'), false], ['n', t('Posizioni aperte'), false]], () => S.pf && renderDashboard());
  $('inv-form').onsubmit = invest;
}
