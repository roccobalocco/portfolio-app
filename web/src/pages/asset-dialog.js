// The dialog of one instrument
import {$, confirmBtn, toast} from '../lib/dom';
import {esc, fmtDate, localISO, num} from '../lib/format';
import {api} from '../lib/api';
import {app} from '../lib/state';
import {bindReport, reportBtn, unquoted} from './report';
function drawAssetReport() { // in the dialog the symbol only fills the fields: the user still presses "Salva"
  const isin = $('af-isin').value.trim().toUpperCase(), a = {...editingAsset, isin, symbol: $('af-symbol').value.trim().toUpperCase(), price_source: $('af-source').value}, box = $('af-report');
  box.hidden = !unquoted(a); if (box.hidden || box.dataset.isin === isin) return;
  box.dataset.isin = isin;
  box.innerHTML = `<div class="adm"><div class="small">Titolo senza prezzo automatico? Chiedi all'admin di aggiungerlo. La segnalazione è anonima: parte solo l'ISIN, senza nome, quantità o importi.</div>${reportBtn(isin)}</div>`;
  bindReport(box, (_, symbol) => { $('af-symbol').value = symbol; $('af-source').value = 'yahoo'; if (symbol.startsWith('BIT:')) $('af-mult').value = '0.01'; drawAssetReport(); $('af-save').focus(); toast('Simbolo inserito: ora premi Salva') });
}
let editingAsset = null;
export async function openAsset(a) {
  editingAsset = a || null;
  $('asset-title').textContent = a ? 'Modifica titolo' : 'Nuovo titolo';
  const f = {name: 'name', isin: 'isin', symbol: 'symbol', proxy: 'proxy_symbol', source: 'price_source', mult: 'price_mult', mprice: 'manual_price',
             accrued: 'accrued', class: 'asset_class', area: 'area', region: 'region', instr: 'instrument', cur: 'currency', notes: 'notes', repl: 'replication', ter: 'ter', tax: 'tax_rate', coupon: 'coupon', freq: 'coupon_freq'};
  const d = a || {price_source: 'yahoo', price_mult: 1, asset_class: 'Azionario', area: 'Sviluppati', instrument: 'ETF', currency: 'EUR', accrued: 0, coupon_freq: 2};
  Object.entries(f).forEach(([k, v]) => $('af-' + k).value = d[v] ?? '');
  $('af-mult').value = String(d.price_mult ?? 1);
  $('af-search').value = a?.isin || ''; $('af-cands').innerHTML = '';
  $('af-del').style.display = a ? '' : 'none';
  $('af-mprices').innerHTML = ''; delete $('af-report').dataset.isin; drawAssetReport();
  if (a && (a.price_source === 'manual' || (a.price_mult ?? 1) !== 1)) {
    const mp = await api(`/api/assets/${a.id}/prices`);
    $('af-mprices').innerHTML = `<h3 style="margin-top:6px">Prezzi manuali registrati</h3>
      <div class="controls"><label>Data<input type="date" id="mp-date" value="${localISO()}"></label><label>Prezzo<input type="number" step="any" id="mp-price"></label><label>Rateo €<input type="number" step="any" id="mp-acc" value="${esc(a.accrued ?? '')}"></label><button type="button" id="mp-add">Registra prezzo</button></div>
      <div class="scroll" style="max-height:180px"><table><tbody>${mp.slice().reverse().map(p => `<tr><td>${fmtDate(p.date)}</td><td class="num">${num(p.price, 3)}</td><td><button type="button" class="ghost danger" data-mpd="${esc(p.date)}">✕</button></td></tr>`).join('')}</tbody></table></div>`;
    $('mp-add').onclick = async () => {
      if (!$('mp-price').value) return;
      try { await api(`/api/assets/${a.id}/price`, {method: 'POST', body: {date: $('mp-date').value, price: +$('mp-price').value, accrued: $('mp-acc').value === '' ? null : +$('mp-acc').value}}) } catch (e) { toast('Errore: ' + e.message); return }
      toast('Prezzo registrato'); $('dlg-asset').close(); app.changed();
    };
    $('af-mprices').querySelectorAll('[data-mpd]').forEach(b => b.onclick = () => confirmBtn(b, async () => { await api(`/api/assets/${a.id}/prices/${b.dataset.mpd}`, {method: 'DELETE'}); $('dlg-asset').close(); app.changed() }));
  }
  $('dlg-asset').showModal();
}


export function initAssetDialog() {
  $('af-close').onclick = () => $('dlg-asset').close();
  ['af-isin', 'af-symbol', 'af-source'].forEach(id => $(id).addEventListener('input', drawAssetReport));
  $('af-source').onchange = () => { if ($('af-source').value === 'manual' && !$('af-proxy').value) $('af-proxy').value = 'IITB.MI' };
  $('af-resolve').onclick = async () => {
    const q = $('af-search').value.trim(); if (!q) return;
    $('af-cands').innerHTML = '<span class="muted small">Ricerca…</span>';
    try {
      const c = await api('/api/resolve?q=' + encodeURIComponent(q) + ($('af-mprice').value ? '&price=' + $('af-mprice').value : ''));
      if (/^[A-Z]{2}[A-Z0-9]{9}\d$/.test(q.toUpperCase()) && !$('af-isin').value) $('af-isin').value = q.toUpperCase();
      drawAssetReport();
      $('af-cands').innerHTML = c.length ? c.map(x => `<button type="button" data-s="${esc(x.symbol)}" data-c="${esc(x.currency)}" data-b="${x.bond ? 1 : ''}" title="${esc(x.desc || '')}">${esc(x.desc ? x.desc : x.symbol)} · ${num(x.last, 3)} ${esc(x.currency)}</button>`).join('') : '<span class="muted small">Nessun risultato: inserisci il simbolo a mano o usa il prezzo manuale.</span>';
      $('af-cands').querySelectorAll('button').forEach(b => b.onclick = () => { $('af-symbol').value = b.dataset.s; $('af-cur').value = b.dataset.c; $('af-source').value = 'yahoo'; drawAssetReport();
        if (b.dataset.b) { $('af-mult').value = '0.01'; $('af-class').value = 'Obbligazionario'; $('af-area').value = 'Obbligazioni'; $('af-instr').value = $('af-instr').value || 'Obbligazione' } });
    } catch (e) { $('af-cands').innerHTML = `<span class="err small">${esc(e.message)}</span>` }
  };
  $('asset-form').onsubmit = async e => {
    e.preventDefault();
    const body = {name: $('af-name').value, isin: $('af-isin').value.trim().toUpperCase(), symbol: $('af-symbol').value.trim().toUpperCase(),
      proxy_symbol: $('af-proxy').value.replace(/\s/g, '').toUpperCase(), price_source: $('af-source').value, price_mult: +$('af-mult').value,
      manual_price: $('af-mprice').value === '' ? null : +$('af-mprice').value, accrued: +$('af-accrued').value || 0,
      asset_class: $('af-class').value, area: $('af-area').value, region: $('af-region').value, instrument: $('af-instr').value,
      currency: $('af-cur').value || 'EUR', notes: $('af-notes').value, replication: $('af-repl').value,
      ter: $('af-ter').value === '' ? null : +$('af-ter').value, tax_rate: $('af-tax').value === '' ? null : +$('af-tax').value, coupon: $('af-coupon').value.trim(), coupon_freq: +$('af-freq').value || 2};
    try {
      await api('/api/assets' + (editingAsset ? '/' + editingAsset.id : ''), {method: editingAsset ? 'PUT' : 'POST', body});
      $('dlg-asset').close(); toast('Titolo salvato'); app.changed();
    } catch (err) { toast('Errore: ' + err.message) }
  };
  $('af-del').onclick = () => confirmBtn($('af-del'), async () => {
    await api('/api/assets/' + editingAsset.id, {method: 'DELETE'}); $('dlg-asset').close(); toast('Titolo eliminato con i suoi movimenti'); app.changed();
  });
}
