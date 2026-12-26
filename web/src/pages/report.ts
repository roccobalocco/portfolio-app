// Instruments without an automatic price: the user can ask the admin to add them, sending the ISIN and nothing else
import {$, message, toast} from '../lib/dom';
import {esc} from '../lib/format';
import {api, auth} from '../lib/api';
import {t} from '../lib/lang';
import {S, app} from '../lib/state';
import type {Asset, Ticket} from '../lib/types';
const ISIN = /^[A-Z]{2}[A-Z0-9]{9}\d$/;
export function unquoted(a: {id?: number; isin: string; symbol?: string; price_source?: string}) {
  if (!auth.token || !ISIN.test(a.isin || '') || a.price_source === 'fixed') return false;
  const p = S.pf?.positions.find(x => x.id === a.id);
  return !a.symbol || (a.price_source === 'yahoo' && !!p && p.symbol === a.symbol && !p.quote_time);
}
export const reportBox = (list: {name: string; isin: string}[], open: boolean) => !list.length ? '' : `<details class="warn report" ${open ? 'open' : ''}><summary>${list.length === 1 ? t('Senza prezzo automatico: 1 titolo') : t('Senza prezzo automatico: {0} titoli', list.length)}</summary>
  <p>${t('Puoi chiedere agli admin di aggiungerli. La richiesta è anonima: parte solo l\'ISIN, senza nome, quantità o importi.')}</p>
  <ul class="adm">${list.map(a => `<li><div><b>${esc(a.name)}</b><small>${esc(a.isin)}</small></div>${reportBtn(a.isin)}</li>`).join('')}</ul></details>`;
export const reportBtn = (isin: string) => `<button type="button" data-report="${esc(isin)}" aria-label="${esc(t('Chiedi agli admin {0}', isin))}">${t('Chiedi agli admin')}</button><span class="small" role="status"></span>`;
export function bindReport(root: HTMLElement, use: (isin: string, symbol: string) => unknown) {
  root.querySelectorAll<HTMLButtonElement>('[data-report]').forEach(b => b.onclick = async () => {
    const isin = b.dataset.report!, out = b.nextElementSibling!; b.disabled = true;
    try {
      const ticket = await api<Ticket>('/api/tickets', {method: 'POST', body: {isin}});
      const {symbol} = ticket;
      if (ticket.status === 'done' && symbol) {
        out.textContent = t('Gli admin hanno già trovato il simbolo.'); b.textContent = t('Usa {0}', symbol); b.removeAttribute('aria-label'); b.disabled = false;
        b.onclick = async () => { b.disabled = true; try { await use(isin, symbol) } catch (e) { toast(t('Errore: {0}', message(e))); b.disabled = false } };
      } else out.textContent = ticket.status === 'done' ? t('Già gestita: per questo titolo non c\'è un simbolo, usa il prezzo manuale.') : ticket.new ? t('Richiesta inviata. Riprova tra qualche giorno: se il simbolo è stato trovato potrai usarlo.') : t('Già chiesto: la richiesta è in attesa. Riprova tra qualche giorno: se il simbolo è stato trovato potrai usarlo.');
    } catch (e) { out.textContent = t('Errore: {0}', message(e)); b.disabled = false }
  });
}
export async function useSymbol(isin: string, symbol: string) {
  const a = (await api<Asset[]>('/api/assets')).find(x => x.isin === isin); if (!a) throw new Error(t('titolo non trovato'));
  await api('/api/assets/' + a.id, {method: 'PUT', body: {...a, symbol, price_source: 'yahoo', ...(symbol.startsWith('BIT:') ? {price_mult: 0.01} : {})}}); // Borsa Italiana codes are bonds, priced in %
  toast(t('Simbolo salvato: {0}', symbol)); $('imp-out').querySelectorAll<HTMLElement>('[data-report]').forEach(b => { if (b.dataset.report === isin) b.closest('li')?.remove() });
  app.changed();
}
