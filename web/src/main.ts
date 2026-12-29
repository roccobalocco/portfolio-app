// Start and navigation. The code of a page arrives the first time it is opened.
import {api, ApiError, download, online} from './lib/api';
import {$, busy, message, toast} from './lib/dom';
import {esc} from './lib/format';
import {t} from './lib/lang';
import {app, atLimit, LAB_KEY, S, VIEWS} from './lib/state';
import {loadTerms, mark} from './lib/terms';
import {readColors} from './lib/theme';
import type {Benchmark, Page, Portfolio, Settings} from './lib/types';
import {initDialog, openDialog, toggleHide} from './dialog';
import {retry, start} from './login';
import {menuHere} from './menu';
import * as dashboard from './pages/dashboard';
import {loadIncome} from './pages/income';
import {useStrategy} from './pages/strategy';
import * as onboarding from './onboarding';
import * as share from './share';
import * as UI from './ui';
import {drawMe, initMe} from './me';

// ---- pages
interface PageCode { init(): void; load(quiet?: boolean): Promise<unknown> }
const PAGES: Record<string, () => Promise<PageCode>> = {
  esposizione: () => import('./pages/exposure'), andamento: () => import('./pages/performance'), analisi: () => import('./pages/backtest'),
  simulazioni: () => import('./pages/simulations'), movimenti: () => import('./pages/movements'),
};
const code: Record<string, PageCode> = {};
async function fetchCode<T>(v: string, get: () => Promise<T>): Promise<T | null> {
  const box = $('v-' + v); busy(box, true);
  try { const m = await get(); box.querySelector('.stale')?.remove(); return m }
  catch { // after an update the old files are gone from the server
    if (!box.querySelector('.stale')) {
      box.insertAdjacentHTML('afterbegin', `<div class="warn stale">${t('Questa pagina non si è scaricata: l\'app è stata aggiornata oppure manca la connessione. <button type="button">Ricarica</button>')}</div>`);
      box.querySelector<HTMLElement>('.stale button')!.onclick = () => location.reload();
    }
    S.loaded[v] = false; return null;
  } finally { busy(box, false) }
}
app.ready = async v => {
  if (!code[v]) { const m = await fetchCode(v, PAGES[v]!); if (!m) return false; if (!code[v]) { code[v] = m; m.init() } }
  return true;
};
async function open(v: string) {
  if (v === 'dashboard') return loadIncome();
  if (v === 'admin') return; // its own module loads it, see login.ts
  if (S.pages[v]) return (await fetchCode(v, () => import('./pages/personal')))?.load(v);
  if (await app.ready(v)) return code[v]!.load();
}
function route() {
  const hash = location.hash.slice(1), v = VIEWS.includes(hash) ? hash : UI.p.start;
  VIEWS.forEach(x => $('v-' + x).classList.toggle('on', x === v));
  document.querySelectorAll<HTMLAnchorElement>('#nav a, #pages a').forEach(a => { const on = a.hash === '#' + v; a.classList.toggle('on', on); if (on) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current') });
  menuHere(); if (S.view !== v) scrollTo({top: 0, behavior: 'instant'}); S.view = v;
  if (!S.loaded[v]) {
    const box = v in PAGES ? $('v-' + v) : null; S.loaded[v] = true; busy(box, true);
    open(v).catch(e => { S.loaded[v] = false; toast(t('Errore: {0}', message(e))) }).finally(() => busy(box, false));
  }
  setTimeout(() => UI.fit($('v-' + v)), 30);
}
const forgetPages = () => Object.keys(S.loaded).forEach(k => S.loaded[k] = false);
app.resume = () => { forgetPages(); dashboard.loadPortfolio().then(route) };
app.changed = async () => {
  const from = S.view, here = from === 'movimenti';
  const forget = () => { forgetPages(); if (here) S.loaded.movimenti = true; S.comps = [] };
  forget(); try { localStorage.removeItem(LAB_KEY) } catch {} // at once: a page opened during the wait must not show the old numbers
  await dashboard.loadPortfolio();
  if (here && S.view === from) await open('movimenti');
  forget(); if (here && S.view !== from) S.loaded.movimenti = false;
};
async function reloadAll() { // the whole content changed: sample portfolio loaded or removed
  S.strats = (await api<Settings>('/api/settings')).strategies; useStrategy(0);
  await app.changed(); route();
}
function addPages(list: Page[], titles: Record<string, string>) {
  list.filter(p => /^[a-z]+$/.test(p.id) && !VIEWS.includes(p.id)).forEach(p => {
    S.pages[p.id] = p; VIEWS.push(p.id); titles[p.id] = p.title;
    const a = document.createElement('a'); a.href = '#' + p.id; a.textContent = p.title;
    $('pages').insertBefore(a, document.querySelector('#pages [href="#admin"]'));
    document.querySelector('[data-pref="start"]')?.append(new Option(p.title, p.id));
    $('v-movimenti').insertAdjacentHTML('afterend', `<section class="view" id="v-${p.id}"><h2>${esc(p.heading || p.title)}</h2><div class="cards">${p.cards.map((c, i) =>
      `<article class="card" data-card="${esc(c.id)}" data-title="${esc(c.title)}" ${c.wide ? 'data-wide' : ''} ${c.more ? 'data-extra' : ''} ${c.exp ? `data-exp="${esc(t('Stima o dato poco sicuro'))}"` : ''}><h3>${esc(c.title)}</h3><div id="pg-${p.id}-${i}"></div></article>`).join('')}</div></section>`);
  });
}

// ---- start
async function boot() {
  document.body.classList.remove('signed-out');
  if (S.started) return; S.started = true;
  const all = document.querySelector('main'); busy(all, true);
  readColors();
  // together: the pages need all of them, and none needs another
  const terms = loadTerms(), bench = api<Benchmark[]>('/api/benchmarks').catch(() => []), first = api<Portfolio>('/api/portfolio');
  first.catch(() => {}); // loadPortfolio shows the error; if the settings fail nobody waits for this one
  const cfg = await api<Settings>('/api/settings').catch((e): Partial<Settings> => { if (online() || (e instanceof ApiError && e.status === 429)) throw e; return {} }); // without them the saved strategies would look empty and could be overwritten
  S.opening = cfg.opening_date ?? null; S.strats = cfg.strategies || [];
  const titles: Record<string, string> = {dashboard: t('Riepilogo'), esposizione: t('Esposizione'), andamento: t('Andamento'), analisi: t('Analisi'), simulazioni: t('Simulazioni'), movimenti: t('Movimenti'), admin: 'Admin'};
  addPages(cfg.pages || [], titles);
  onboarding.init(cfg, reloadAll);
  await terms;
  UI.foldNotes(document); UI.initCards(); UI.initCaps(); mark(document.body);
  dashboard.init(); UI.initKeep();
  // colours, decimals or hidden amounts changed: draw again what is on screen, the other pages when they open
  const pressed = () => $('hide').setAttribute('aria-pressed', String(UI.p.hide));
  const redraw = () => { readColors(); pressed(); drawMe(); if (!S.pf) return; dashboard.renderDashboard(); forgetPages(); route() };
  initDialog(redraw); initMe(redraw); pressed();
  $('custom').onclick = () => openDialog(S.view, titles[S.view] ?? '');
  document.querySelectorAll<HTMLElement>('[data-dl]').forEach(b => b.onclick = () => download(b.dataset.dl!, b.dataset.name!).catch(e => toast(t('Errore: {0}', message(e)))));
  share.init();
  document.querySelectorAll<HTMLDialogElement>('.sheet').forEach(d => d.addEventListener('click', e => { if (e.target === d) d.close() }));
  $('hide').onclick = toggleHide;
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', redraw);
  $('inc-months').addEventListener('change', loadIncome);
  S.bench = await bench;
  if (!location.hash) history.replaceState(null, '', '#' + UI.p.start);
  window.addEventListener('hashchange', route);
  $('nav').addEventListener('click', e => { if ((e.target as Element).closest('a.on')) scrollTo({top: 0, behavior: 'smooth'}) }); // the open page again: back to its top
  await dashboard.loadPortfolio(first);
  busy(all, false); route();
  const minutes = online() ? 15 : 1; // online every refresh uses up the daily limit, and the company list is the heaviest answer
  if (online()) document.querySelector('[data-pref=auto]')!.nextSibling!.textContent = ' ' + t('Aggiorna i prezzi ogni 15 minuti');
  setInterval(async () => {
    if (!UI.p.auto || document.hidden || atLimit()) return;
    const old = S.pf; await dashboard.loadPortfolio();
    if (S.pf === old) return;
    forgetPages(); S.comps = []; S.loaded[S.view] = true; // the other pages when they open; what is being read does not move
    if (location.hash === '#esposizione') code.esposizione?.load(online());
  }, minutes * 60000);
  const refresh = $<HTMLButtonElement>('refresh');
  refresh.onclick = async () => {
    const box = $('v-' + S.view); refresh.disabled = true; busy(box, true); $('updated').textContent = t('Aggiornamento…');
    const e = await dashboard.loadPortfolio(api('/api/refresh', {method: 'POST'})); refresh.disabled = false; busy(box, false); toast(e ? t('Errore: {0}', message(e)) : t('Prezzi aggiornati'));
    if (!e) { forgetPages(); S.comps = []; route() }
  };
  onboarding.welcome();
}
start(boot).catch(e => {
  document.body.classList.add('signed-out'); retry(t('Avvio non riuscito: {0}', message(e)));
});
