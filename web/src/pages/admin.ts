// "Admin" page: online only, for admins only. People, limits and instruments to add: it never asks for anybody's portfolio.
import {$, button, confirmBtn, input, message, toast} from '../lib/dom';
import {esc} from '../lib/format';
import {api} from '../lib/api';
import {S, app} from '../lib/state';
import type {Ticket, User} from '../lib/types';
const isin = (x: string) => encodeURIComponent(x);
let users: User[] = [], tickets: Ticket[] = [], waiting = 0, readAt = 0; // waiting: requests to handle by hand
const n = (x: number) => new Intl.NumberFormat('it-IT', {useGrouping: 'always'}).format(x);
const when = (s: string | null | undefined) => { const d = new Date(s ?? ''); return s && !isNaN(+d) ? d.toLocaleString('it-IT', {dateStyle: 'short', ...(s.length > 10 && {timeStyle: 'short'})}) : 'mai' };

export function init() { // once, before the app starts: page and links do not exist for the others
  waiting = S.me.tickets || 0;
  const link = (cls: string) => { const a = document.createElement('a'); a.href = '#admin'; a.className = cls; a.innerHTML = 'Admin<span class="badge" hidden></span>'; return a };
  $('more').before(link('extra')); $('more-custom').before(link('')); $('more').insertAdjacentHTML('beforeend', '<span class="badge" hidden></span>');
  document.querySelector('main')!.insertAdjacentHTML('beforeend', `<section class="view" id="v-admin">
    <h2>Admin</h2>
    <p class="muted">Qui gestisci accessi, limiti e titoli da aggiungere. I portafogli delle persone non si vedono mai, nemmeno da questa pagina.</p>
    <article class="card" id="ad-manual-card"><h3 id="ad-manual-h">Richieste da gestire a mano</h3><div id="ad-manual"><p class="muted">Carico…</p></div></article>
    <article class="card"><h3>Utenti</h3>
      <form class="controls" id="ad-new"><label>Email Google della persona<input type="email" id="ad-email" required maxlength="254" autocomplete="off"></label><button class="primary" id="ad-add" disabled>Aggiungi</button></form>
      <div id="ad-users"><p class="muted">Carico…</p></div>
      <p class="note">"Rimuovi" toglie l'accesso, ma i dati della persona restano salvati: se la aggiungi di nuovo li ritrova.</p>
      <p class="note">Il conteggio riparte ogni giorno a mezzanotte UTC.</p>
    </article>
    <article class="card"><details><summary><b id="ad-other-h">Altre richieste</b></summary><div id="ad-other"></div></details></article>
    <button id="ad-reload">Aggiorna questa pagina</button></section>`);
  $('ad-new').onsubmit = add; $('ad-reload').onclick = () => act(button('ad-reload'), load);
  $('ad-users').onclick = userClick; $('ad-manual').onclick = $('ad-other').onclick = ticketClick;
  $('ad-manual').onsubmit = saveSymbol; badge();
  window.addEventListener('hashchange', () => { if (location.hash === '#admin' && Date.now() - readAt > 60000) load() });
}
function badge() {
  const c = waiting + users.filter(u => u.at_limit).length;
  document.querySelectorAll<HTMLElement>('.badge').forEach(b => { b.hidden = !c; b.innerHTML = `${c}<span class="sr"> da gestire</span>` });
}
async function act(b: HTMLButtonElement, fn: () => unknown) { // one action at a time on a button, errors always in words
  b.disabled = true;
  try { await fn() } catch (e) { toast('Errore: ' + message(e)) } finally { b.disabled = false }
}

// ---- data: a section that fails does not hide the other
const failed = (e: unknown) => `<p class="err" role="alert">${esc(message(e))}</p>`;
const loadUsers = () => api<User[]>('/api/admin/users').then(r => { users = r.sort((a, b) => +b.at_limit - +a.at_limit || a.email.localeCompare(b.email)); drawUsers() }, e => { $('ad-users').innerHTML = failed(e) });
const setTickets = (r: Ticket[]) => { tickets = r; waiting = r.filter(t => t.status === 'manual').length; drawTickets(); badge() };
const loadTickets = () => api<Ticket[]>('/api/admin/tickets').then(setTickets, e => { $('ad-manual').innerHTML = failed(e) });
export const load = () => { readAt = Date.now(); return Promise.all([loadUsers(), loadTickets()]) };
const retry = () => api<Ticket[]>('/api/admin/tickets/retry', {method: 'POST'}).then(setTickets);
export function start() { // in the background when the app opens: once per session it also tries the open requests again
  readAt = Date.now(); loadUsers();
  let done: string | null = null; try { done = sessionStorage.getItem('admin-retry'); sessionStorage.setItem('admin-retry', '1') } catch {}
  (done ? loadTickets() : retry().catch(loadTickets));
}

// ---- people
const userRow = (u: User) => {
  const mine = u.email === S.me.email, off = mine ? 'disabled title="Non puoi cambiare il tuo accesso"' : '', on = u.status === 'active', who = esc(u.email);
  return `<li class="r ${u.at_limit ? 'full' : ''}" data-user="${who}"><div><b>${who}</b> ${[mine && 'tu', u.role === 'admin' && 'admin', u.status === 'blocked' && 'bloccato', (!u.role || !u.status) && 'dati incompleti: non può entrare'].filter(Boolean).map(t => `<span class="tag">${t}</span>`).join(' ')}${u.at_limit ? ' <span class="tag alert">Limite raggiunto</span>' : ''}
      <small>Oggi ${n(u.used)} richieste su ${n(u.limit)} · ultimo accesso: ${when(u.last_seen)}</small></div>
    <label>Ruolo<select data-f="role" ${off}><option value="user">utente</option><option value="admin" ${u.role === 'admin' ? 'selected' : ''}>admin</option></select></label>
    <label>Limite al giorno<input type="number" data-f="daily" min="1" max="5000" step="1" inputmode="numeric" value="${u.daily ?? ''}" placeholder="${u.daily == null ? n(u.limit) : 'normale'}" title="Da 1 a 5.000. Vuoto = limite normale"></label>
    <span><button data-do="save" aria-label="Salva ruolo e limite di ${who}">Salva</button><button data-do="reset" class="${u.at_limit ? 'primary' : ''}" aria-label="Azzera il conteggio di ${who}">Azzera conteggio</button>
      <button data-do="block" ${off} aria-label="${on ? 'Blocca' : 'Sblocca'} ${who}">${on ? 'Blocca' : 'Sblocca'}</button><button data-do="remove" class="danger" ${off} aria-label="Rimuovi ${who}">Rimuovi</button></span></li>`;
};
function drawUsers() { $('ad-users').innerHTML = `<ul class="adm">${users.map(userRow).join('')}</ul>`; button('ad-add').disabled = false; badge() }
const path = (u: {email: string}) => '/api/admin/users/' + encodeURIComponent(u.email);
const put = (u: Partial<User> & {email: string}, change: Partial<User>) => api<User>(path(u), {method: 'PUT', body: {role: u.role || 'user', status: u.status || 'blocked', // the server wants the whole row
  daily: u.daily == null ? null : Math.min(5000, Math.max(1, u.daily)), ...change}});
function userClick(e: Event) {
  const b = (e.target as Element).closest<HTMLButtonElement>('[data-do]'); if (!b) return;
  const li = b.closest('li')!, i = users.findIndex(u => u.email === li.dataset.user), u = users[i]!, what = b.dataset.do;
  const swap = (row: User, msg: string) => { users[i] = row; li.outerHTML = userRow(row); badge(); toast(msg); [...$('ad-users').querySelectorAll('li')].find(x => x.dataset.user === row.email)?.querySelector<HTMLElement>(`[data-do=${what}]`)?.focus() }; // only this row: what is typed in the others stays
  if (what === 'remove') return confirmBtn(b, () => act(b, async () => { await api(path(u), {method: 'DELETE'}); users.splice(i, 1); li.remove(); badge(); toast('Accesso tolto: i suoi dati restano salvati') }));
  act(b, async () => {
    if (what === 'block') return swap(await put(u, {status: u.status === 'active' ? 'blocked' : 'active'}), u.status === 'active' ? 'Persona bloccata' : 'Persona sbloccata');
    if (what === 'reset') { await api(path(u) + '/reset', {method: 'POST'}); return swap({...u, used: 0, at_limit: u.limit <= 0}, 'Conteggio azzerato') }
    const d = li.querySelector<HTMLInputElement>('[data-f=daily]')!; if (!d.reportValidity()) return;
    swap(await put(u, {role: li.querySelector<HTMLSelectElement>('[data-f=role]')!.value, daily: d.value === '' ? null : +d.value}), 'Salvato');
  });
}
function add(e: Event) {
  e.preventDefault(); const email = input('ad-email').value.trim().toLowerCase();
  if (users.some(u => u.email === email)) return toast('È già nell\'elenco');
  act(button('ad-add'), async () => { users.unshift(await put({email}, {status: 'active'})); input('ad-email').value = ''; drawUsers(); toast('Ora può entrare con il suo account Google') });
}

// ---- instruments somebody asked for: only the ISIN is known, not who asked
function drawTickets() {
  const manual = tickets.filter(t => t.status === 'manual'), other = tickets.filter(t => t.status !== 'manual');
  const info = (t: Ticket) => `<small>Chiesto: ${when(t.created)} · tentativi: ${n(t.tries || 0)} · ultimo: ${when(t.last_try)}</small>`;
  const del = (t: Ticket) => `<button type="button" data-del="${esc(t.isin)}" class="danger" aria-label="Elimina la richiesta ${esc(t.isin)}">Elimina</button>`;
  const typed: Record<string, string> = Object.fromEntries([...$('ad-manual').querySelectorAll('form')].map(f => [f.dataset.isin, f.querySelector('input')!.value])), at = document.activeElement?.closest<HTMLElement>('#ad-manual form')?.dataset.isin; // the answer may arrive while the admin is writing
  $('ad-manual-card').classList.toggle('todo', !!manual.length); $('ad-manual-h').textContent = 'Richieste da gestire a mano' + (manual.length ? `: ${manual.length}` : '');
  $('ad-manual').innerHTML = manual.length ? `<p>L'app non ha trovato questi titoli da sola. Scrivi il simbolo di Yahoo Finance: chi li ha chiesti potrà usarlo.</p><ul class="adm">${manual.map(t => `<li class="r"><div><b>${esc(t.isin)}</b>${info(t)}</div>
    <form data-isin="${esc(t.isin)}"><label>Simbolo Yahoo<input required maxlength="20" placeholder="es. VWCE.DE" autocapitalize="characters" autocomplete="off" aria-label="Simbolo Yahoo per ${esc(t.isin)}"></label><button class="primary">Salva</button>${del(t)}</form></li>`).join('')}</ul>` : '<p class="muted">Niente da fare.</p>';
  $('ad-manual').querySelectorAll('form').forEach(f => { const x = f.querySelector('input')!; x.value = typed[f.dataset.isin!] || ''; if (f.dataset.isin === at) x.focus() });
  const open = other.filter(t => t.status === 'open').length;
  $('ad-other-h').textContent = `Altre richieste: ${open} in attesa, ${other.length - open} fatte`;
  $('ad-other').innerHTML = `<p class="note">Quelle in attesa vengono riprovate da sole quando apri l'app, al massimo una volta al giorno. Dopo alcuni tentativi passano tra quelle da gestire a mano.</p>` + (open ? '<button type="button" data-retry>Riprova adesso</button>' : '') +
    `<ul class="adm">${other.map(t => `<li class="r"><div><b>${esc(t.isin)}</b> <span class="tag">${t.status === 'done' ? 'fatta' : 'in attesa'}</span> ${esc(t.symbol || '')}${info(t)}</div>${del(t)}</li>`).join('')}</ul>`;
}
function ticketClick(e: Event) {
  const b = (e.target as Element).closest('button'); if (!b) return;
  if ('retry' in b.dataset) act(b, async () => { await retry(); toast('Richieste riprovate') });
  const gone = b.dataset.del;
  if (gone) confirmBtn(b, () => act(b, async () => { await api('/api/admin/tickets/' + isin(gone), {method: 'DELETE'}); toast('Richiesta eliminata'); setTickets(tickets.filter(t => t.isin !== gone)) }));
}
function saveSymbol(e: Event) {
  e.preventDefault(); const f = e.target as HTMLFormElement;
  act(f.querySelector<HTMLButtonElement>('.primary')!, async () => {
    await api('/api/admin/tickets/' + isin(f.dataset.isin!), {method: 'PUT', body: {symbol: f.querySelector('input')!.value.trim().toUpperCase()}});
    toast('Simbolo salvato'); await loadTickets();
  });
}
