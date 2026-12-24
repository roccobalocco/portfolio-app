// Summary: payments to confirm and expected ones
import {$, busy, confirmBtn, message, select, toast} from '../lib/dom';
import {amt, esc, eur, fmtDate, localISO, num} from '../lib/format';
import {api} from '../lib/api';
import {S, app} from '../lib/state';
import {mark} from '../lib/terms';
import * as UI from '../ui';
import {renderDashboard} from './dashboard';
import type {Due, Income} from '../lib/types';
async function loadDue() { // payments that should have arrived: recorded only after the user's confirmation
  try { S.due = await api<Due>('/api/income/due') } catch (e) { $('inc-due').innerHTML = `<p class="err">${esc(message(e))}</p>`; return }
  const n = S.due.items.length; if (S.pf) renderDashboard();
  const again = S.due.skipped ? `<button type="button" class="ghost" id="due-again">Riproponi gli scartati (${S.due.skipped})</button>` : '';
  $('inc-due').innerHTML = !n ? again : UI.p.hide ? `<h4>Da confermare: ${n}</h4><p class="note">Mostra gli importi per confermarli.</p>` : `<h4>Da confermare: ${n}</h4>
    <p class="note">Importi netti stimati: correggili con l'estratto conto. Si registra solo l'incasso, nessun acquisto. Per i dividendi la data è quella di stacco, l'accredito arriva dopo.</p>
    <ul class="due">${S.due.items.map((x, i) => `<li><div><b>${esc(x.name)}</b><small>${esc(x.kind)}, lordo ${eur(x.gross, 2)}</small></div>
      <label>Data<input type="date" value="${x.date}" max="${localISO(new Date())}" data-dd="${i}"></label><label>Netto €<input type="number" step="0.01" min="0.01" value="${x.net}" data-dn="${i}"></label>
      <span><button type="button" data-dok="${i}" aria-label="Conferma ${esc(x.name)}, ${fmtDate(x.date)}">Conferma</button><button type="button" class="ghost" data-dno="${i}" aria-label="Scarta ${esc(x.name)}, ${fmtDate(x.date)}">Scarta</button></span></li>`).join('')}</ul>
    ${n > 1 ? `<button type="button" class="primary" id="due-all">Conferma tutti (${n})</button>` : ''} ${again}`; mark($('inc-due'));
  const box = $('inc-due'), field = (k: string) => box.querySelector<HTMLInputElement>(`[data-${k}]`)!.value;
  const val = (i: number) => ({asset_id: S.due.items[i]!.asset_id, key: S.due.items[i]!.key, date: field(`dd="${i}"`), net: +field(`dn="${i}"`)});
  const send = async (path: string, body: ReturnType<typeof val>[] | {asset_id: number; key: string} | undefined, msg: string, method = 'POST') => {
    if (Array.isArray(body) && body.some(x => !x.date || !(x.net > 0))) return toast('Controlla data e importo: devono essere compilati');
    busy(box, true);
    try { await api('/api/income/' + path, {method, body}); toast(msg); if (path === 'confirm') await app.changed(); await loadDue() } catch (e) { toast('Errore: ' + message(e)) } finally { busy(box, false) }
  };
  box.querySelectorAll<HTMLElement>('[data-dok]').forEach(b => b.onclick = () => send('confirm', [val(+b.dataset.dok!)], 'Incasso registrato'));
  box.querySelectorAll<HTMLElement>('[data-dno]').forEach(b => b.onclick = () => confirmBtn(b, () => { const x = S.due.items[+b.dataset.dno!]!; send('skip', {asset_id: x.asset_id, key: x.key}, 'Incasso scartato') }));
  const all = $('due-all'), back = $('due-again');
  if (all) all.onclick = () => confirmBtn(all, () => send('confirm', S.due.items.map((_, i) => val(i)), 'Incassi registrati'));
  if (back) back.onclick = () => send('skip', undefined, 'Incassi riproposti', 'DELETE');
}
export async function loadIncome() {
  loadDue();
  try {
    const r = await api<Income>('/api/income?months=' + select('inc-months').value);
    $('inc-out').innerHTML = (r.events.length ? `<p>Netto previsto <b>${eur(r.net)}</b> <span class="muted">(lordo ${eur(r.gross)}, rimborsi esclusi)</span></p>
      <div class="scroll" style="max-height:360px"><table><thead><tr><th>Data</th><th>Titolo</th><th class="num">Lordo €</th><th class="num">Netto €</th></tr></thead><tbody>${r.events.map(e =>
        `<tr><td>${fmtDate(e.date)}</td><td class="name"><b>${esc(e.name)}</b><small>${esc(e.kind)}</small></td><td class="num">${amt(e.gross, 2)}</td><td class="num"><b>${amt(e.net, 2)}</b></td></tr>`).join('')}</tbody></table></div>` : '<p class="muted">Nessun incasso previsto nel periodo.</p>') +
      (r.missing.length ? `<div class="warn">Manca la cedola di ${r.missing.map(m => esc(m.name)).join(', ')}: scrivila in Movimenti, "Modifica" sul titolo.</div>` : '') +
      '<p class="note">Le cedole dei BTP vengono dalle condizioni del titolo. I dividendi degli ETF sono una stima: ripetono quelli degli ultimi 12 mesi.</p>'; mark($('inc-out'));
  } catch (e) { $('inc-out').innerHTML = `<p class="err">${esc(message(e))}</p>` }
}
