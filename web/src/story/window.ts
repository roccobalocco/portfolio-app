// "Il mio anno in portafoglio": a story of cards to look at, save or share as pictures. share.ts imports this file when it is opened.
// What is on screen is the picture itself: one canvas, scaled down. Everything is drawn here, nothing is uploaded.
import sheet from '../../wrapped.css';
import {api} from '../lib/api';
import {message, toast} from '../lib/dom';
import {localISO as iso} from '../lib/format';
import {t} from '../lib/lang';
import {p} from '../lib/prefs';
import type {Exposure, Holding, Performance, Portfolio, Transaction} from '../lib/types';
import {INDEX, build, upper, type Card, type Data, type Period} from './cards';
import {H, W, pen} from './pen';
const PERIODS = {anno: t('Quest\'anno'), '12-mesi': t('Ultimi 12 mesi'), inizio: t('Dall\'inizio dello storico')};
let dlg: HTMLDialogElement | null = null, data: Data | null = null, cards: Card[] = [], at = 0, period: Period = 'anno', frame = 0, run = 0;
const q = <T extends HTMLElement = HTMLElement>(s: string) => dlg!.querySelector<T>(s)!, check = (name: string) => q<HTMLInputElement>(`[name=${name}]`), canvas = () => q<HTMLCanvasElement>('canvas'), calm = matchMedia('(prefers-reduced-motion: reduce)');
const sample = () => data?.pf.demo ? t('Portafoglio di esempio, non risultati reali.') + ' ' : ''; // on every picture: it must not pass for somebody's money
const paint = (card: Card, grow = 1) => card.draw(pen(canvas().getContext('2d')!, card.tone, grow, sample()));
function show(i: number, animate = true) {
  at = Math.max(0, Math.min(cards.length - 1, i)); const c = cards[at]!, t0 = performance.now(); cancelAnimationFrame(frame);
  dlg!.dataset.card = c.id;
  q('.wr-text').textContent = `${t('Scheda {0} di {1}.', at + 1, cards.length)} ${sample()}${c.say}`;
  q('.wr-bars').innerHTML = cards.map((_, n) => `<i class="${n < at ? 'done' : n === at ? 'now' : ''}"><b></b></i>`).join('');
  q('.wr-prev').setAttribute('aria-disabled', String(!at)); q('.wr-next').setAttribute('aria-disabled', String(at === cards.length - 1)); // not `disabled`: the focus would be lost
  if (!animate || calm.matches) return paint(c);
  const step = (now: number) => { const t = Math.min(1, Math.max(0, (now - t0) / 700)); paint(c, 1 - (1 - t) ** 3); if (t < 1) frame = requestAnimationFrame(step) };
  step(t0);
}
const go = (i: number) => { if (cards[i]) show(i) };
function play(on: boolean) { dlg!.classList.toggle('paused', !on); const b = q('.wr-play'); b.textContent = on ? t('Pausa') : t('Riprendi'); b.setAttribute('aria-label', on ? t('Ferma l\'avanzamento automatico') : t('Riprendi l\'avanzamento automatico')) }
function notice(html: string) { q('.wr-msg').innerHTML = html; q('.wr-msg').hidden = !html; dlg!.classList.toggle('empty', !!html); if (html) dlg!.dataset.card = '' }

async function redraw(keep: boolean) { // same data, other choices
  const mine = run, id = keep && cards[at]?.id, made = build(data!, period, {money: !check('money').checked, names: !check('names').checked});
  await Promise.race([Promise.all([600, 700, 800].map(w => document.fonts.load(`${w} 80px Manrope`, JSON.stringify(made.cards.map(c => c.say)) + '€%+−…°')))
    .catch(() => {}), new Promise(ok => setTimeout(ok, 3000))]); // offline the system font is used
  if (mine !== run) return;
  cards = made.cards;
  q('.wr-skip').textContent = made.skipped.length ? `${t('Schede saltate.')} ${made.skipped.map(upper).join('. ')}.` : '';
  if (!cards.length) return notice(`<h2>${t('Troppo poco da raccontare')}</h2><p>${t('In questo periodo non ci sono abbastanza dati. Scegli un altro periodo o aggiungi i movimenti che mancano.')}</p>`);
  notice(''); if (!dlg!.contains(document.activeElement) || document.activeElement === dlg || document.activeElement === q('.wr-close')) q('.wr-next').focus(); // the keys work at once
  show(Math.max(0, cards.findIndex(c => c.id === id)), !keep);
}
async function load() {
  const mine = ++run, now = new Date(), asked = period === 'anno' ? `${now.getFullYear()}-01-01` : period === 'inizio' ? '' : iso(new Date(now.getFullYear() - 1, now.getMonth(), now.getDate()));
  notice(`<p role="status">${t('Preparo le schede…')}</p>`);
  try {
    const maybe = <T>(path: string) => api<T>(path).catch(() => null), old = data; // without these only their card is missing
    const [perf, pf, ex, companies, txs] = await Promise.all([api<Performance | {empty: true}>(`/api/performance?benchmark=${INDEX.symbol}${asked && '&start=' + asked}`),
      old ? old.pf : api<Portfolio>('/api/portfolio'), old ? old.ex : maybe<Exposure>('/api/exposure'), old ? old.companies : maybe<Holding[]>('/api/exposure/holdings?bonds=false'), old ? old.txs : maybe<Transaction[]>('/api/transactions')]);
    if (mine !== run) return;
    if (perf.empty) { cards = []; return notice(`<h2>${t('Qui non c\'è ancora niente da raccontare')}</h2><p>${t('Aggiungi titoli e movimenti, poi torna qui.')}</p><a class="btn" href="#movimenti">${t('Vai a Titoli e movimenti')}</a>`) }
    data = {perf, pf, ex, companies, txs, asked}; await redraw(false);
  } catch (e) { if (mine === run) { notice(`<h2>${t('Schede non pronte')}</h2><p class="wr-err"></p><button class="wr-again">${t('Riprova')}</button>`); q('.wr-err').textContent = message(e); q('.wr-again').onclick = load } }
}

async function picture() { // the card on screen, finished even if it is still moving
  play(false); cancelAnimationFrame(frame); paint(cards[at]!);
  const blob = await new Promise<Blob | null>(ok => canvas().toBlob(ok, 'image/png'));
  if (!blob) throw new Error(t('immagine non creata, riprova'));
  return new File([blob], `portafoglio-${period}-${at + 1}-${cards[at]!.id}.png`, {type: 'image/png'});
}
async function save() {
  try {
    const f = await picture(), a = document.createElement('a'); a.href = URL.createObjectURL(f); a.download = f.name; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 10000); toast(t('Immagine salvata'));
  } catch (e) { toast(t('Errore: {0}', message(e))) }
}
async function send() {
  try { await navigator.share({files: [await picture()]}) }
  catch (e) { if ((e as Error).name !== 'AbortError') toast(t('Condivisione non riuscita: usa "Salva immagine"')) }
}
const canSend = () => { try { return !!navigator.canShare?.({files: [new File([''], 'x.png', {type: 'image/png'})]}) } catch { return false } };

function make() {
  const box = dlg = document.createElement('dialog'); box.className = 'wr'; box.setAttribute('aria-label', t('Il mio anno in portafoglio'));
  box.innerHTML = `<div class="wr-bars" aria-hidden="true"></div>
    <div class="wr-top"><button class="wr-play"></button><button class="wr-open" aria-expanded="false" aria-controls="wr-panel">${t('Periodo e privacy')}</button><button class="wr-close">${t('Chiudi')}</button></div>
    <div class="wr-stage"><canvas width="${W}" height="${H}" aria-hidden="true"></canvas><button class="wr-prev" aria-label="${t('Scheda precedente')}"></button><button class="wr-next" aria-label="${t('Scheda successiva')}"></button></div>
    <div class="wr-msg" hidden></div>
    <p class="sr wr-text" aria-live="polite"></p>
    <div class="wr-panel" id="wr-panel">
      <label>${t('Periodo')}<select name="period">${Object.entries(PERIODS).map(([k, l]) => `<option value="${k}">${l}</option>`).join('')}</select></label>
      <label class="tick"><input type="checkbox" name="money"> ${t('Nascondi importi')}</label>
      <label class="tick"><input type="checkbox" name="names"> ${t('Nascondi i nomi dei titoli')}</label>
      <p class="note wr-eye">${t('Gli importi sono nascosti in tutta l\'app. Per metterli nelle schede, riaccendili prima con l\'occhio in alto.')}</p>
      <p class="note">${t('L\'immagine che esce è quella che vedi. Nasce su questo dispositivo e l\'app non la carica da nessuna parte.')}</p>
      <p class="note wr-skip"></p>
      <button class="wr-last">${t('Vai al riepilogo')}</button>
    </div>
    <div class="wr-out"><button class="wr-save">${t('Salva immagine')}</button><button class="wr-send primary">${t('Condividi')}</button></div>`;
  document.body.append(box);
  const panel = (on: boolean) => { box.classList.toggle('opts-on', on); q('.wr-open').setAttribute('aria-expanded', String(on)); if (on) play(false) };
  q('.wr-play').onclick = () => { if (box.classList.contains('paused') && at === cards.length - 1) show(0); play(box.classList.contains('paused')) };
  q('.wr-open').onclick = () => panel(!box.classList.contains('opts-on'));
  q('.wr-close').onclick = () => box.close();
  q('.wr-last').onclick = () => { panel(false); play(false); show(cards.length - 1) };
  q('.wr-save').onclick = save; q('.wr-send').onclick = send; q('.wr-send').hidden = !canSend(); q('.wr-save').classList.toggle('primary', !canSend());
  q('[name=period]').onchange = e => { period = (e.target as HTMLSelectElement).value as Period; play(false); load() };
  box.querySelectorAll<HTMLInputElement>('[type=checkbox]').forEach(x => x.onchange = () => { play(false); if (data) redraw(true) });
  q('.wr-bars').addEventListener('animationend', () => at < cards.length - 1 ? show(at + 1) : play(false));
  q('.wr-msg').addEventListener('click', e => { if ((e.target as Element).closest('a')) box.close() });
  // tap on the two sides, or swipe
  let x0 = 0, y0 = 0, swiped = false; const stage = q('.wr-stage');
  stage.addEventListener('pointerdown', e => { x0 = e.clientX; y0 = e.clientY; swiped = false; if (box.classList.contains('opts-on')) { panel(false); swiped = true } });
  stage.addEventListener('pointerup', e => { const dx = e.clientX - x0; if (!swiped && Math.abs(dx) > 40 && Math.abs(dx) > Math.abs(e.clientY - y0)) { swiped = true; go(at + (dx < 0 ? 1 : -1)) } });
  const turn = (e: MouseEvent) => { if (swiped && e.detail) return; go(at + (e.currentTarget === q('.wr-next') ? 1 : -1)) };
  q('.wr-prev').onclick = q('.wr-next').onclick = turn;
  box.addEventListener('keydown', e => {
    if (!cards.length || (e.target as Element).matches('select') || e.ctrlKey || e.metaKey || e.altKey) return;
    const to = {ArrowRight: at + 1, ArrowLeft: at - 1, Home: 0, End: cards.length - 1}[e.key as 'Home'];
    if (to != null) { e.preventDefault(); go(to) }
  });
  box.addEventListener('close', () => { run++; cancelAnimationFrame(frame); data = null; cards = []; canvas().width = W; q('.wr-text').textContent = ''; q('.wr-bars').innerHTML = '' }); // nothing of the portfolio stays behind
}

export async function open() {
  if (!dlg) {
    await new Promise<unknown>((ok, no) => { const l = document.createElement('link'); l.rel = 'stylesheet'; l.href = sheet; l.onload = ok; l.onerror = () => { l.remove(); no(new Error(t('pagina non scaricata, riprova'))) }; document.head.append(l) });
    if (!dlg) make();
  }
  if (!dlg || dlg.open) return;
  const money = check('money'); money.checked = true; money.disabled = p.hide; q('.wr-eye').hidden = !p.hide; // amounts always start hidden
  dlg.classList.remove('opts-on'); q('.wr-open').setAttribute('aria-expanded', 'false'); play(!calm.matches);
  dlg.showModal(); q('.wr-close').focus(); await load();
}
