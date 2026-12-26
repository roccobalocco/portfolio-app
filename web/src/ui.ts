// Lists the user can reorder and switch on or off (cards, columns, indicators), cards, long notes and long lists.
import {esc} from './lib/format';
import {t} from './lib/lang';
import {fit} from './lib/plot';
import {p, save} from './lib/prefs';
export {p, save, fit};
export type Item = [key: string, label: string, on?: boolean];
export interface List { view: string; title: string; items: Item[]; change: () => void; cards?: boolean; locked?: string[]; presets?: Record<string, string[]> }
export interface ItemState { key: string; label: string; on: boolean }
export const LISTS: Record<string, List> = {};
export const list = (id: string, view: string, title: string, items: Item[], change: () => void, opt: Pick<List, 'cards' | 'locked' | 'presets'> = {}) => { LISTS[id] = {view, title, items, change, ...opt} };
export function state(id: string): ItemState[] { // every item with its position; items added by an update appear at the end
  const items = LISTS[id]!.items, s = p.lists[id] || {order: [], off: []}, by = new Map(items.map(i => [i[0], i]));
  const order = [...s.order.filter(k => by.has(k)), ...items.map(i => i[0]).filter(k => !s.order.includes(k))];
  return order.map(k => { const i = by.get(k)!; return {key: k, label: i[1], on: s.order.includes(k) ? !s.off.includes(k) : i[2] !== false} });
}
export const keys = (id: string) => state(id).filter(x => x.on).map(x => x.key);
export function put(id: string, st: ItemState[]) { p.lists[id] = {order: st.map(x => x.key), off: st.filter(x => !x.on).map(x => x.key)}; save(); LISTS[id]!.change() }

// ---- cards
export const box = (view: string) => document.querySelector<HTMLElement>(`#v-${view} .cards`);
const name = (c: HTMLElement) => c.dataset.card!;
export const isWide = (view: string, c: HTMLElement) => p.wide[view + '/' + name(c)] ?? c.hasAttribute('data-wide');
export function layout(view: string) {
  const b = box(view); if (!b) return;
  const cards = new Map([...b.querySelectorAll<HTMLElement>(':scope > [data-card]')].map(c => [name(c), c]));
  state('cards-' + view).forEach(x => { const c = cards.get(x.key)!; c.hidden = !x.on; c.classList.toggle('wide', isWide(view, c)); if ('extra' in c.dataset) shut(view, c); b.append(c) });
  fit(b);
}
// extra cards start closed; tag and button sit next to the h3 because the pages rewrite its text
const moreKey = (view: string, c: HTMLElement) => `more:${view}/${name(c)}`;
function shut(view: string, c: HTMLElement) {
  const open = !!p.ctl[moreKey(view, c)], b = c.querySelector(':scope > .top > button')!;
  c.classList.toggle('shut', !open); b.textContent = open ? t('Nascondi') : t('Mostra');
  b.setAttribute('aria-expanded', String(open)); b.setAttribute('aria-label', `${b.textContent}: ${c.dataset.title}`);
}
function initTop(view: string, c: HTMLElement) {
  const top = document.createElement('div'), title = document.createElement('div'), h = c.querySelector(':scope > h3')!;
  top.className = 'top'; h.before(top); title.append(h); top.append(title);
  if (c.dataset.exp) title.insertAdjacentHTML('beforeend', `<span class="tag exp" title="${esc(c.dataset.exp)}">${t('Sperimentale')}</span>`);
  if (!('extra' in c.dataset)) return;
  const b = document.createElement('button'); b.type = 'button'; top.append(b);
  b.onclick = () => { const k = moreKey(view, c); if (p.ctl[k]) delete p.ctl[k]; else p.ctl[k] = true; save(); shut(view, c); fit(c) };
}
export function initCards() {
  document.querySelectorAll<HTMLElement>('.cards').forEach(b => {
    const view = b.closest('.view')!.id.slice(2), cards = [...b.children] as HTMLElement[];
    b.querySelectorAll<HTMLElement>(':scope > :is([data-extra], [data-exp])').forEach(c => initTop(view, c));
    list('cards-' + view, view, t('Riquadri'), cards.map(c => [name(c), c.dataset.title!]), () => layout(view), {cards: true}); layout(view);
  });
}

// ---- long explanations start closed; notes in a row share one block
export function foldNotes(root: ParentNode) {
  root.querySelectorAll('p.note:not([id])').forEach(x => {
    if (x.textContent.trim().length <= 160 || x.closest('details.note')) return;
    let d = x.previousElementSibling;
    if (!d?.matches('details.fold')) { d = document.createElement('details'); d.className = 'note fold'; d.innerHTML = `<summary>${t('Dettagli')}</summary>`; x.before(d) }
    x.className = ''; d.append(x);
  });
}

// ---- long lists: this only marks them, the style sheet cuts them on small screens
const CAP = 10;
function capLists() {
  document.querySelectorAll('main :is(.scroll, .hbars, .adm)').forEach(el => {
    const table = el.querySelector('table'), n = table ? table.tBodies[0]?.rows.length || 0 : el.querySelectorAll(':scope > .r').length;
    const cap = n > CAP && !table?.querySelector('tbody :is(input:not([type=checkbox], [type=file]), select)'); // never hide fields to fill in
    el.classList.toggle('cap', cap); if (!cap) return;
    let b = el.nextElementSibling as HTMLButtonElement | null;
    if (!b?.matches('.capb')) {
      const made = b = document.createElement('button'); made.type = 'button'; made.className = 'capb'; el.after(made);
      made.onclick = () => { el.classList.toggle('all'); capLists(); if (!el.classList.contains('all')) made.scrollIntoView({block: 'center'}) };
    }
    const all = el.classList.contains('all'), s = all ? t('Mostra meno') : Number(table?.dataset.total) > n ? t('Mostra i primi {0}', n) : t('Mostra tutti ({0})', n);
    if (b.textContent !== s) { b.textContent = s; b.setAttribute('aria-expanded', String(all)) } // unchanged text must not wake the observer again
  });
}
export function initCaps() {
  new MutationObserver(ms => ms.some(m => !(m.target as Element).closest('.plot')) && capLists()).observe(document.querySelector('main')!, {childList: true, subtree: true}); capLists();
}

// ---- controls that keep their value: any element with data-keep
export function initKeep() {
  document.querySelectorAll<HTMLInputElement>('[data-keep]').forEach(x => {
    const v = p.ctl[x.id], check = x.type === 'checkbox';
    if (v !== undefined) { if (check) x.checked = v === true; else x.value = String(v) }
    x.addEventListener('change', () => { p.ctl[x.id] = check ? x.checked : x.value; save() });
  });
}
