// "Movimenti": instruments and transactions
import {$, confirmBtn, toast} from '../lib/dom';
import {amt, esc, fmtDate, localISO, num} from '../lib/format';
import {api, download} from '../lib/api';
import {S, app} from '../lib/state';
import {mark} from '../lib/terms';
import {initAssetDialog, openAsset} from './asset-dialog';
import {initImport} from './import';
import {bindReport, reportBox, unquoted, useSymbol} from './report';
let TXS = [];
export async function load() {
  [S.assets, TXS] = await Promise.all([api('/api/assets'), api('/api/transactions')]);
  const pos = {}; (S.pf?.positions || []).forEach(p => pos[p.id] = p);
  $('a-table').innerHTML = `<thead><tr><th>Titolo</th><th>Simbolo</th><th class="hide-sm">Proxy storico</th><th>Classe / area</th><th class="num">Quantità</th><th class="num">Prezzo</th><th></th></tr></thead><tbody>` +
    S.assets.map(a => `<tr><td class="name"><b title="${esc(a.name)}">${esc(a.name)}</b><small>${esc(a.isin)}</small></td><td>${esc(a.price_source === 'fixed' ? 'fisso' : a.price_source === 'manual' ? 'manuale' : (a.symbol || '').replace('BIT:', 'Borsa It. '))}</td>
      <td class="hide-sm small">${esc(a.proxy_symbol || '')}</td><td class="small">${esc(a.asset_class)} · ${esc(a.area)}<br><span class="muted">${esc(a.region)}</span></td>
      <td class="num">${amt(pos[a.id]?.qty ?? 0, 0)}</td><td class="num">${num(pos[a.id]?.last, 3)}</td>
      <td><button class="ghost" data-edit="${a.id}">Modifica</button></td></tr>`).join('') + '</tbody>';
  $('a-table').querySelectorAll('[data-edit]').forEach(b => b.onclick = () => openAsset(S.assets.find(a => a.id === +b.dataset.edit)));
  $('a-report').innerHTML = reportBox(S.assets.filter(a => unquoted(a)), false); bindReport($('a-report'), useSymbol);
  $('tx-asset').innerHTML = S.assets.map(a => `<option value="${a.id}">${esc(a.name)}</option>`).join('');
  const kind = {BUY: 'Acquisto', SELL: 'Vendita', DIV: 'Dividendo/cedola'};
  $('tx-table').innerHTML = `<thead><tr><th>Data</th><th>Titolo</th><th>Tipo</th><th class="num">Quantità</th><th class="num">Prezzo / importo</th><th class="num hide-sm">Commissioni</th><th class="hide-sm">Nota</th><th></th></tr></thead><tbody>` +
    TXS.map(t => `<tr><td>${fmtDate(t.date)}</td><td class="name"><b>${esc(t.asset_name)}</b></td><td>${kind[t.kind] || esc(t.kind)}</td>
      <td class="num">${t.kind === 'DIV' ? '' : amt(t.quantity, t.quantity % 1 ? 3 : 0)}</td><td class="num">${t.kind === 'DIV' ? amt(t.price, 2) : num(t.price, 4)}</td><td class="num hide-sm">${num(t.fees)}</td>
      <td class="hide-sm small">${t.source ? '<span class="tag">calcolato</span> ' : ''}${esc(t.note)}</td><td style="white-space:nowrap"><button class="ghost" data-tx="${t.id}">Modifica</button><button class="ghost danger" data-txd="${t.id}" aria-label="Elimina">✕</button></td></tr>`).join('') + '</tbody>'; mark($('v-movimenti'));
  $('tx-table').querySelectorAll('[data-tx]').forEach(b => b.onclick = () => editTx(TXS.find(t => t.id === +b.dataset.tx)));
  $('tx-table').querySelectorAll('[data-txd]').forEach(b => b.onclick = () => confirmBtn(b, async () => { await api('/api/transactions/' + b.dataset.txd, {method: 'DELETE'}); toast('Movimento eliminato'); app.changed() }));
}
function editTx(t) {
  $('tx-id').value = t.id; $('tx-asset').value = t.asset_id; $('tx-date').value = t.date; $('tx-kind').value = t.kind;
  $('tx-qty').value = t.quantity; $('tx-price').value = t.price; $('tx-fees').value = t.fees; $('tx-note').value = t.note || '';
  $('tx-save').textContent = 'Salva modifica'; $('tx-cancel').style.display = ''; kindChanged();
  if (t.source) toast('Riga calcolata: se la salvi resta come la scrivi e non si ricalcola più');
  $('tx-form').scrollIntoView({behavior: 'smooth', block: 'center'});
}
function resetTx() { $('tx-form').reset(); $('tx-id').value = ''; $('tx-date').value = localISO(); $('tx-save').textContent = 'Aggiungi'; $('tx-cancel').style.display = 'none'; kindChanged() }
function kindChanged() { $('tx-price-l').firstChild.textContent = $('tx-kind').value === 'DIV' ? 'Importo €' : 'Prezzo' }

export function init() {
  $('tx-date').value = localISO(); initAssetDialog(); initImport();
  $('tx-kind').onchange = kindChanged;
  $('tx-cancel').onclick = resetTx;
  $('tx-form').onsubmit = async e => {
    e.preventDefault();
    const body = {asset_id: +$('tx-asset').value, date: $('tx-date').value, kind: $('tx-kind').value, quantity: +$('tx-qty').value || 0,
      price: +$('tx-price').value || 0, fees: +$('tx-fees').value || 0, note: $('tx-note').value};
    try {
      const id = $('tx-id').value;
      await api('/api/transactions' + (id ? '/' + id : ''), {method: id ? 'PUT' : 'POST', body});
      toast(id ? 'Movimento modificato' : 'Movimento aggiunto'); resetTx(); app.changed();
    } catch (err) { toast('Errore: ' + err.message) }
  };
  $('a-new').onclick = () => openAsset(null);
  document.querySelectorAll('[data-dl]').forEach(b => b.onclick = () => download(b.dataset.dl, b.dataset.name).catch(e => toast('Errore: ' + e.message)));
  $('restore').onchange = async e => {
    const f = e.target.files[0]; if (!f) return;
    try { await api('/api/restore', {method: 'POST', body: await f.text()}); toast('Backup ripristinato'); setTimeout(() => location.reload(), 900) } catch (err) { toast('Errore: ' + err.message) }
    e.target.value = '';
  };
}
