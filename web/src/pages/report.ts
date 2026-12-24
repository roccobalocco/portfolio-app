// Instruments without an automatic price: the user can ask the admin to add them, sending the ISIN and nothing else
import {$, message, toast} from '../lib/dom';
import {esc} from '../lib/format';
import {api, auth} from '../lib/api';
import {S, app} from '../lib/state';
import type {Asset, Ticket} from '../lib/types';
const ISIN = /^[A-Z]{2}[A-Z0-9]{9}\d$/;
export function unquoted(a: {id?: number; isin: string; symbol?: string; price_source?: string}) {
  if (!auth.token || !ISIN.test(a.isin || '') || a.price_source === 'fixed') return false;
  const p = S.pf?.positions.find(x => x.id === a.id);
  return !a.symbol || (a.price_source === 'yahoo' && !!p && p.symbol === a.symbol && !p.quote_time);
}
export const reportBox = (list: {name: string; isin: string}[], open: boolean) => !list.length ? '' : `<details class="warn report" ${open ? 'open' : ''}><summary>Senza prezzo automatico: ${list.length === 1 ? '1 titolo' : list.length + ' titoli'}</summary>
  <p>Puoi chiedere agli admin di aggiungerli. La richiesta è anonima: parte solo l'ISIN, senza nome, quantità o importi.</p>
  <ul class="adm">${list.map(a => `<li><div><b>${esc(a.name)}</b><small>${esc(a.isin)}</small></div>${reportBtn(a.isin)}</li>`).join('')}</ul></details>`;
export const reportBtn = (isin: string) => `<button type="button" data-report="${esc(isin)}" aria-label="Chiedi agli admin ${esc(isin)}">Chiedi agli admin</button><span class="small" role="status"></span>`;
export function bindReport(root: HTMLElement, use: (isin: string, symbol: string) => unknown) {
  root.querySelectorAll<HTMLButtonElement>('[data-report]').forEach(b => b.onclick = async () => {
    const isin = b.dataset.report!, out = b.nextElementSibling!; b.disabled = true;
    try {
      const t = await api<Ticket>('/api/tickets', {method: 'POST', body: {isin}});
      const {symbol} = t;
      if (t.status === 'done' && symbol) {
        out.textContent = 'Gli admin hanno già trovato il simbolo.'; b.textContent = 'Usa ' + symbol; b.removeAttribute('aria-label'); b.disabled = false;
        b.onclick = async () => { b.disabled = true; try { await use(isin, symbol) } catch (e) { toast('Errore: ' + message(e)); b.disabled = false } };
      } else out.textContent = t.status === 'done' ? 'Già gestita: per questo titolo non c\'è un simbolo, usa il prezzo manuale.' : (t.new ? 'Richiesta inviata.' : 'Già chiesto: la richiesta è in attesa.') + ' Riprova tra qualche giorno: se il simbolo è stato trovato potrai usarlo.';
    } catch (e) { out.textContent = 'Errore: ' + message(e); b.disabled = false }
  });
}
export async function useSymbol(isin: string, symbol: string) {
  const a = (await api<Asset[]>('/api/assets')).find(x => x.isin === isin); if (!a) throw new Error('titolo non trovato');
  await api('/api/assets/' + a.id, {method: 'PUT', body: {...a, symbol, price_source: 'yahoo', ...(symbol.startsWith('BIT:') ? {price_mult: 0.01} : {})}}); // Borsa Italiana codes are bonds, priced in %
  toast('Simbolo salvato: ' + symbol); $('imp-out').querySelectorAll<HTMLElement>('[data-report]').forEach(b => { if (b.dataset.report === isin) b.closest('li')?.remove() });
  app.changed();
}
