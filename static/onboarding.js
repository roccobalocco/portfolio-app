// First access: a short welcome, the sample portfolio with its notice on every page, and the way out of it.
// The server decides: it says when to ask, loads the sample only into an empty account and refuses changes while it is there.
const Onboarding = (() => {
  const $ = id => document.getElementById(id);
  const OWN = ['/api/assets', '/api/import', '/api/restore']; // the user's own data: after removing the sample the same request can go on
  let api, toast, refresh, demo = false, empty = false, ask = false, reply = null;

  function init(ctx, cfg) {
    ({api, toast, refresh} = ctx); ask = !!cfg.welcome;
    document.querySelector('header').insertAdjacentHTML('beforeend', `<div id="demo-bar" role="region" aria-label="Portafoglio di esempio" hidden>
      <span>Stai vedendo un portafoglio di esempio</span><button type="button" id="demo-end" aria-haspopup="dialog">Elimina l'esempio e inizia</button></div>`);
    $('v-dashboard').insertAdjacentHTML('afterbegin', `<div id="ob-empty" class="card" hidden><div><h2>Qui non c'è ancora niente</h2>
      <p>Inserisci i tuoi titoli o prova l'app con un portafoglio di esempio.</p></div><button type="button" class="primary" data-welcome aria-haspopup="dialog">Inizia</button></div>`);
    $('cz-live').insertAdjacentHTML('beforebegin', '<h3>Primi passi</h3><button type="button" data-welcome aria-haspopup="dialog">Rivedi il benvenuto</button>');
    document.body.insertAdjacentHTML('beforeend', `<dialog id="dlg-welcome" class="sheet" aria-labelledby="ob-title">
      <section id="ob-first">
        <div class="head"><h2 id="ob-title" tabindex="-1" autofocus>Da dove vuoi iniziare?</h2><button type="button" class="ghost" data-skip>Salta</button></div>
        <p>Qui vedi quanto valgono i tuoi investimenti, come sono andati e in quali paesi e società sono davvero. L'app non compra e non vende nulla.</p>
        <div class="slab"><div class="rib" aria-hidden="true"><i>60%</i><i>20%</i><i>20%</i></div>
          <p>60% paesi sviluppati, 20% paesi emergenti, 20% titoli di Stato in euro</p>
          <button type="button" id="ob-demo">Prova con un portafoglio di esempio</button>
          <p id="ob-why" class="small"></p></div>
        <button type="button" id="ob-own">Inserisco i miei dati</button>
        <p id="ob-err" class="err" role="alert"></p>
      </section>
      <section id="ob-ways" hidden>
        <div class="head"><h2 id="ob-title2" tabindex="-1">Come vuoi inserire i tuoi dati?</h2><button type="button" class="ghost" data-skip>Chiudi</button></div>
        <nav aria-labelledby="ob-title2">
          <button type="button" data-way="imp-files"><b>Importa dal broker</b><small>Il file Excel, CSV o PDF con gli ordini o il portafoglio. Prima di salvare vedi un'anteprima.</small></button>
          <button type="button" data-way="a-new"><b>Aggiungi a mano</b><small>Un titolo alla volta, poi i suoi movimenti.</small></button>
          <button type="button" data-way="restore"><b>Ripristina un backup</b><small>Il file JSON scaricato da questa app.</small></button>
        </nav>
      </section></dialog>
      <dialog id="dlg-demo" class="sheet" aria-labelledby="dm-title" aria-describedby="dm-text">
        <h2 id="dm-title">Eliminare l'esempio?</h2><p id="dm-text"></p><p id="dm-err" class="err" role="alert"></p>
        <div class="actions"><button type="button" id="dm-no" autofocus>Annulla</button><button type="button" id="dm-yes" class="primary">Elimina l'esempio</button></div></dialog>`);
    document.querySelectorAll('[data-welcome]').forEach(b => b.onclick = () => { $('dlg-custom').close(); open() });
    document.querySelectorAll('[data-skip]').forEach(b => b.onclick = () => $('dlg-welcome').close());
    document.querySelectorAll('[data-way]').forEach(b => b.onclick = () => go(b.dataset.way));
    $('dlg-welcome').addEventListener('close', answered); // also Esc and a click outside
    $('ob-demo').onclick = load;
    $('ob-own').onclick = async () => { answered(); if (!demo || await remove()) ways() };
    $('demo-end').onclick = async () => { if (await remove()) ways() };
    $('dm-no').onclick = () => $('dlg-demo').close();
    $('dm-yes').onclick = confirmed;
    $('dlg-demo').addEventListener('close', () => { reply?.(false); reply = null });
    draw(!!cfg.demo);
  }
  function draw(on) {
    demo = on; $('demo-bar').hidden = !on; $('ob-empty').hidden = !empty;
    document.querySelectorAll('[data-dl]').forEach(b => b.dataset.name = (on ? 'esempio-' : '') + b.dataset.name.replace(/^esempio-/, ''));
  }
  const update = pf => { empty = !pf.positions.length; draw(!!pf.demo) }; // with every new portfolio: another window may have changed it

  // ---- welcome
  function step(first) {
    $('ob-first').hidden = !first; $('ob-ways').hidden = first; $('ob-err').textContent = '';
    $('dlg-welcome').setAttribute('aria-labelledby', first ? 'ob-title' : 'ob-title2');
    if (!$('dlg-welcome').open) $('dlg-welcome').showModal();
    $(first ? 'ob-title' : 'ob-title2').focus();
  }
  function open() {
    $('ob-demo').disabled = !empty;
    $('ob-why').textContent = empty ? 'È solo un esempio, non un consiglio: gli ETF e i prezzi sono veri, gli acquisti inventati. Lo elimini quando vuoi.'
      : demo ? 'L\'esempio è già caricato.' : 'L\'esempio si carica solo in un account vuoto: tu hai già dei titoli.';
    step(true);
  }
  const ways = () => step(false);
  function answered() { // kept with the user's data, so the question does not come back on another device
    if (!ask) return; ask = false;
    api('/api/welcome', {method: 'POST'}).catch(() => {}); // not saved: it asks again next time
  }
  async function load() {
    const b = $('ob-demo'), was = ask; b.disabled = true; $('ob-err').textContent = ''; ask = false; // loading is an answer too
    try { await api('/api/demo', {method: 'POST'}) } catch (e) { ask = was; b.disabled = false; $('ob-err').textContent = e.message; return }
    empty = false; draw(true); $('dlg-welcome').close(); toast('Esempio caricato'); location.hash = '#dashboard';
    await redo();
  }
  function go(id) {
    $('dlg-welcome').close(); location.hash = '#movimenti';
    const el = $(id); el.click(); // the file window or the form for a new asset
    if (id === 'imp-files') setTimeout(() => { el.focus(); $('imp-drop').scrollIntoView({block: 'center'}) }, 50);
  }
  const redo = () => refresh().catch(e => toast('Errore: ' + e.message));

  // ---- away from the sample: one confirmation, true when it is gone
  function remove(waiting) {
    $('dm-text').textContent = (waiting ? 'Per usare i tuoi dati va prima eliminato l\'esempio, così non si mescolano. Quello che hai scritto resta e la richiesta riparte da sola. ' : '') +
      'Spariscono i tre ETF di esempio e i loro movimenti.';
    $('dm-err').textContent = ''; $('dm-yes').disabled = false; $('dlg-demo').showModal();
    return new Promise(done => { reply = done });
  }
  async function confirmed() {
    $('dm-yes').disabled = true;
    try { await api('/api/demo', {method: 'DELETE'}) } catch (e) { $('dm-err').textContent = e.message; $('dm-yes').disabled = false; return }
    const done = reply; reply = null; draw(false); $('dlg-demo').close(); toast('Esempio eliminato');
    await redo(); done?.(true);
  }
  // a request refused because of the sample: true = the sample is gone, send it again
  const unlock = (path, method) => method === 'POST' && OWN.includes(path) ? remove(true) : false;

  return {init, update, unlock, welcome: () => { if (ask) open() }};
})();
