// The first page (only when the server runs in cloud mode): two ways in, the two texts to accept, and the Google login.
// Nothing is asked to Google, and nothing personal is stored, before the texts are accepted and the person chose that way.
import {$, message} from './lib/dom';
import {ApiError, api, auth} from './lib/api';
import {accept, accepted, forgetWay, old, refuse, way, type Way} from './lib/accepted';
import {pct} from './lib/format';
import {LANG, t} from './lib/lang';
import {LAB_KEY, S, VIEWS, atLimit} from './lib/state';
import {loadTerms} from './lib/terms';
import * as UI from './ui';
import {me} from './me';
import {drawQuota, readQuota} from './quota';
import type {AppModule, AuthModule} from './lib/firebase';
import type {Me} from './lib/types';
auth.quota = readQuota;
const FB = 'https://www.gstatic.com/firebasejs/12.8.0/';
const SAY: Record<Way | 'ways', string> = {
  ways: `<p class="says">${t('Quanto valgono, come vanno e dove sono davvero i tuoi investimenti.')}</p>
    <div class="rib" aria-hidden="true">${[.6, .2, .2].map(x => `<i>${pct(x, 0, false)}</i>`).join('')}</div><p>${t('L\'esempio che puoi aprire subito: paesi sviluppati, paesi emergenti, titoli di Stato.')}</p>`,
  guest: `<h2 class="says" tabindex="-1">${t('I tuoi dati restano solo in questo browser.')}</h2>
    <p>${t('Li perdi se cancelli i dati del browser, usi una finestra in incognito o cambi dispositivo. Safari li cancella dopo 7 giorni senza visite.')}</p>
    <p>${t('Scarica spesso il backup dal menu: è l\'unica copia.')}</p>`,
  google: `<h2 class="says" tabindex="-1">${t('I tuoi dati ti seguono su ogni dispositivo.')}</h2>
    <p>${t('Entra solo chi è stato invitato. I dati si salvano cifrati; il server li decifra per fare i calcoli.')}</p>`,
};
const TICKS = `<label class="tick"><input type="checkbox" name="privacy" required><span>${t('Ho letto l\'<a href="/informazioni" target="_blank">informativa sulla privacy</a>')}</span></label>
  <label class="tick"><input type="checkbox" name="terms" required><span>${t('Accetto le <a href="/condizioni" target="_blank">condizioni d\'uso</a>')}</span></label>`;

/** "Esci" in the menu. */
const exit = (fn: (() => unknown) | null) => document.querySelectorAll<HTMLElement>('[data-out]').forEach(b => { b.hidden = !fn; b.onclick = fn });

function view(name: Way | 'ways', focus = true) {
  $('login').hidden = false; $('login-go').hidden = true; $('login-err').textContent = $('login-in').textContent = $('login-save').textContent = '';
  $('ways').hidden = name !== 'ways'; $('step-head').hidden = name === 'ways'; $('login-say').innerHTML = SAY[name];
  if (focus) $('login-say').querySelector<HTMLElement>('h2')?.focus();
}
export function retry(m: string, guest = !!auth.guest) {
  document.body.classList.add('signed-out'); if (!$('login-say').innerHTML) $('login-say').innerHTML = SAY.ways;
  $('login').hidden = $('login-go').hidden = false; $('login-in').hidden = $('ways').hidden = $('step-head').hidden = true; $('login-go').onclick = () => location.reload(); $('login-err').textContent = m;
  if (guest) import('./guest').then(g => g.rescue($('login-save')));
}
export async function start(boot: () => Promise<void>) {
  const r = await fetch('/api/config');
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || t('il server non risponde ({0})', r.status)); // never mistake a failure for the local mode
  const {firebase: cfg, passwords, guest}: {firebase: object | null; passwords?: boolean; guest?: boolean} = await r.json();
  if (!cfg) return boot();

  const head = $('step-head');
  const back = () => { forgetWay(); ways(); $('ways').querySelector('button')!.focus() };
  const notes = () => old() ? `<p class="note">${t('I testi sono cambiati: rileggili e accettali per continuare.')}</p>` : '';
  /** The two boxes, unless this browser already accepted these versions; `go` runs once both are ticked. */
  async function asGuest() {
    const {create, init} = await import('./guest');
    if (!await create()) { $('login-err').textContent = t('Questo browser non permette di salvare dati: succede in alcune finestre in incognito. Prova con una finestra normale.'); return }
    accept('guest'); await init(); exit(() => { forgetWay(); location.replace('/') }); me(t('Ospite'), t('Dati solo in questo browser')); $('login').hidden = true; // the data stays in the browser
    await boot().catch(e => retry(t('Avvio non riuscito: {0}', message(e))));
  }
  function guestStep(focus = true) {
    view('guest', focus);
    head.innerHTML = `<p>${t('A ogni calcolo il portafoglio passa dal server, che non lo salva. Non servono nome né e-mail.')}</p>${notes()}<form>${accepted() ? '' : TICKS}
      <button class="primary">${t('Inizia come ospite')}</button><button type="button" class="ghost" data-back>${t('Indietro')}</button></form>`;
    head.querySelector<HTMLElement>('[data-back]')!.onclick = back;
    const f = head.querySelector('form')!, b = f.querySelector('button')!;
    f.onsubmit = async e => { e.preventDefault(); b.disabled = true; await asGuest(); b.disabled = false };
  }
  function googleStep(focus = true) {
    view('google', focus);
    head.innerHTML = `${notes()}<form>${accepted() ? '' : TICKS}<p class="note" role="status"></p></form>${guest ? `<button type="button" class="ghost" data-back>${t('Indietro')}</button>` : ''}`;
    if (guest) head.querySelector<HTMLElement>('[data-back]')!.onclick = back;
    const f = head.querySelector('form')!, say = f.querySelector('.note')!, boxes = [...f.querySelectorAll('input')];
    f.onsubmit = e => e.preventDefault();
    const go = async () => {
      const ok = boxes.every(b => b.checked);
      $('login-in').hidden = !ok; say.textContent = ok ? '' : t('Spunta le due caselle per accedere.'); if (!ok) { if (accepted()) refuse(); return }
      accept('google'); const again = !!loaded; if (!boxes.length && !again) $('login').hidden = true; // the page shows only if nobody is signed in
      try { const account = await google(); if (again) await account.show('in') } catch (e) { retry(t('Accesso non disponibile: {0}', message(e))) }
    };
    boxes.forEach(b => b.onchange = go); return go();
  }
  function ways() {
    if (!guest) return googleStep(false);
    view('ways');
    $('ways').innerHTML = `<div><button type="button" class="primary" data-w="guest">${t('Prova senza account')}</button><p class="note">${t('Niente login: i dati restano in questo browser.')}</p></div>
      <div><button type="button" class="gbtn" data-w="google"><img src="/static/google-g.svg" alt="" width="20" height="20"><span>${t('Accedi con Google')}</span></button><p class="note">${t('Per chi è stato invitato: i dati si ritrovano su ogni dispositivo.')}</p></div>`;
    $('ways').querySelectorAll<HTMLElement>('[data-w]').forEach(b => b.onclick = () => b.dataset.w === 'guest' ? guestStep() : googleStep());
    // after "Esci" the portfolio of a guest is still here: say it. The list of databases does not create one, opening it would
    indexedDB.databases?.().then(l => {
      if (!l.some(d => d.name === 'portafoglio-ospite')) return;
      const b = $('ways').querySelector<HTMLElement>('[data-w=guest]')!; b.textContent = t('Riprendi senza account'); b.nextElementSibling!.textContent = t('Il tuo portafoglio è ancora in questo browser.');
      b.onclick = () => accepted() ? asGuest() : guestStep();
    }).catch(() => {});
  }

  let loaded: ReturnType<typeof firebase> | null = null;
  const google = () => loaded ??= firebase().catch(e => { loaded = null; throw e });
  async function firebase() {
    const [{initializeApp}, A]: [AppModule, AuthModule] = await Promise.all([import(FB + 'firebase-app.js'), import(FB + 'firebase-auth.js')]);
    const app = initializeApp(cfg!);
    app.container?.providers?.delete('heartbeat'); // the SDK would keep its usage dates in the browser and send them to Google: the login does not need it. Internal name: check it when FB changes
    const fb = A.getAuth(app);
    fb.languageCode = LANG;
    // leaving always reloads the page: no amounts stay behind the login
    const forget = () => { try { localStorage.removeItem(LAB_KEY) } catch {} if (UI.p.name || Object.keys(UI.p.ctl).length) { UI.p.name = ''; UI.p.ctl = {}; UI.save() } }; // name, amounts, tickers and strategy names: the next person on this computer must not find them
    const leave = async (m?: string) => { forget(); try { if (m) sessionStorage.setItem('login-msg', m) } catch {} await A.signOut(fb); location.reload() };
    const account = (await import('./account')).init({A, auth: fb, leave, forget, passwords: !!passwords, isAdmin: () => S.me.role === 'admin', asGuest: guest ? () => { accept('guest'); return leave() } : null});
    let inside = false;
    const enter = async () => {
      S.me = await api<Me>('/api/me'); inside = true; // the server decides who may enter
      const admin = S.me.role === 'admin' ? await import('./pages/admin') : null;
      if (admin) { VIEWS.push('admin'); admin.init() }
      if (atLimit()) { $('quota').dataset.state = ''; drawQuota() } // the text depends on the role, known only now
      if (!atLimit()) { await boot(); admin?.start(); return }
      // no calls left: only the notice and, for an admin, the page to unlock
      document.body.classList.remove('signed-out'); document.body.classList.add('locked'); loadTerms();
      if (admin) { $('v-admin').classList.add('on'); admin.start() }
    };
    A.onAuthStateChanged(fb, async u => {
      if (account.busy()) return;
      auth.token = u ? () => u.getIdToken() : null;
      $('account').hidden = !u; exit(u && (() => leave())); $('login').hidden = !!u; if (u) me(u.displayName || u.email!.split('@')[0]!, u.email!);
      if (!u) { auth.expired = null; if (inside) { forget(); location.reload() } return } // signed out here or in another tab
      if (!u.emailVerified) return account.show('verify');
      auth.expired = m => { auth.expired = null; leave(m) };
      try {
        if (!(await u.getIdTokenResult()).claims.email_verified) await u.getIdToken(true); // confirmed after this token was made
        await enter();
      } catch (e) {
        const status = e instanceof ApiError ? e.status : 0;
        if (status === 401) return;
        document.body.classList.add('signed-out');
        if (status === 403) return account.show('out');
        retry(message(e)); // e.g. server waking up: stay signed in
      }
    });
    return account;
  }

  if (way() === 'guest' && !guest && await (await import('./guest')).exists()) return retry(t('L\'uso senza account non è più attivo.'), true);
  if (way() === 'guest' && guest) return accepted() && await (await import('./guest')).exists() ? asGuest() : guestStep(false);
  if (way() === 'google') { await googleStep(false); return }
  ways();
}
