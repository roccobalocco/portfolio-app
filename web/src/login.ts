// Login (only when the server runs in cloud mode)
import {$, message} from './lib/dom';
import {ApiError, api, auth} from './lib/api';
import {LAB_KEY, S, VIEWS, app, atLimit} from './lib/state';
import * as UI from './ui';
import {drawQuota, readQuota} from './quota';
import type {Me} from './lib/types';
// the parts of the Firebase SDK used here: it comes from Google's CDN, not from npm
interface Auth { languageCode: string | null }
interface AppModule { initializeApp(config: object): object }
interface AuthModule {
  getAuth(app: object): Auth; signOut(auth: Auth): Promise<void>; signInWithPopup(auth: Auth, provider: object): Promise<unknown>;
  GoogleAuthProvider: new () => {setCustomParameters(p: object): void};
  onAuthStateChanged(auth: Auth, fn: (user: {getIdToken(): Promise<string>} | null) => void): void;
}
auth.quota = readQuota;
const FB = 'https://www.gstatic.com/firebasejs/12.8.0/';
export async function start(boot: () => Promise<void>) {
  const r = await fetch('/api/config');
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `il server non risponde (${r.status})`); // never mistake a failure for the local mode
  const cfg = (await r.json()).firebase;
  if (!cfg) return boot();
  const [{initializeApp}, A]: [AppModule, AuthModule] = await Promise.all([import(FB + 'firebase-app.js'), import(FB + 'firebase-auth.js')]);
  const fb = A.getAuth(initializeApp(cfg));
  fb.languageCode = 'it';
  const err = (m: string) => { $('login-err').textContent = m };
  const WHY: Record<string, string> = {'auth/popup-blocked': 'il browser ha bloccato la finestra di Google. Consenti i popup per questo sito e riprova.',
    'auth/unauthorized-domain': 'questo indirizzo non è tra i domini autorizzati di Firebase.', 'auth/operation-not-allowed': 'il login con Google non è attivo in Firebase.',
    'auth/network-request-failed': 'connessione assente.', 'auth/user-disabled': 'account disattivato.',
    'auth/operation-not-supported-in-this-environment': 'apri la pagina in Safari o Chrome, non dentro un\'altra app.'};
  // popup, not redirect: browsers that block third-party storage break the redirect when the app is not on the Firebase domain
  const google = new A.GoogleAuthProvider(); google.setCustomParameters({prompt: 'select_account'});
  $('login-go').onclick = () => { err(''); A.signInWithPopup(fb, google).catch((e: {code: string; message: string}) => {
    if (!['auth/popup-closed-by-user', 'auth/cancelled-popup-request'].includes(e.code)) err('Accesso non riuscito: ' + (WHY[e.code] || e.code || e.message)) }) };
  // leaving always reloads the page: no amounts stay behind the login
  const forget = () => { try { localStorage.removeItem(LAB_KEY) } catch {} UI.p.ctl = {}; UI.save() }; // amounts, tickers and strategy names: the next person on this computer must not find them
  const leave = async (m?: string) => { forget(); try { if (m) sessionStorage.setItem('login-msg', m) } catch {} await A.signOut(fb); location.reload() };
  try { err(sessionStorage.getItem('login-msg') || ''); sessionStorage.removeItem('login-msg') } catch {}
  $('logout').onclick = () => leave();
  let inside = false;
  const enter = async () => {
    S.me = await api<Me>('/api/me'); inside = true; // the server decides who may enter
    const admin = S.me.role === 'admin' ? await import('./pages/admin') : null;
    if (admin) { VIEWS.push('admin'); admin.init() }
    if (atLimit()) { $('quota').dataset.state = ''; drawQuota() } // the text depends on the role, known only now
    if (!atLimit()) { await boot(); admin?.start(); return }
    // no calls left: only the notice and, for an admin, the page to unlock
    document.body.classList.remove('signed-out'); document.body.classList.add('locked');
    if (admin) { $('v-admin').classList.add('on'); admin.start() }
  };
  A.onAuthStateChanged(fb, async u => {
    auth.token = u ? () => u.getIdToken() : null;
    $('logout').hidden = !u; $('login').hidden = !!u;
    if (!u) { auth.expired = null; if (inside) { forget(); location.reload() } return } // signed out here or in another tab
    auth.expired = m => { auth.expired = null; leave(m) };
    try { await enter() }
    catch (e) {
      const status = e instanceof ApiError ? e.status : 0;
      if (status === 401) return;
      if (status === 403) return leave(message(e));
      document.body.classList.add('signed-out'); $('login').hidden = false; err(message(e)); $('login-go').textContent = 'Riprova'; $('login-go').onclick = () => location.reload(); // e.g. server waking up: stay signed in
    }
  });
}
