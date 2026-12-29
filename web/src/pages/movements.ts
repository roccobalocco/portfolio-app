// "Movimenti": instruments and transactions
import {$, button, confirmBtn, form, input, message, select, toast} from '../lib/dom';
import {amt, esc, fmtDate, localISO, num} from '../lib/format';
import {api} from '../lib/api';
import {label, t} from '../lib/lang';
import {S, app} from '../lib/state';
import {mark} from '../lib/terms';
import {initAssetDialog, openAsset} from './asset-dialog';
import {initImport} from './import';
import {bindReport, reportBox, unquoted, useSymbol} from './report';
import type {Asset, Position, Transaction} from '../lib/types';
let TXS: Transaction[] = [];
const NOTES = ['importato dal broker', 'Esempio', 'Incasso netto', 'Saldo iniziale (calcolato)', 'Rettifica da estratto (calcolata)']; // written by the server: any other note is the user's
const note = (x = '') => NOTES.includes(x) ? label(x) : x;
export async function load() {
  [S.assets, TXS] = await Promise.all([api<Asset[]>('/api/assets'), api<Transaction[]>('/api/transactions')]);
  const pos: Record<number, Position> = {}; (S.pf?.positions || []).forEach(p => pos[p.id] = p);
  $('a-table').innerHTML = `<thead><tr><th>${t('Titolo')}</th><th>${t('Simbolo')}</th><th class="hide-sm">${t('Proxy storico')}</th><th>${t('Classe / area')}</th><th class="num">${t('Quantità')}</th><th class="num">${t('Prezzo')}</th><th></th></tr></thead><tbody>` +
    S.assets.map(a => `<tr><td class="name"><b title="${esc(a.name)}">${esc(a.name)}</b><small>${esc(a.isin)}</small></td><td>${esc(a.price_source === 'fixed' ? t('fisso') : a.price_source === 'manual' ? t('manuale') : (a.symbol || '').replace('BIT:', 'Borsa It. '))}</td>
      <td class="hide-sm small">${esc(a.proxy_symbol || '')}</td><td class="small">${esc(label(a.asset_class))} · ${esc(label(a.area))}<br><span class="muted">${esc(label(a.region))}</span></td>
      <td class="num">${amt(pos[a.id]?.qty ?? 0, 0)}</td><td class="num">${num(pos[a.id]?.last, 3)}</td>
      <td><button class="ghost" data-edit="${a.id}">${t('Modifica')}</button></td></tr>`).join('') + '</tbody>';
  $('a-table').querySelectorAll<HTMLElement>('[data-edit]').forEach(b => b.onclick = () => openAsset(S.assets.find(a => a.id === +b.dataset.edit!) ?? null));
  $('a-report').innerHTML = reportBox(S.assets.filter(a => unquoted(a)), false); bindReport($('a-report'), useSymbol);
  const chosen = select('tx-asset').value; // the form may be half written: another security would be saved without a sign
  $('tx-asset').innerHTML = S.assets.map(a => `<option value="${a.id}">${esc(a.name)}</option>`).join('');
  if (S.assets.some(a => String(a.id) === chosen)) select('tx-asset').value = chosen;
  kindChanged();
  const kind: Record<string, string> = {BUY: t('Acquisto'), SELL: t('Vendita'), DIV: t('Dividendo/cedola')};
  $('tx-table').innerHTML = `<thead><tr><th>${t('Data')}</th><th>${t('Titolo')}</th><th>${t('Tipo')}</th><th class="num">${t('Quantità')}</th><th class="num">${t('Prezzo / importo')}</th><th class="num hide-sm">${t('Commissioni')}</th><th class="hide-sm">${t('Nota')}</th><th></th></tr></thead><tbody>` +
    TXS.map(x => `<tr><td>${fmtDate(x.date)}</td><td class="name"><b>${esc(x.asset_name)}</b></td><td>${kind[x.kind] || esc(x.kind)}</td>
      <td class="num">${x.kind === 'DIV' ? '' : amt(x.quantity, x.quantity % 1 ? 3 : 0)}</td><td class="num">${x.kind === 'DIV' ? amt(x.price, 2) : num(x.price, 4)}</td><td class="num hide-sm">${num(x.fees)}</td>
      <td class="hide-sm small">${x.source ? `<span class="tag">${t('calcolato')}</span> ` : ''}${esc(note(x.note))}</td><td style="white-space:nowrap"><button class="ghost" data-tx="${x.id}">${t('Modifica')}</button><button class="ghost danger" data-txd="${x.id}" aria-label="${esc(t('Elimina'))}">✕</button></td></tr>`).join('') + '</tbody>'; mark($('v-movimenti'));
  $('tx-table').querySelectorAll<HTMLElement>('[data-tx]').forEach(b => b.onclick = () => editTx(TXS.find(t => t.id === +b.dataset.tx!)!));
  $('tx-table').querySelectorAll<HTMLElement>('[data-txd]').forEach(b => b.onclick = () => confirmBtn(b, async () => { await api('/api/transactions/' + b.dataset.txd, {method: 'DELETE'}); toast(t('Movimento eliminato')); app.changed() }));
}
function editTx(x: Transaction) {
  input('tx-id').value = String(x.id); select('tx-asset').value = String(x.asset_id); input('tx-date').value = x.date; select('tx-kind').value = x.kind;
  input('tx-qty').value = String(x.quantity); input('tx-price').value = String(x.price); input('tx-fees').value = String(x.fees); input('tx-note').value = note(x.note);
  $('tx-save').textContent = t('Salva modifica'); $('tx-cancel').style.display = ''; kindChanged();
  if (x.source) toast(t('Riga calcolata: se la salvi resta come la scrivi e non si ricalcola più'));
  $('tx-form').scrollIntoView({behavior: 'smooth', block: 'center'});
}
function resetTx() { form('tx-form').reset(); input('tx-id').value = ''; input('tx-date').value = localISO(); $('tx-save').textContent = t('Aggiungi'); $('tx-cancel').style.display = 'none'; kindChanged() }
function kindChanged() { $('tx-price-l').firstChild!.textContent = select('tx-kind').value === 'DIV' ? t('Importo €') : S.assets.find(a => a.id === +select('tx-asset').value)?.price_mult === .01 ? t('Prezzo %') : t('Prezzo €') }

export function init() {
  input('tx-date').value = localISO(); initAssetDialog(); initImport();
  $('tx-kind').onchange = $('tx-asset').onchange = kindChanged;
  $('tx-cancel').onclick = resetTx;
  $('tx-form').onsubmit = async e => {
    e.preventDefault();
    const id = input('tx-id').value, old = TXS.find(x => String(x.id) === id)?.note, text = input('tx-note').value;
    const body = {asset_id: +select('tx-asset').value, date: input('tx-date').value, kind: select('tx-kind').value, quantity: +input('tx-qty').value || 0,
      price: +input('tx-price').value || 0, fees: +input('tx-fees').value || 0, note: old && text === note(old) ? old : text};
    const save = button('tx-save'); save.disabled = true; // a double click would write it twice
    try {
      await api('/api/transactions' + (id ? '/' + id : ''), {method: id ? 'PUT' : 'POST', body});
      toast(id ? t('Movimento modificato') : t('Movimento aggiunto')); resetTx(); app.changed();
    } catch (err) { toast(t('Errore: {0}', message(err))) }
    finally { save.disabled = false }
  };
  $('a-new').onclick = () => openAsset(null);
  const restore = input('restore');
  restore.onchange = async () => {
    const f = restore.files?.[0]; if (!f) return;
    try { await api('/api/restore', {method: 'POST', body: await f.text()}); toast(t('Backup ripristinato')); setTimeout(() => location.reload(), 900) } catch (err) { toast(t('Errore: {0}', message(err))) }
    restore.value = '';
  };
}
