import {esc} from './format';
import {t} from './lang';
import {mark} from './terms';
/** Element of index.html. The type is the caller's claim: ids are checked by the smoke test. */
export const $ = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T;
export const input = (id: string) => $<HTMLInputElement>(id);
export const select = (id: string) => $<HTMLSelectElement>(id);
export const button = (id: string) => $<HTMLButtonElement>(id);
export const dialog = (id: string) => $<HTMLDialogElement>(id);
export const form = (id: string) => $<HTMLFormElement>(id);
export const message = (e: unknown) => e instanceof Error ? e.message : String(e);
let hide = 0;
export function toast(msg: string) {
  const box = $('toast'); (document.querySelector('dialog[open]') || document.body).append(box);
  box.textContent = msg; box.classList.add('show'); clearTimeout(hide); hide = window.setTimeout(() => box.classList.remove('show'), 2600);
}
const waits = new WeakMap<Element, number>();
/** Calls may be nested: the wait ends with the last one. */
export function busy(el: Element | null, on: boolean) {
  if (!el) return;
  const n = Math.max(0, (waits.get(el) ?? 0) + (on ? 1 : -1)), was = el.classList.contains('wait'); waits.set(el, n);
  el.classList.toggle('wait', n > 0); el.setAttribute('aria-busy', String(n > 0));
  if (el.matches('.view') && was !== n > 0) { if (n) block(el as HTMLElement); else blocked.get(el)?.() }
}
const usual: Record<string, number> = {'v-analisi': 4, 'v-simulazioni': 4}, blocked = new WeakMap<Element, () => void>(); // seconds, until this visit has measured its own
/** A whole page: nothing in it can be used, and a line says how long it takes. The menu stays free. */
function block(v: HTMLElement) {
  const from = Date.now(), about = Math.max(2, Math.round(usual[v.id] ?? 2)), focus = document.activeElement, box = document.createElement('div');
  box.className = 'waiting'; box.innerHTML = `<b role="status">${esc(t('Calcolo in corso…'))}</b><span></span>`;
  const tick = () => { const s = Math.floor((Date.now() - from) / 1000); box.lastElementChild!.textContent = (s > about * 2 ? t('Più del solito: forse sto scaricando prezzi nuovi.') : t('Di solito circa {0} secondi.', about)) + ` ${s} s` };
  tick(); const clock = setInterval(tick, 1000);
  v.inert = true; v.after(box);
  blocked.set(v, () => {
    clearInterval(clock); box.remove(); v.inert = false;
    const s = (Date.now() - from) / 1000; if (s > .5) usual[v.id] = s; // less: the answer was already there
    if (focus && v.contains(focus) && document.activeElement === document.body) (focus as HTMLElement).focus({preventScroll: true});
  });
}
export type Fact = [label: string, value: string | number, cls?: string, small?: string];
export const facts = (id: string, list: Fact[]) => { $(id).innerHTML = list.map(([l, v, c, s]) => `<div><dt>${esc(l)}</dt><dd class="${c || ''}">${esc(v)}${s ? `<small>${esc(s)}</small>` : ''}</dd></div>`).join(''); mark($(id)) };
// two-step confirm on the button itself (confirm() is not used)
const armed = new WeakMap<HTMLElement, () => void>();
export function confirmBtn(b: HTMLElement, fn: () => unknown) {
  const disarm = armed.get(b);
  if (disarm) { disarm(); Promise.resolve(fn()).catch(e => toast(t('Errore: {0}', message(e)))); return } // one more click must ask again
  const old = b.textContent, clock = setTimeout(() => armed.get(b)?.(), 3000); b.textContent = t('Conferma?');
  armed.set(b, () => { clearTimeout(clock); armed.delete(b); b.textContent = old });
}
