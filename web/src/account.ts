// Login, registration, passwords and the "Account" window. Online only: login.ts imports this file together with the Firebase SDK.
// Firebase owns the passwords: they never reach our server.
import {ApiError, api, download} from './lib/api';
import {$, dialog, input, message} from './lib/dom';
import type {Auth, AuthModule, Failure} from './lib/firebase';
import {esc} from './lib/format';
import {t} from './lib/lang';
const MIN = 12; // the same length has to be set in the Firebase console, which is what really enforces it

const SILENT = ['auth/popup-closed-by-user', 'auth/cancelled-popup-request', 'auth/user-cancelled'];
const WRONG = t('E-mail o password non corretti. Se di solito entri con Google, usa il pulsante Google.'); // one answer for every case: it must not tell which addresses exist
const WHY: Record<string, string> = {
  'auth/invalid-credential': WRONG, 'auth/wrong-password': WRONG, 'auth/user-not-found': WRONG,
  'auth/invalid-email': t('L\'indirizzo e-mail non è valido.'),
  'auth/weak-password': t('La password deve avere almeno {0} caratteri.', MIN),
  'auth/password-does-not-meet-requirements': t('La password non rispetta le regole: usa almeno {0} caratteri.', MIN),
  'auth/too-many-requests': t('Troppi tentativi: aspetta qualche minuto e riprova.'),
  'auth/popup-blocked': t('Il browser ha bloccato la finestra di Google. Consenti i popup per questo sito e riprova.'),
  'auth/admin-restricted-operation': t('Le nuove registrazioni sono chiuse: chiedi all\'amministratore.'),
  'auth/unauthorized-domain': t('Questo indirizzo non è tra i domini autorizzati di Firebase.'),
  'auth/network-request-failed': t('Connessione assente: controlla la rete e riprova.'),
  'auth/operation-not-supported-in-this-environment': t('Apri la pagina in Safari o Chrome, non dentro un\'altra app.'),
  'auth/account-exists-with-different-credential': t('Per questa e-mail esiste già un accesso con password: entra con quella.'),
  'auth/user-mismatch': t('Hai scelto un account Google diverso da quello con cui sei entrato.'),
  'auth/requires-recent-login': t('È passato troppo tempo dall\'accesso: conferma di nuovo chi sei.'),
  'auth/user-token-expired': t('La sessione è scaduta: esci e accedi di nuovo.'),
};
const why = (e: Failure, google = false) => SILENT.includes(e.code ?? '') ? '' // the person closed the window: nothing to explain
  : e.code === 'auth/operation-not-allowed' ? (google ? t('L\'accesso con Google non è attivo in Firebase.') : t('L\'accesso con e-mail e password non è attivo su questa app. Usa "Accedi con Google".'))
  : e.code === 'auth/user-disabled' ? (google ? t('Questo account è disattivato.') : WRONG)
  : WHY[e.code ?? ''] || e.code || e.message;

const mailField = (value: string) => `<label>${t('E-mail')}<input type="email" name="email" autocomplete="username" autocapitalize="none" spellcheck="false" required maxlength="254" value="${esc(value)}"></label>`;
const passField = (label: string, isNew: boolean, name = 'password') => `<label>${label}<input type="password" name="${name}" autocomplete="${isNew ? 'new' : 'current'}-password" required ${isNew ? `minlength="${MIN}"` : ''}></label>`;
const showPass = `<label class="tick"><input type="checkbox" data-eye> ${t('Mostra la password')}</label>`;
const RULE = `<p class="note">${t('Almeno {0} caratteri. Una frase lunga, facile da ricordare, va benissimo.', MIN)}</p>`;
const say = (el: HTMLElement, text: string, bad = false) => { el.textContent = text; el.classList.toggle('err', bad); if (text) el.scrollIntoView({block: 'nearest'}) };

// One action at a time on a form or button. Errors always end up in words, in `out`.
async function act(el: HTMLElement, out: HTMLElement, fn: () => unknown, google = false) {
  if (el.getAttribute('aria-busy') === 'true') return;
  say(out, ''); el.setAttribute('aria-busy', 'true'); el.classList.add('loading');
  try { await fn() } catch (e) { say(out, why(e as Failure, google), true) } finally { el.removeAttribute('aria-busy'); el.classList.remove('loading') }
}

interface Deps { A: AuthModule; auth: Auth; leave: (m?: string) => Promise<void>; forget: () => void; isAdmin: () => boolean; passwords: boolean; asGuest: (() => Promise<void>) | null }
/** The fields a form may have, by name. */
type Fields = HTMLFormElement & {email: HTMLInputElement; password?: HTMLInputElement; fresh: HTMLInputElement};
const isWrong = (e: Failure) => e.code === 'auth/invalid-credential' || e.code === 'auth/wrong-password';
type Panel = 'in' | 'new' | 'forgot' | 'verify' | 'out';
export function init({A, auth, leave, forget, isAdmin, passwords, asGuest}: Deps) {
  const me = () => auth.currentUser!; // asked only when somebody is signed in
  let mail = '', quiet = false;
  // popup, not redirect: browsers that block third-party storage break the redirect when the app is not on the Firebase domain
  const google = (hint?: string) => { const p = new A.GoogleAuthProvider(); p.setCustomParameters({prompt: 'select_account', ...(hint && {login_hint: hint})}); return p };
  document.addEventListener('change', e => {
    const x = e.target as HTMLInputElement;
    if ('eye' in x.dataset) x.closest('form')!.querySelectorAll<HTMLInputElement>('[autocomplete$="-password"]').forEach(i => { i.type = x.checked ? 'text' : 'password' });
  });

  // ---- who you are, asked again before anything serious
  const byPassword = async () => (await me().getIdTokenResult()).signInProvider === 'password';
  const proofField = (pw: boolean) => pw ? passField(t('La tua password'), false) : `<p class="note">${t('Google ti chiederà di accedere di nuovo.')}</p>`;
  const prove = (pw?: string) => { // called first after the click, otherwise the browser blocks the Google window
    const u = me();
    return pw == null ? A.reauthenticateWithPopup(u, google(u.email)) : A.reauthenticateWithCredential(u, A.EmailAuthProvider.credential(u.email, pw));
  };
  const resetMail = async (email: string) => { // the same answer whether the address exists or not
    try { await A.sendPasswordResetEmail(auth, email) } catch (e) { if (!['auth/user-not-found', 'auth/user-disabled'].includes((e as Failure).code ?? '')) throw e }
  };
  async function deleteLogin() {
    try { sessionStorage.setItem('login-done', t('Il tuo account è stato eliminato.')) } catch {}
    try { await A.deleteUser(me()) } catch (e) { try { sessionStorage.removeItem('login-done') } catch {} throw e }
    forget(); location.reload();
  }

  // ---- page before the login
  const PANELS: Record<Panel, (pw: boolean) => string> = {
    in: () => `<button type="button" class="gbtn" id="lg-google"><img src="/static/google-g.svg" alt="" width="20" height="20"><span>${t('Accedi con Google')}</span></button>
      <label class="tick"><input type="checkbox" id="lg-stay"> ${t('Resta collegato su questo dispositivo')}</label>
      <p class="note">${t('Se lo scegli, l\'accesso resta salvato in questo browser anche quando lo chiudi. Altrimenti finisce con questa scheda.')}</p>${passwords ? `
      <p class="or">${t('oppure')}</p>
      <form>${mailField(mail)}${passField(t('Password'), false)}${showPass}<button class="primary">${t('Accedi')}</button></form>
      <div class="links"><button type="button" class="ghost" data-go="forgot">${t('Password dimenticata?')}</button><button type="button" class="ghost" data-go="new">${t('Crea un account')}</button></div>` : ''}`,
    new: () => `<h2 tabindex="-1">${t('Crea un account')}</h2>
      <p class="note">${t('Si entra solo su invito: l\'amministratore deve aver già aggiunto la tua e-mail.')}</p>
      <form>${mailField(mail)}${passField(t('Scegli una password'), true)}${showPass}${RULE}<button class="primary">${t('Crea l\'account')}</button></form>
      <div class="links"><button type="button" class="ghost" data-go="in">${t('Torna all\'accesso')}</button></div>`,
    forgot: () => `<h2 tabindex="-1">${t('Password dimenticata')}</h2>
      <p class="note">${t('Ti mandiamo un link per sceglierne una nuova.')}</p>
      <form>${mailField(mail)}<button class="primary">${t('Manda il link')}</button></form>
      <div class="links"><button type="button" class="ghost" data-go="in">${t('Torna all\'accesso')}</button></div>`,
    verify: () => `<h2 tabindex="-1">${t('Conferma l\'e-mail')}</h2>
      <p>${t('Apri il link che abbiamo mandato a <b>{0}</b>, poi torna qui. Se non lo trovi, guarda nello spam.', esc(me().email))}</p>
      <button type="button" class="primary" id="lg-done">${t('Ho confermato')}</button>
      <button type="button" id="lg-again">${t('Manda di nuovo l\'e-mail')}</button>
      <button type="button" class="ghost" data-leave>${t('Usa un altro account')}</button>`,
    out: pw => `<h2 tabindex="-1">${t('Accesso non autorizzato')}</h2>
      <p>${t('Sei entrato come <b>{0}</b>, ma questa e-mail non può usare l\'app con un account.', esc(me().email))} ${asGuest ? t('Puoi continuare senza account, oppure chiedere l\'invito di persona a chi la gestisce.') : t('Chiedi l\'invito di persona a chi la gestisce.')}</p>
      ${asGuest ? `<button type="button" class="primary" data-guest>${t('Continua come ospite')}</button><button type="button" data-leave>${t('Usa un altro account')}</button>` : `<button type="button" class="primary" data-leave>${t('Usa un altro account')}</button>`}
      <details><summary>${t('Elimina questo login')}</summary>
        <p class="note">${t('Cancella solo il login. Se qui avevi dei dati e ti è stato tolto l\'accesso, chiedi prima all\'amministratore: senza questo login non si potranno più leggere.')}</p>
        <form>${proofField(pw)}<button class="danger">${t('Elimina il login')}</button></form></details>`,
  };
  const ACTIONS: Partial<Record<Panel, (f: Fields) => Promise<void>>> = {
    in: async f => { await A.signInWithEmailAndPassword(auth, f.email.value, f.password!.value); f.reset() }, // no typed password stays in the page
    forgot: async f => { await resetMail(f.email.value); say($('login-ok'), t('Se questo indirizzo ha un account, tra poco riceverai un\'e-mail con il link. Guarda anche nello spam.')) },
    new: async f => {
      quiet = true; // creating the account also signs in: leave at once, so a new and an existing address look the same
      try {
        const {user} = await A.createUserWithEmailAndPassword(auth, f.email.value, f.password!.value);
        await A.sendEmailVerification(user).catch(() => {}); // it can be asked again after the login
      } catch (e) { if ((e as Failure).code !== 'auth/email-already-in-use') throw e }
      finally { await A.signOut(auth).catch(() => {}); quiet = false }
      show('in'); say($('login-ok'), t('Se l\'indirizzo è nuovo, ti abbiamo mandato un\'e-mail: apri il link per confermarlo, poi accedi. Se avevi già un account, accedi come sempre o usa "Password dimenticata?".'));
    },
    out: async f => { await prove(f.password?.value); await deleteLogin() },
  };
  // a login that outlives the browser is stored only for who asks for it (WP29 opinion 04/2012, 3.2). Set before the click: a wait after it would block the Google window
  const stay = (on: boolean) => auth.authStateReady().then(() => auth.currentUser ? undefined : A.setPersistence(auth, on ? A.indexedDBLocalPersistence : A.browserSessionPersistence)).catch(() => {});
  async function show(name: Panel, message = '') {
    const pw = name === 'out' && await byPassword(), box = $('login-in'), err = $('login-err');
    box.innerHTML = PANELS[name](pw) + '<p id="login-ok" class="small" role="status"></p>'; $('login').hidden = false; $('step-head').hidden = name !== 'in'; say(err, message, true);
    const form = box.querySelector<Fields>('form');
    if (form) form.onsubmit = e => { e.preventDefault(); say($('login-ok'), ''); act(form, err, () => ACTIONS[name]!(form), name === 'out' && !pw) };
    box.querySelectorAll<HTMLElement>('[data-go]').forEach(b => b.onclick = () => { mail = form!.email.value; show(b.dataset.go as Panel); (box.querySelector('h2') || $('lg-google')).focus() });
    box.querySelectorAll<HTMLElement>('[data-leave]').forEach(b => b.onclick = () => leave());
    box.querySelectorAll<HTMLElement>('[data-guest]').forEach(b => b.onclick = () => asGuest!());
    if (name === 'in') { stay(false); $('lg-stay').onchange = () => stay(input('lg-stay').checked) }
    if (name === 'in') $('lg-google').onclick = e => act(e.currentTarget as HTMLElement, err, () => A.signInWithPopup(auth, google()), true);
    if (name === 'verify') {
      $('lg-done').onclick = e => act(e.currentTarget as HTMLElement, err, async () => {
        await me().reload();
        if (!me().emailVerified) throw new Error(t('L\'e-mail non risulta ancora confermata: apri il link e riprova.'));
        location.reload();
      });
      $('lg-again').onclick = e => act(e.currentTarget as HTMLElement, err, async () => { await A.sendEmailVerification(me()); say($('login-ok'), t('E-mail mandata di nuovo.')) });
    }
  }
  const left = (k: string) => { try { const m = sessionStorage.getItem(k); sessionStorage.removeItem(k); return m || '' } catch { return '' } }; // written just before the page reloaded
  show('in', left('login-msg')); say($('login-ok'), left('login-done')); $('login').hidden = true; // app.js shows it when nobody is signed in

  // ---- "Account" window
  document.body.insertAdjacentHTML('beforeend', '<dialog id="dlg-account" class="sheet acc" aria-labelledby="ac-title"></dialog>');
  const dlg = dialog('dlg-account');
  let wiped = false; // the data is gone but the login is still there
  dlg.addEventListener('close', () => { dlg.innerHTML = ''; if (wiped) location.reload() }); // no typed password stays in the page
  $('account').onclick = async () => {
    const u = me(), pw = await byPassword().catch(() => false), ids = u.providerData.map(p => p.providerId), admin = isAdmin();
    const hasPw = ids.includes('password'), hasG = ids.includes('google.com'), word = t('ELIMINA');
    const hidden = `<input class="sr" type="email" name="email" autocomplete="username" value="${esc(u.email)}" readonly tabindex="-1" aria-hidden="true">`; // tells password managers whose password it is
    dlg.innerHTML = `<div class="head"><h2 id="ac-title">${t('Account')}</h2><button type="button" id="ac-close">${t('Chiudi')}</button></div>
      <p><b class="mail">${esc(u.email)}</b><br><span class="muted">${hasG && hasPw ? t('Puoi entrare con Google oppure con e-mail e password.') : hasG ? t('Puoi entrare con Google.') : t('Puoi entrare con e-mail e password.')}</span></p>
      <button type="button" id="ac-out">${t('Esci')}</button>
      <h3>${t('Password')}</h3>
      ${hasG ? `<p class="note">${t('La password di Google si cambia dal <a href="https://myaccount.google.com/security" target="_blank" rel="noopener">tuo account Google</a>.')}</p>` : ''}
      ${hasPw ? `<details><summary>${t('Cambia la password di questa app')}</summary><form id="ac-pw">${hidden}${passField(t('Password attuale'), false)}${passField(t('Nuova password'), true, 'fresh')}${showPass}${RULE}
          <p class="note">${t('Gli altri dispositivi dovranno accedere di nuovo entro pochi minuti.')}</p><button class="primary">${t('Cambia la password')}</button></form></details>
        <button type="button" class="ghost" id="ac-mail">${t('Non ricordi la password attuale?')}</button>`
      : !passwords ? '' : `<p class="note">${t('Se vuoi, puoi aggiungere una password solo per questa app: ti mandiamo un link per sceglierla. Poi dovrai accedere di nuovo.')}</p><button type="button" id="ac-mail">${t('Aggiungi una password')}</button>`}
      <p id="ac-msg" class="small" role="status"></p>
      <h3>${t('Elimina account')}</h3>
      <details><summary>${t('Elimina i miei dati e il mio login')}</summary>
        <p>${t('Vengono eliminati per sempre titoli, movimenti, strategie e il tuo login.')} ${admin ? t('Sei un amministratore: la tua e-mail resta nell\'elenco di chi può entrare, così l\'app non rimane senza amministratori. Se rientri, trovi un portafoglio vuoto.') : t('Perdi anche il permesso di entrare: per tornare dovrai chiederlo di nuovo.')}</p>
        <p class="note">${t('Restano le segnalazioni di titoli senza prezzo, che sono anonime. Per conservare una copia dei dati scaricala adesso.')}</p>
        <button type="button" id="ac-backup">${t('Scarica backup (JSON)')}</button>
        <form id="ac-del">${pw ? hidden : ''}<label>${t('Scrivi {0} per confermare', word)}<input name="word" required pattern="\\s*${[...word].map(c => `[${c}${c.toLowerCase()}]`).join('')}\\s*" title="${t('Scrivi la parola {0}', word)}" autocomplete="off" autocapitalize="characters" spellcheck="false"></label>
          ${proofField(pw)}<button class="danger">${t('Elimina per sempre')}</button><p id="ac-gone" class="small" role="status"></p></form></details>`;
    dlg.showModal();
    const msg = $('ac-msg'), gone = $('ac-gone');
    $('ac-close').onclick = () => dlg.close();
    $('ac-out').onclick = () => leave();
    if ($('ac-mail')) $('ac-mail').onclick = e => act(e.currentTarget as HTMLElement, msg, async () => { await resetMail(u.email); say(msg, t('Ti abbiamo mandato un link a {0}. Guarda anche nello spam.', u.email)) });
    if (hasPw) $('ac-pw').onsubmit = e => {
      e.preventDefault(); const f = $<Fields>('ac-pw');
      act(f, msg, async () => {
        await prove(f.password!.value).catch((e: Failure) => { throw isWrong(e) ? new Error(t('La password attuale non è corretta.')) : e });
        await A.updatePassword(u, f.fresh.value);
        // the change ends every session, by login time: log in again or the server would refuse this one too
        try { await prove(f.fresh.value) } catch { return leave(t('Password cambiata: accedi con quella nuova.')) }
        f.reset(); f.querySelectorAll<HTMLInputElement>('[autocomplete$="-password"]').forEach(i => { i.type = 'password' }); say(msg, t('Password cambiata.'));
      });
    };
    $('ac-backup').onclick = e => act(e.currentTarget as HTMLElement, gone, () => download('/api/export', 'portafoglio-backup.json'));
    $('ac-del').onsubmit = e => {
      e.preventDefault(); const f = $<Fields>('ac-del');
      act(f, gone, async () => {
        await prove(f.password?.value).catch((e: Failure) => { throw isWrong(e) ? new Error(t('La password non è corretta: non è stato eliminato nulla.')) : e });
        if (!wiped) {
          try { await api('/api/account', {method: 'DELETE'}) } catch (e) {
            const status = e instanceof ApiError ? e.status : 0;
            if (status === 403) return location.reload(); // the access is already gone, e.g. a lost answer: the login page offers the rest
            throw new Error(`${status ? message(e) : t('Connessione interrotta: non è certo che i dati siano stati eliminati, riprova')}. ${t('Il tuo login esiste ancora.')}`);
          }
          wiped = true;
        }
        try { await deleteLogin() } catch (e) { throw new Error(t('I tuoi dati sono stati eliminati. Resta da eliminare solo il login {0}. {1} Premi di nuovo "Elimina per sempre".', u.email, why(e as Failure, !pw))) }
      }, !pw);
    };
  };
  return {show, busy: () => quiet};
}
