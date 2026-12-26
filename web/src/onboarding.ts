// First access: a short welcome, the sample portfolio with its notice on every page, and the way out of it.
// The server decides: it says when to ask, loads the sample only into an empty account and refuses changes while it is there.
import {$, button, dialog, message, toast} from './lib/dom';
import {api, auth} from './lib/api';
import {app} from './lib/state';
import {esc} from './lib/format';
import {t} from './lib/lang';
import type {Portfolio, Settings} from './lib/types';
const OWN = ['/api/assets', '/api/import', '/api/restore']; // the user's own data: after removing the sample the same request can go on
let refresh: () => Promise<void>, demo = false, empty = false, ask = false, reply: ((gone: boolean) => void) | null = null;

export function init(cfg: Partial<Settings>, reload: () => Promise<void>) {
  refresh = reload; auth.unlock = unlock; ask = !!cfg.welcome;
  document.querySelector('header')!.insertAdjacentHTML('beforeend', `<div id="demo-bar" class="strip" role="region" aria-label="${esc(t('Portafoglio di esempio'))}" hidden>
    <span>${t('Stai vedendo un portafoglio di esempio')}</span><button type="button" id="demo-end" aria-haspopup="dialog">${t('Elimina l\'esempio e inizia')}</button></div>`);
  $('v-dashboard').insertAdjacentHTML('afterbegin', `<div id="ob-empty" class="card" hidden><div><h2>${t('Qui non c\'è ancora niente')}</h2>
    <p>${t('Inserisci i tuoi titoli o prova l\'app con un portafoglio di esempio.')}</p></div><button type="button" class="primary" data-welcome aria-haspopup="dialog">${t('Inizia')}</button></div>`);
  $('cz-live').insertAdjacentHTML('beforebegin', `<h3>${t('Primi passi')}</h3><button type="button" data-welcome aria-haspopup="dialog">${t('Rivedi il benvenuto')}</button>`);
  document.body.insertAdjacentHTML('beforeend', `<dialog id="dlg-welcome" class="sheet" aria-labelledby="ob-title">
    <section id="ob-first">
      <div class="head"><h2 id="ob-title" tabindex="-1" autofocus>${t('Da dove vuoi iniziare?')}</h2><button type="button" class="ghost" data-skip>${t('Salta')}</button></div>
      <p>${t('Qui vedi quanto valgono i tuoi investimenti, come sono andati e in quali paesi e società sono davvero. L\'app non compra e non vende nulla.')}</p>
      <div class="slab"><div class="rib" aria-hidden="true"><i>60%</i><i>20%</i><i>20%</i></div>
        <p>${t('60% paesi sviluppati, 20% paesi emergenti, 20% titoli di Stato in euro')}</p>
        <button type="button" id="ob-demo">${t('Prova con un portafoglio di esempio')}</button>
        <p id="ob-why" class="small"></p></div>
      <button type="button" id="ob-own">${t('Inserisco i miei dati')}</button>
      <p id="ob-err" class="err" role="alert"></p>
    </section>
    <section id="ob-ways" hidden>
      <div class="head"><h2 id="ob-title2" tabindex="-1">${t('Come vuoi inserire i tuoi dati?')}</h2><button type="button" class="ghost" data-skip>${t('Chiudi')}</button></div>
      <nav aria-labelledby="ob-title2">
        <button type="button" data-way="imp-files"><b>${t('Importa dal broker')}</b><small>${t('Il file Excel, CSV o PDF con gli ordini o il portafoglio. Prima di salvare vedi un\'anteprima.')}</small></button>
        <button type="button" data-way="a-new"><b>${t('Aggiungi a mano')}</b><small>${t('Un titolo alla volta, poi i suoi movimenti.')}</small></button>
        <button type="button" data-way="restore"><b>${t('Ripristina un backup')}</b><small>${t('Il file JSON scaricato da questa app.')}</small></button>
      </nav>
    </section></dialog>
    <dialog id="dlg-demo" class="sheet" aria-labelledby="dm-title" aria-describedby="dm-text">
      <h2 id="dm-title">${t('Eliminare l\'esempio?')}</h2><p id="dm-text"></p><p id="dm-err" class="err" role="alert"></p>
      <div class="actions"><button type="button" id="dm-no" autofocus>${t('Annulla')}</button><button type="button" id="dm-yes" class="primary">${t('Elimina l\'esempio')}</button></div></dialog>`);
  document.querySelectorAll<HTMLElement>('[data-welcome]').forEach(b => b.onclick = () => { dialog('dlg-custom').close(); open() });
  document.querySelectorAll<HTMLElement>('[data-skip]').forEach(b => b.onclick = () => dialog('dlg-welcome').close());
  document.querySelectorAll<HTMLElement>('[data-way]').forEach(b => b.onclick = () => go(b.dataset.way!));
  $('dlg-welcome').addEventListener('close', answered); // also Esc and a click outside
  $('ob-demo').onclick = load;
  $('ob-own').onclick = async () => { answered(); if (!demo || await remove()) ways() };
  $('demo-end').onclick = async () => { if (await remove()) ways() };
  $('dm-no').onclick = () => dialog('dlg-demo').close();
  $('dm-yes').onclick = confirmed;
  $('dlg-demo').addEventListener('close', () => { reply?.(false); reply = null });
  draw(!!cfg.demo);
}
function draw(on: boolean) {
  demo = on; $('demo-bar').hidden = !on; $('ob-empty').hidden = !empty;
  document.querySelectorAll<HTMLElement>('[data-dl]').forEach(b => b.dataset.name = (on ? 'esempio-' : '') + b.dataset.name!.replace(/^esempio-/, ''));
}
export const update = (pf: Portfolio) => { empty = !pf.positions.length; draw(!!pf.demo) }; // with every new portfolio: another window may have changed it

// ---- welcome
function step(first: boolean) {
  $('ob-first').hidden = !first; $('ob-ways').hidden = first; $('ob-err').textContent = '';
  $('dlg-welcome').setAttribute('aria-labelledby', first ? 'ob-title' : 'ob-title2');
  if (!dialog('dlg-welcome').open) dialog('dlg-welcome').showModal();
  $(first ? 'ob-title' : 'ob-title2').focus();
}
function open() {
  button('ob-demo').disabled = !empty;
  $('ob-why').textContent = empty ? t('È solo un esempio, non un consiglio: gli ETF e i prezzi sono veri, gli acquisti inventati. Lo elimini quando vuoi.')
    : demo ? t('L\'esempio è già caricato.') : t('L\'esempio si carica solo in un portafoglio vuoto: tu hai già dei titoli.');
  step(true);
}
const ways = () => step(false);
function answered() { // kept with the user's data, so the question does not come back on another device
  if (!ask) return; ask = false;
  api('/api/welcome', {method: 'POST'}).catch(() => {}); // not saved: it asks again next time
}
async function load() {
  const b = button('ob-demo'), was = ask; b.disabled = true; $('ob-err').textContent = ''; ask = false; // loading is an answer too
  try { await api('/api/demo', {method: 'POST'}) } catch (e) { ask = was; b.disabled = false; $('ob-err').textContent = message(e); return }
  empty = false; draw(true); dialog('dlg-welcome').close(); toast(t('Esempio caricato')); location.hash = '#dashboard';
  await redo();
}
async function go(id: string) {
  dialog('dlg-welcome').close(); location.hash = '#movimenti';
  if (!await app.ready('movimenti')) return; // the page brings the code behind these buttons
  const el = $(id); el.click(); // the file window or the form for a new asset
  if (id === 'imp-files') setTimeout(() => { el.focus(); $('imp-drop').scrollIntoView({block: 'center'}) }, 50);
}
const redo = () => refresh().catch(e => toast(t('Errore: {0}', message(e))));

// ---- away from the sample: one confirmation, true when it is gone
function remove(waiting = false) {
  $('dm-text').textContent = (waiting ? t('Per usare i tuoi dati va prima eliminato l\'esempio, così non si mescolano. Quello che hai scritto resta e la richiesta riparte da sola.') + ' ' : '') +
    t('Spariscono i tre ETF di esempio e i loro movimenti.');
  $('dm-err').textContent = ''; button('dm-yes').disabled = false; dialog('dlg-demo').showModal();
  return new Promise<boolean>(done => { reply = done });
}
async function confirmed() {
  button('dm-yes').disabled = true;
  try { await api('/api/demo', {method: 'DELETE'}) } catch (e) { $('dm-err').textContent = message(e); button('dm-yes').disabled = false; return }
  const done = reply; reply = null; draw(false); dialog('dlg-demo').close(); toast(t('Esempio eliminato'));
  await redo(); done?.(true);
}
// a request refused because of the sample: true = the sample is gone, send it again
const unlock = (path: string, method?: string) => method === 'POST' && OWN.includes(path) ? remove(true) : false;

export const welcome = () => { if (ask) open() };
