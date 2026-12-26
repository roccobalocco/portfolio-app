// Use without an account. The portfolio lives in the IndexedDB of this browser and nowhere else: every call takes it to the
// server, which calculates, keeps nothing and gives back the tables that changed (app/guest.py).
import {ApiError, auth, download} from './lib/api';
import {$, confirmBtn, dialog, message, toast} from './lib/dom';
import {fmtDate, num} from './lib/format';
import {t} from './lib/lang';
import {forgetWay} from './lib/accepted';
interface Saved { rev: number; copied: number; copiedOn?: string; tables: Record<string, Record<string, unknown>[]> } // copied: the revision in the last backup
const NAME = 'portafoglio-ospite', STORE = 'dati', KEY = 'portafoglio';
const SAFE = t('I tuoi dati sono ancora in questo browser');
const CALC = ['/api/backtest', '/api/montecarlo', '/api/frontier', '/api/invest', '/api/refresh']; // they change nothing: no need to wait for the others

// ---- storage. The connection is closed every time, so that another window can delete the data
const wait = <T>(r: IDBRequest<T>) => new Promise<T>((ok, no) => { r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error) });
async function store<T>(mode: IDBTransactionMode, fn: (s: IDBObjectStore) => Promise<T>): Promise<T> {
  const open = indexedDB.open(NAME, 1);
  open.onupgradeneeded = () => open.result.createObjectStore(STORE);
  const db = await wait(open);
  try {
    const t = db.transaction(STORE, mode), end = new Promise<void>((ok, no) => { t.oncomplete = () => ok(); t.onabort = () => no(t.error) });
    end.catch(() => {}); // when fn fails first, its error is the one to show
    let out: T;
    try { out = await fn(t.objectStore(STORE)) } catch (e) { try { t.abort() } catch {} throw e }
    await end; return out;
  } finally { db.close() }
}
const read = () => store('readonly', s => wait<Saved | undefined>(s.get(KEY)));
/** Saves only if nobody saved since `rev`: two windows never overwrite each other. */
const write = (rev: number, next: Partial<Saved>) => store('readwrite', async s => {
  const old = await wait<Saved | undefined>(s.get(KEY));
  if (!old || old.rev !== rev) throw new ApiError(t('i dati sono cambiati in un\'altra finestra: ricarica la pagina e riprova'), 409);
  const now = {...old, ...next}; await wait(s.put(now, KEY)); return now;
}).catch(e => { throw e instanceof ApiError ? e : new Error(t('modifica non salvata: questo browser non ha più spazio o non permette di salvare')) });
const inTurn = <T>(fn: () => Promise<T>): Promise<T> => navigator.locks ? navigator.locks.request(NAME, fn) as Promise<T> : fn(); // one change at a time, in all the windows

export const exists = async () => !!await read().catch(() => undefined);
/** False: this browser cannot keep data. */
export async function create() {
  try { await store('readwrite', async s => { if (!await wait(s.get(KEY))) await wait(s.put({rev: 0, copied: 0, tables: {}} satisfies Saved, KEY)) }) } catch { return false }
  navigator.storage?.persist?.().catch(() => {}); // asks the browser not to delete it when space runs low
  return true;
}
async function current() {
  const at = await read();
  if (!at) { location.reload(); return new Promise<never>(() => {}) } // deleted in another window: back to the first page
  return at;
}

// ---- calls
async function send(path: string, method: string, body: BodyInit | null, type?: string): Promise<Response> {
  if (path === '/api/export') return copy();
  const packed = new Response(body), data = await packed.blob(), kind = type ?? (body ? packed.headers.get('Content-Type') ?? '' : '');
  const go = async () => {
    const at = await current();
    const all = new Blob([JSON.stringify({method, url: path, type: kind}), '\n', JSON.stringify(at.tables), '\n', data]);
    const r = await fetch('/api/guest', {method: 'POST', body: all, signal: AbortSignal.timeout(180000)}).catch(() => { throw new Error(`${t('connessione assente o server fermo.')} ${SAFE}`) });
    if (r.status === 429 || r.status === 503) limit((await r.clone().json().catch(() => ({}))).detail); else if (r.ok) limit('');
    if (!r.headers.has('X-Changed')) return r;
    const text = await r.text(), cut = text.indexOf('\n'), rev = at.rev + 1;
    draw(await write(at.rev, {rev, tables: {...at.tables, ...JSON.parse(text.slice(0, cut))}, ...(path === '/api/restore' && {copied: rev})}), path === '/api/import');
    return new Response(text.slice(cut + 1));
  };
  return method === 'GET' || CALC.includes(path) ? go() : inTurn(go);
}
async function copy() { // the tables are the backup already: it works also without connection or beyond the limits
  const at = await current();
  draw(await write(at.rev, {copied: at.rev, copiedOn: new Date().toISOString()}));
  return new Response(JSON.stringify(at.tables));
}
let limited = '';
function limit(text = '') {
  if (text === limited) return; limited = text; const el = $('quota'); el.textContent = ''; if (!text) return;
  const s = document.createElement('span'), b = document.createElement('button'); s.textContent = `${text}. ${SAFE}.`; b.textContent = t('Ho capito'); b.onclick = () => limit(); el.append(s, b);
}

// ---- reminder and window
const save = () => download('/api/export', 'portafoglio-backup.json').catch(e => toast(t('Errore: {0}', message(e))));
let late = false, remind = false; // late: "not now" was pressed, remind: there is a reason to say it
function draw(at: Saved, big = false) {
  const own = !!at.tables.assets?.length && !at.tables.settings?.some(s => s.key === 'demo'), left = at.rev - at.copied;
  remind = left > 0 && (remind || big || left >= 5); if ($('guest-bar')) $('guest-bar').hidden = late || !own || !remind;
}
async function wipe() {
  await inTurn(() => new Promise<void>((ok, no) => { const r = indexedDB.deleteDatabase(NAME); r.onsuccess = () => ok(); r.onerror = r.onblocked = () => no(new Error(t('chiudi le altre finestre di questa app e riprova'))) }));
  try { localStorage.clear(); sessionStorage.clear() } catch {} // this address holds only this app
  location.replace('/');
}
const bin = (b: HTMLElement) => { b.onclick = () => confirmBtn(b, wipe) };
/** On the page that says the app did not start. */
export function rescue(box: HTMLElement) {
  auth.guest = send;
  box.innerHTML = `<p class="note">${SAFE}. ${t('Puoi salvarne una copia anche adesso.')}</p><button type="button" data-a>${t('Scarica backup')}</button><button type="button" class="ghost danger" data-b>${t('Cancella i miei dati')}</button>`;
  box.querySelector<HTMLElement>('[data-a]')!.onclick = save; bin(box.querySelector('[data-b]')!);
}
export async function init() {
  auth.guest = send;
  const at = await current();
  document.querySelector('header')!.insertAdjacentHTML('beforeend', `<div id="guest-bar" class="strip" role="region" aria-label="${t('Backup')}" hidden>
    <span>${t('Hai modifiche salvate solo in questo browser')}</span><span><button type="button" data-save>${t('Scarica backup')}</button><button type="button" data-late>${t('Più tardi')}</button></span></div>`);
  document.querySelector<HTMLElement>('[data-save]')!.onclick = save;
  document.querySelector<HTMLElement>('[data-late]')!.onclick = () => { late = true; $('guest-bar').hidden = true };
  remind = at.rev > at.copied; draw(at);
  document.body.insertAdjacentHTML('beforeend', `<dialog id="dlg-guest" class="sheet acc" aria-labelledby="gu-title">
    <div class="head"><h2 id="gu-title">${t('I tuoi dati')}</h2><button type="button" id="gu-close">${t('Chiudi')}</button></div>
    <p>${t('Usi l\'app senza account: il portafoglio è salvato solo in questo browser, su questo dispositivo.')}</p><p id="gu-copy" class="note"></p>
    <button type="button" class="primary" id="gu-save">${t('Scarica backup')}</button>
    <h3>${t('Passare a un account Google')}</h3>
    <p>${t('Serve l\'invito di chi gestisce l\'app. Scarica il backup, torna alla pagina iniziale e accedi con Google; poi in Movimenti scegli "Ripristina backup". Da solo non si copia nulla.')}</p>
    <button type="button" id="gu-out">${t('Torna alla pagina iniziale')}</button>
    <h3>${t('Cancella i miei dati')}</h3>
    <p class="note">${t('Toglie da questo browser il portafoglio, le tue scelte e l\'accettazione dei testi. Senza un backup non si torna indietro.')}</p>
    <button type="button" class="danger" id="gu-wipe">${t('Cancella tutto')}</button></dialog>`);
  const b = $('account'); b.textContent = t('I tuoi dati'); b.hidden = false;
  const state = async () => {
    const {rev, copied, copiedOn} = await current(), n = rev - copied;
    $('gu-copy').textContent = (copiedOn ? t('Ultimo backup: {0}.', fmtDate(copiedOn.slice(0, 10))) : t('Non hai ancora scaricato un backup.')) + ' ' + (n ? t('Modifiche non ancora nel backup: {0}.', num(n, 0)) : copiedOn ? t('È aggiornato.') : '');
  };
  b.onclick = async () => { await state(); dialog('dlg-guest').showModal() };
  $('gu-close').onclick = () => dialog('dlg-guest').close();
  $('gu-save').onclick = async () => { await save(); await state() };
  $('gu-out').onclick = () => { forgetWay(); location.replace('/') };
  bin($('gu-wipe'));
}
