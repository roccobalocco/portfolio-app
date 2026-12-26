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
export function busy(el: Element | null, on: boolean) { el?.classList.toggle('wait', on); el?.setAttribute('aria-busy', String(on)) }
export type Fact = [label: string, value: string | number, cls?: string, small?: string];
export const facts = (id: string, list: Fact[]) => { $(id).innerHTML = list.map(([l, v, c, s]) => `<div><dt>${esc(l)}</dt><dd class="${c || ''}">${esc(v)}${s ? `<small>${esc(s)}</small>` : ''}</dd></div>`).join(''); mark($(id)) };
// two-step confirm on the button itself (confirm() is not used)
export function confirmBtn(b: HTMLElement, fn: () => unknown) {
  if (b.dataset.armed) { Promise.resolve(fn()).catch(e => toast(t('Errore: {0}', message(e)))); return }
  const old = b.textContent; b.dataset.armed = '1'; b.textContent = t('Conferma?');
  setTimeout(() => { delete b.dataset.armed; b.textContent = old }, 3000);
}
