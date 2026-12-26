// Summary: desired weights by region and what to buy with new money
import {$, busy, button, confirmBtn, input, message, select, toast} from '../lib/dom';
import {MASK, amt, esc, eur, eurS, num, pct, sgn} from '../lib/format';
import {api} from '../lib/api';
import {label, t} from '../lib/lang';
import {narrow} from '../lib/plot';
import {S} from '../lib/state';
import * as UI from '../ui';
import {renderRibbon} from './ribbon';
import type {BuyPlan, Position, Strategy} from '../lib/types';
// ---- new money without selling
export async function invest(e: Event) {
  e.preventDefault();
  const targets = S.strats[S.picked]?.targets;
  if (!targets) { $('inv-out').innerHTML = `<div class="warn">${t('Salva prima una desiderata in "Strategia": serve per sapere cosa comprare.')}</div>`; return }
  busy($('inv-out'), true);
  try {
    const r = await api<BuyPlan>('/api/invest', {method: 'POST', body: {amount: +input('inv-amount').value, min_order: +input('inv-min').value || 0, targets}}), buy = r.orders.filter(o => o.qty);
    $('inv-out').innerHTML = (buy.length ? `<div class="scroll"><table><thead><tr><th>${t('Compra')}</th><th class="num">${t('Quote')}</th><th class="num">€</th><th class="num">${t('Peso dopo')}</th><th class="num hide-sm">${t('Desiderato')}</th></tr></thead><tbody>${buy.map(o =>
      `<tr><td class="name"><b>${esc(o.name)}</b><small>${t('{0} a {1}', esc(o.symbol || ''), num(o.price, 2))}</small></td><td class="num"><b>${o.qty}</b></td><td class="num">${num(o.amount)}</td><td class="num">${pct(o.after, 1, false)}</td><td class="num hide-sm">${pct(o.target, 1, false)}</td></tr>`).join('')}</tbody></table></div>` : `<p>${t('Con questo importo non si compra nemmeno una quota utile.')}</p>`) +
      `<p class="note">${t('Restano {0} €. Desiderata usata: {1}.', num(r.left), esc(S.strats[S.picked]!.name))} ${(r.full ?? 0) > 1 ? t('Per arrivare ai pesi desiderati senza vendere servirebbero circa {0}.', eur(r.full, 0)) : ''}${r.empty.length ? ' ' + t('Non hai titoli in {0}: quota ripartita sul resto.', esc(r.empty.map(label).join(', '))) : ''} ${t('Commissioni escluse.')}</p>`;
  } catch (x) { $('inv-out').innerHTML = `<p class="err">${esc(message(x))}</p>` } finally { busy($('inv-out'), false) }
}
// ---- strategy: desired weight by region against the current one
let TARGETS: Record<string, number> = {}, stDirty = false;
export function useStrategy(i: number) { S.picked = Math.max(0, Math.min(i, S.strats.length - 1)); TARGETS = S.strats[S.picked]?.targets || {}; stDirty = false; input('st-name').value = S.strats[S.picked]?.name || t('Desiderata') }
async function saveStrategies(list: Strategy[], i: number, msg: string) {
  try { S.strats = await api<Strategy[]>('/api/strategies', {method: 'PUT', body: list}); useStrategy(i); renderStrategy(); renderRibbon(); S.loaded.analisi = false; toast(msg) }
  catch (e) { toast(t('Errore: {0}', message(e))) }
}
export function renderStrategy() {
  $('st-pick').innerHTML = S.strats.map((s, i) => `<option value="${i}">${esc(s.name)}</option>`).join('') || `<option value="0">${t('nessuna salvata')}</option>`; select('st-pick').value = String(S.picked);
  button('st-copy').disabled = button('st-del').disabled = !S.strats.length;
  const g: Record<string, {v: number; items: Position[]}> = {};
  Object.keys(TARGETS).forEach(k => g[k] = {v: 0, items: []});
  S.pf?.positions.filter(p => p.qty > 0).forEach(p => { const x = g[p.region || 'n/d'] ??= {v: 0, items: []}; x.v += p.value; x.items.push(p) });
  const base = Object.entries(g).reduce((a, [k, x]) => a + (k in TARGETS ? x.v : 0), 0);
  const rows = Object.entries(g).sort((a, b) => +(b[0] in TARGETS) - +(a[0] in TARGETS) || b[1].v - a[1].v);
  $('st-table').innerHTML = `<thead><tr><th>${t('Regione')}</th><th class="num hide-sm">${t('Valore €')}</th><th class="num">${t('Attuale')}</th><th class="num">${t('Desiderato %')}</th><th class="num hide-sm">${t('Scarto')}</th><th class="num">${t('Correzione')}</th></tr></thead><tbody>` + rows.map(([k, x]) => {
    const on = k in TARGETS && base > 0, cur = on ? x.v / base : null, d = cur == null ? null : TARGETS[k]! / 100 - cur, e = d == null ? null : d * base;
    return `<tr><td class="name"><b>${esc(label(k))}</b><small>${esc(x.items.map(p => (p.symbol || p.name).replace('BIT:', '')).join(' + '))}</small></td><td class="num hide-sm">${amt(x.v)}</td><td class="num">${pct(cur, narrow() ? 1 : 2, false)}</td>
      <td class="num"><input type="number" inputmode="decimal" min="0" max="100" step="any" data-target="${esc(k)}" aria-label="${esc(t('Peso desiderato {0}', label(k)))}" value="${esc(TARGETS[k] ?? '')}" style="width:90px;text-align:right"></td>
      <td class="num hide-sm">${d == null ? '–' : pct(d)}</td><td class="num">${e != null ? `<b class="${sgn(e)}">${eurS(e, 0)}</b><br><small class="muted">${x.items.filter(p => p.last).map(p => `${e > 0 ? '+' : ''}${UI.p.hide ? MASK : num(e / (p.last * (p.price_mult || 1)), 1)} ${esc(p.symbol || p.name)}`).join(`<br>${t('o')} `)}</small>` : `<small class="muted">${t('fuori strategia')}</small>`}</td></tr>`;
  }).join('') + '</tbody>';
  const inputs = [...$('st-table').querySelectorAll<HTMLInputElement>('[data-target]')];
  const sum = () => { const s = inputs.reduce((a, i) => a + (+i.value || 0), 0); $('st-sum').innerHTML = t('Totale: {0}', `<b class="${Math.abs(s - 100) > 0.05 ? 'neg' : ''}">${pct(s / 100, 2, false)}</b>`) };
  inputs.forEach(i => i.oninput = () => { stDirty = true; sum() }); sum();
  const read = () => { const t: Record<string, number> = {}; inputs.forEach(i => { if (i.value !== '') t[i.dataset.target!] = +i.value }); return t };
  $('st-name').oninput = () => { stDirty = true };
  $('st-pick').onchange = () => { if (stDirty) toast(t('Modifiche non salvate scartate')); useStrategy(+select('st-pick').value); renderStrategy(); renderRibbon() };
  $('st-save').onclick = () => { const l = [...S.strats]; l[S.picked] = {...l[S.picked], name: input('st-name').value, targets: read()}; saveStrategies(l, S.picked, t('Desiderata salvata')) };
  // the copy takes the weights on screen, so unsaved changes become a new version and the original stays as it was
  $('st-copy').onclick = () => {
    const base = (S.strats[S.picked]!.name + ' (' + t('copia')).slice(0, 35); let n = 1, name: string;
    do { name = base + (n > 1 ? ' ' + n : '') + ')'; n++ } while (S.strats.some(s => s.name.toLowerCase() === name.toLowerCase()));
    saveStrategies([...S.strats, {...S.strats[S.picked], name, targets: read()}], S.strats.length, t('Copia creata'));
  };
  $('st-del').onclick = () => confirmBtn($('st-del'), () => saveStrategies(S.strats.filter((_, i) => i !== S.picked), 0, t('Desiderata eliminata')));
}
/** After new prices, unless the user is writing the weights. */
export const refreshStrategy = () => { if (!$('st-table').contains(document.activeElement) && !stDirty) renderStrategy() };
