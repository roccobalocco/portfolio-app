// The dialog of one instrument
import {$, button, confirmBtn, dialog, input, message, select, toast} from '../lib/dom';
import {esc, fmtDate, localISO, num} from '../lib/format';
import {api, auth} from '../lib/api';
import {label, stored, t} from '../lib/lang';
import {S, app} from '../lib/state';
import {bindReport, reportBtn, unquoted} from './report';
import type {Asset} from '../lib/types';
let editingAsset: Asset | null = null;
type Details = Partial<Record<'name' | 'instrument' | 'asset_class' | 'area' | 'region', string | null>> & {ter?: number | null};
const mine = new Set<string>(); // fields the person wrote: never filled in for them
let asked = 0;
/** Fills a new instrument; of one that exists only the empty fields. */
function fill(d: Details) {
  const all: [string, string | number | null | undefined, string][] = [['name', d.name, ''], ['instr', d.instrument && label(d.instrument), 'ETF'], ['class', d.asset_class, 'Azionario'], ['area', d.area, 'Sviluppati'], ['region', d.region && label(d.region), ''], ['ter', d.ter, '']];
  for (const [k, v, empty] of all) { const x = input('af-' + k); if (!mine.has(x.id) && !(editingAsset && x.value)) x.value = String(v ?? (editingAsset ? '' : empty)) }
}
async function autofill(symbol: string) {
  const turn = ++asked, say = $('af-auto'); say.textContent = t('Prendo i dati da Yahoo…');
  const d = await api<Details>('/api/details?symbol=' + encodeURIComponent(symbol)).catch((): Details => ({}));
  if (turn !== asked) return; // another result was chosen, or the window was opened again
  if (d.name) fill(d);
  say.textContent = !d.name ? t('Yahoo non ha dato altri dati: completa tu i campi.') : d.asset_class ? t('Campi compilati. Classe, area e regione sono ricavate dal nome o dal Paese: controllale.') : t('Nome e tipo compilati. Scegli tu classe, area e regione.');
}
function drawFx() {
  const c = input('af-cur').value.trim();
  $('af-fx').textContent = !c || c.toUpperCase() === 'EUR' ? '' : t('Quotato in {0}: l\'app converte il prezzo in euro con il cambio di Yahoo Finance. Nei movimenti scrivi quanto hai pagato in euro.', c);
}
const ISIN = /^[A-Z]{2}[A-Z0-9]{9}\d$/;
function useFound(_: string, symbol: string) { // in the dialog the symbol only fills the fields: the user still presses "Salva"
  input('af-symbol').value = symbol; select('af-source').value = 'yahoo'; $('af-cands').innerHTML = '';
  if (symbol.startsWith('BIT:')) select('af-mult').value = '0.01'; else autofill(symbol);
  drawAssetReport(); $('af-save').focus(); toast(t('Simbolo inserito: ora premi Salva'));
}
/** The search found nothing: ask the admins, and what to do meanwhile. A ticker is ambiguous, so the request always goes by ISIN. */
function drawNothing(q: string) {
  const known = ISIN.test(q) ? q : input('af-isin').value.trim().toUpperCase();
  $('af-cands').innerHTML = `<div class="small"><p>${t('<b>Nessun risultato per {0}.</b>', esc(q))} ${auth.token ? t('Puoi chiedere agli admin di aggiungerlo. La richiesta è anonima: parte solo l\'ISIN, senza nome, quantità o importi.') : auth.guest ? t('Per chiedere agli admin di aggiungerlo serve un account.') : ''}</p>
    <p>${t('Intanto puoi usarlo lo stesso: in «Fonte prezzo» scegli «Manuale» e scrivi il prezzo. Per le analisi metti in «Proxy storico extra» il simbolo di un ETF quotato simile, per esempio IITB.MI per i BTP: viene usato anche se non si può misurare quanto è simile, con un avviso.')}</p>
    ${auth.token ? `<div class="adm"><div><label>${t('ISIN da chiedere')}<input id="af-ask" value="${esc(known)}" placeholder="${esc(t('es. IE00BK5BQT80'))}" maxlength="12" autocomplete="off"></label></div><div id="af-ask-go"></div></div>` : ''}</div>`;
  if (!auth.token) return;
  const ask = input('af-ask'), go = $('af-ask-go');
  const draw = () => { go.innerHTML = reportBtn(ask.value.trim().toUpperCase()); bindReport(go, useFound) };
  ask.oninput = () => { input('af-isin').value = ask.value.trim().toUpperCase(); draw() };
  input('af-isin').oninput = () => { if (ask.isConnected) { ask.value = input('af-isin').value.trim(); draw() } }; // the same code in both fields
  ask.onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); go.querySelector('button')!.click() } }; // not "Salva"
  draw();
}
function drawAssetReport() {
  const isin = input('af-isin').value.trim().toUpperCase(), a = {...editingAsset, isin, symbol: input('af-symbol').value.trim().toUpperCase(), price_source: select('af-source').value}, box = $('af-report');
  box.hidden = !!document.getElementById('af-ask') || !unquoted(a); if (box.hidden || box.dataset.isin === isin) return;
  box.dataset.isin = isin;
  box.innerHTML = `<div class="adm"><div class="small">${t('Titolo senza prezzo automatico? Chiedi agli admin di aggiungerlo. La richiesta è anonima: parte solo l\'ISIN, senza nome, quantità o importi.')}</div>${reportBtn(isin)}</div>`;
  bindReport(box, useFound);
}
export async function openAsset(a: Asset | null) {
  editingAsset = a; mine.clear(); asked++; $('af-auto').textContent = '';
  $('asset-title').textContent = a ? t('Modifica titolo') : t('Nuovo titolo');
  const f: Record<string, keyof Asset> = {name: 'name', isin: 'isin', symbol: 'symbol', proxy: 'proxy_symbol', source: 'price_source', mult: 'price_mult', mprice: 'manual_price',
             accrued: 'accrued', class: 'asset_class', area: 'area', region: 'region', instr: 'instrument', cur: 'currency', notes: 'notes', repl: 'replication', ter: 'ter', tax: 'tax_rate', coupon: 'coupon', freq: 'coupon_freq'};
  const d: Partial<Asset> = a || {price_source: 'yahoo', price_mult: 1, asset_class: 'Azionario', area: 'Sviluppati', instrument: 'ETF', currency: 'EUR', accrued: 0, coupon_freq: 2};
  Object.entries(f).forEach(([k, v]) => { const x = String(d[v] ?? ''); input('af-' + k).value = k === 'region' || k === 'instr' ? label(x) : x });
  select('af-mult').value = String(d.price_mult ?? 1);
  input('af-search').value = a?.isin || ''; $('af-cands').innerHTML = ''; drawFx();
  $('af-del').style.display = a ? '' : 'none';
  $('af-mprices').innerHTML = ''; delete $('af-report').dataset.isin; drawAssetReport();
  if (a && (a.price_source === 'manual' || (a.price_mult ?? 1) !== 1)) {
    const mp = await api<{date: string; price: number}[]>(`/api/assets/${a.id}/prices`);
    $('af-mprices').innerHTML = `<h3 style="margin-top:6px">${t('Prezzi manuali registrati')}</h3>
      <div class="controls"><label>${t('Data')}<input type="date" id="mp-date" value="${localISO()}"></label><label>${t('Prezzo')}<input type="number" step="any" id="mp-price"></label><label>${t('Rateo €')}<input type="number" step="any" id="mp-acc" value="${esc(a.accrued ?? '')}"></label><button type="button" id="mp-add">${t('Registra prezzo')}</button></div>
      <div class="scroll" style="max-height:180px"><table><tbody>${mp.slice().reverse().map(p => `<tr><td>${fmtDate(p.date)}</td><td class="num">${num(p.price, 3)}</td><td><button type="button" class="ghost danger" data-mpd="${esc(p.date)}">✕</button></td></tr>`).join('')}</tbody></table></div>`;
    $('mp-add').onclick = async () => {
      if (!input('mp-price').value) return;
      try { await api(`/api/assets/${a.id}/price`, {method: 'POST', body: {date: input('mp-date').value, price: +input('mp-price').value, accrued: input('mp-acc').value === '' ? null : +input('mp-acc').value}}) } catch (e) { toast(t('Errore: {0}', message(e))); return }
      toast(t('Prezzo registrato')); dialog('dlg-asset').close(); app.changed();
    };
    $('af-mprices').querySelectorAll<HTMLElement>('[data-mpd]').forEach(b => b.onclick = () => confirmBtn(b, async () => { await api(`/api/assets/${a.id}/prices/${b.dataset.mpd}`, {method: 'DELETE'}); dialog('dlg-asset').close(); app.changed() }));
  }
  dialog('dlg-asset').showModal();
}

export function initAssetDialog() {
  $('af-close').onclick = () => dialog('dlg-asset').close();
  ['af-isin', 'af-symbol', 'af-source'].forEach(id => $(id).addEventListener('input', drawAssetReport));
  $('asset-form').addEventListener('input', e => { mine.add((e.target as HTMLElement).id); drawFx() });
  $('af-resolve').onclick = async () => {
    const q = input('af-search').value.trim(); if (!q) return;
    $('af-cands').innerHTML = `<span class="muted small">${t('Ricerca…')}</span>`;
    try {
      const c = await api<{symbol: string; currency: string; desc?: string; bond?: boolean; last: number | null}[]>('/api/resolve?q=' + encodeURIComponent(q) + (input('af-mprice').value ? '&price=' + input('af-mprice').value : ''));
      if (ISIN.test(q.toUpperCase()) && !input('af-isin').value) input('af-isin').value = q.toUpperCase();
      if (!c.length) { drawNothing(q.toUpperCase()); drawAssetReport(); return }
      $('af-cands').innerHTML = c.map(x => `<button type="button" data-s="${esc(x.symbol)}" data-c="${esc(x.currency)}" data-b="${x.bond ? 1 : ''}" title="${esc(x.desc || '')}">${esc(x.desc ? x.desc : x.symbol)} · ${num(x.last, 3)} ${esc(x.currency)}</button>`).join('');
      drawAssetReport();
      $('af-cands').querySelectorAll('button').forEach(b => b.onclick = () => { input('af-symbol').value = b.dataset.s!; input('af-cur').value = b.dataset.c!; select('af-source').value = 'yahoo'; drawAssetReport(); drawFx();
        if (!b.dataset.b) { if (!editingAsset) select('af-mult').value = '1'; autofill(b.dataset.s!) } else {
          asked++; $('af-auto').textContent = ''; fill({name: b.title.replace(/ \(Borsa Italiana\)$/, ''), instrument: 'Obbligazione', region: b.dataset.s!.startsWith('BIT:IT000') ? 'Italia (governativo)' : null});
          select('af-mult').value = '0.01'; select('af-class').value = 'Obbligazionario'; select('af-area').value = 'Obbligazioni'; input('af-instr').value = input('af-instr').value || label('Obbligazione') } });
    } catch (e) { $('af-cands').innerHTML = `<span class="err small">${esc(message(e))}</span>` }
  };
  $('asset-form').onsubmit = async e => {
    e.preventDefault();
    const body = {name: input('af-name').value, isin: input('af-isin').value.trim().toUpperCase(), symbol: input('af-symbol').value.trim().toUpperCase(),
      proxy_symbol: input('af-proxy').value.replace(/\s/g, '').toUpperCase(), price_source: select('af-source').value, price_mult: +select('af-mult').value,
      manual_price: input('af-mprice').value === '' ? null : +input('af-mprice').value, accrued: +input('af-accrued').value || 0,
      asset_class: select('af-class').value, area: select('af-area').value, region: stored(input('af-region').value, editingAsset?.region ?? '', [...S.assets.map(a => a.region), ...S.strats.flatMap(s => Object.keys(s.targets))]), instrument: stored(input('af-instr').value, editingAsset?.instrument ?? '', S.assets.map(a => a.instrument)),
      currency: input('af-cur').value || 'EUR', notes: input('af-notes').value, replication: select('af-repl').value,
      ter: input('af-ter').value === '' ? null : +input('af-ter').value, tax_rate: input('af-tax').value === '' ? null : +input('af-tax').value, coupon: input('af-coupon').value.trim(), coupon_freq: +select('af-freq').value || 2};
    const save = button('af-save'); save.disabled = true; // a double click would create it twice
    try {
      await api('/api/assets' + (editingAsset ? '/' + editingAsset.id : ''), {method: editingAsset ? 'PUT' : 'POST', body});
      dialog('dlg-asset').close(); toast(t('Titolo salvato')); app.changed();
    } catch (err) { toast(t('Errore: {0}', message(err))) }
    finally { save.disabled = false }
  };
  $('af-del').onclick = () => confirmBtn($('af-del'), async () => {
    await api('/api/assets/' + editingAsset!.id, {method: 'DELETE'}); dialog('dlg-asset').close(); toast(t('Titolo eliminato con i suoi movimenti')); app.changed();
  });
}
