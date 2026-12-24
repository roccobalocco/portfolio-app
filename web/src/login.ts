// Login (only when the server runs in cloud mode)
import {$, message} from './lib/dom';
import {ApiError, api, auth} from './lib/api';
import {LAB_KEY, S, VIEWS, app, atLimit} from './lib/state';
import {loadTerms} from './lib/terms';
import * as UI from './ui';
import {drawQuota, readQuota} from './quota';
import type {AppModule, AuthModule} from './lib/firebase';
import type {Me} from './lib/types';
auth.quota = readQuota;
const FB = 'https://www.gstatic.com/firebasejs/12.8.0/';
export function retry(m: string) { $('login').hidden = $('login-go').hidden = false; $('login-in').hidden = true; $('login-go').onclick = () => location.reload(); $('login-err').textContent = m }
export async function start(boot: () => Promise<void>) {
  const r = await fetch('/api/config');
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `il server non risponde (${r.status})`); // never mistake a failure for the local mode
  const {firebase: cfg, passwords}: {firebase: object | null; passwords?: boolean} = await r.json();
  if (!cfg) return boot();
  const [{initializeApp}, A]: [AppModule, AuthModule] = await Promise.all([import(FB + 'firebase-app.js'), import(FB + 'firebase-auth.js')]);
  const app = initializeApp(cfg);
  app.container?.providers?.delete('heartbeat'); // the SDK would keep its usage dates in the browser and send them to Google: the login does not need it. Internal name: check it when FB changes
  const fb = A.getAuth(app);
  fb.languageCode = 'it';
  // leaving always reloads the page: no amounts stay behind the login
  const forget = () => { try { localStorage.removeItem(LAB_KEY) } catch {} if (Object.keys(UI.p.ctl).length) { UI.p.ctl = {}; UI.save() } }; // amounts, tickers and strategy names: the next person on this computer must not find them
  const leave = async (m?: string) => { forget(); try { if (m) sessionStorage.setItem('login-msg', m) } catch {} await A.signOut(fb); location.reload() };
  const account = (await import('./account')).init({A, auth: fb, leave, forget, passwords: !!passwords, isAdmin: () => S.me.role === 'admin'});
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
    $('account').hidden = !u; $('login').hidden = !!u;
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
}
