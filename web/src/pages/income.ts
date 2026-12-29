// Summary: payments to confirm and expected ones
import {$, busy, confirmBtn, message, select, toast} from '../lib/dom';
import {amt, esc, eur, fmtDate, localISO, num} from '../lib/format';
import {api} from '../lib/api';
import {t} from '../lib/lang';
import {S, app} from '../lib/state';
import {mark} from '../lib/terms';
import * as UI from '../ui';
import {renderDashboard} from './dashboard';
import type {Due, Income} from '../lib/types';
async function loadDue() { // payments that should have arrived: recorded only after the user's confirmation
  let next: Due; try { next = await api<Due>('/api/income/due') } catch (e) { $('inc-due').innerHTML = `<p class="err">${esc(message(e))}</p>`; return }
  const typed = new Map<string, string>(), fields = (f: (x: HTMLInputElement, key: string) => void) => $('inc-due').querySelectorAll<HTMLInputElement>('[data-dd],[data-dn]').forEach(x => {
    const it = S.due.items[+(x.dataset.dd ?? x.dataset.dn)!]; if (it) f(x, `${it.asset_id}:${it.key}:${x.dataset.dd ? 'd' : 'n'}`) });
  fields((x, key) => { if (x.value !== x.defaultValue) typed.set(key, x.value) }); // the corrections of the other payments survive
  S.due = next;
  const n = S.due.items.length; if (S.pf) renderDashboard();
  const again = S.due.skipped ? `<button type="button" class="ghost" id="due-again">${t('Riproponi gli scartati ({0})', S.due.skipped)}</button>` : '';
  $('inc-due').innerHTML = !n ? again : UI.p.hide ? `<h4>${t('Da confermare: {0}', n)}</h4><p class="note">${t('Mostra gli importi per confermarli.')}</p>` : `<h4>${t('Da confermare: {0}', n)}</h4>
    <p class="note">${t('Importi netti stimati: correggili con l\'estratto conto. Si registra solo l\'incasso, nessun acquisto. Per i dividendi la data è quella di stacco, l\'accredito arriva dopo.')}</p>
    <ul class="due">${S.due.items.map((x, i) => `<li><div><b>${esc(x.name)}</b><small>${t('{0}, lordo {1}', esc(x.kind), eur(x.gross, 2))}</small></div>
      <label>${t('Data')}<input type="date" value="${x.date}" max="${localISO(new Date())}" data-dd="${i}"></label><label>${t('Netto €')}<input type="number" step="0.01" min="0.01" value="${x.net}" data-dn="${i}"></label>
      <span><button type="button" data-dok="${i}" aria-label="${esc(t('Conferma {0}, {1}', x.name, fmtDate(x.date)))}">${t('Conferma')}</button><button type="button" class="ghost" data-dno="${i}" aria-label="${esc(t('Scarta {0}, {1}', x.name, fmtDate(x.date)))}">${t('Scarta')}</button></span></li>`).join('')}</ul>
    ${n > 1 ? `<button type="button" class="primary" id="due-all">${t('Conferma tutti ({0})', n)}</button>` : ''} ${again}`; mark($('inc-due'));
  fields((x, key) => { const v = typed.get(key); if (v !== undefined) x.value = v });
  const box = $('inc-due'), field = (k: string) => box.querySelector<HTMLInputElement>(`[data-${k}]`)!.value;
  const val = (i: number) => ({asset_id: S.due.items[i]!.asset_id, key: S.due.items[i]!.key, date: field(`dd="${i}"`), net: +field(`dn="${i}"`)});
  const send = async (path: string, body: ReturnType<typeof val>[] | {asset_id: number; key: string} | undefined, msg: string, method = 'POST') => {
    if (Array.isArray(body) && body.some(x => !x.date || !(x.net > 0))) return toast(t('Controlla data e importo: devono essere compilati'));
    busy(box, true);
    try { await api('/api/income/' + path, {method, body}); toast(msg); if (path === 'confirm') await app.changed(); await loadDue() } catch (e) { toast(t('Errore: {0}', message(e))) } finally { busy(box, false) }
  };
  box.querySelectorAll<HTMLElement>('[data-dok]').forEach(b => b.onclick = () => send('confirm', [val(+b.dataset.dok!)], t('Incasso registrato')));
  box.querySelectorAll<HTMLElement>('[data-dno]').forEach(b => b.onclick = () => confirmBtn(b, () => { const x = S.due.items[+b.dataset.dno!]!; send('skip', {asset_id: x.asset_id, key: x.key}, t('Incasso scartato')) }));
  const all = $('due-all'), back = $('due-again');
  if (all) all.onclick = () => confirmBtn(all, () => send('confirm', S.due.items.map((_, i) => val(i)), t('Incassi registrati')));
  if (back) back.onclick = () => send('skip', undefined, t('Incassi riproposti'), 'DELETE');
}
export async function loadIncome() {
  loadDue();
  try {
    const r = await api<Income>('/api/income?months=' + select('inc-months').value);
    $('inc-out').innerHTML = (r.events.length ? `<p>${t('Netto previsto <b>{0}</b> <span class="muted">(lordo {1}, rimborsi esclusi)</span>', eur(r.net), eur(r.gross))}</p>
      <div class="scroll" style="max-height:360px"><table><thead><tr><th>${t('Data')}</th><th>${t('Titolo')}</th><th class="num">${t('Lordo €')}</th><th class="num">${t('Netto €')}</th></tr></thead><tbody>${r.events.map(e =>
        `<tr><td>${fmtDate(e.date)}</td><td class="name"><b>${esc(e.name)}</b><small>${esc(e.kind)}</small></td><td class="num">${amt(e.gross, 2)}</td><td class="num"><b>${amt(e.net, 2)}</b></td></tr>`).join('')}</tbody></table></div>` : `<p class="muted">${t('Nessun incasso previsto nel periodo.')}</p>`) +
      (r.missing.length ? `<div class="warn">${t('Manca la cedola di {0}: scrivila in Movimenti, "Modifica" sul titolo.', r.missing.map(m => esc(m.name)).join(', '))}</div>` : '') +
      `<p class="note">${t('Le cedole dei BTP vengono dalle condizioni del titolo. I dividendi degli ETF sono una stima: ripetono quelli degli ultimi 12 mesi.')}</p>`; mark($('inc-out'));
  } catch (e) { $('inc-out').innerHTML = `<p class="err">${esc(message(e))}</p>` }
}
