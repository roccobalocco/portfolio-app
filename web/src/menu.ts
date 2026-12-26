// The two menus of the header: popovers, so the browser closes them on Esc or on a click outside
import {$} from './lib/dom';
import {esc} from './lib/format';
import {t} from './lib/lang';
const button = (m: Element) => document.querySelector<HTMLElement>(`[popovertarget="${m.id}"]`)!;
document.addEventListener('beforetoggle', e => {
  const m = e.target as HTMLElement; if (!m.matches('.menu')) return;
  const b = button(m), r = b.getBoundingClientRect(); b.setAttribute('aria-expanded', String((e as ToggleEvent).newState === 'open'));
  m.style.setProperty('--top', r.bottom + 6 + 'px'); m.style.setProperty('--left', r.left + 'px'); m.style.setProperty('--right', document.documentElement.clientWidth - r.right + 'px');
}, true);
document.addEventListener('click', e => { // before the action itself: a window opened from here gives the focus back to the menu button
  const at = e.target as Element, m = at.closest<HTMLElement>('.menu'); if (m && at.closest('a, button')) { m.hidePopover(); button(m).focus() }
}, true);
document.addEventListener('keydown', e => {
  const step = {ArrowDown: 1, ArrowUp: -1, Home: 0, End: 0}[e.key]; if (step === undefined) return;
  const at = e.target as Element; if (at.matches('.menu input')) return; // the colours use the arrows
  const b = at.closest('[popovertarget]'), m = b ? $(b.getAttribute('popovertarget')!) : at.closest<HTMLElement>('.menu'); if (!m || b && !step) return;
  e.preventDefault(); if (b) m.showPopover();
  const all = [...m.querySelectorAll<HTMLElement>('a, button')].filter(x => x.getClientRects().length), i = all.indexOf(at as HTMLElement);
  all.at(e.key === 'Home' ? 0 : e.key === 'End' ? -1 : i < 0 ? (step > 0 ? 0 : -1) : (i + step) % all.length)!.focus();
});
let more = ''; // the button of a group shows the open page when that page is inside the group
export function menuHere() {
  const a = document.querySelector('#pages a.on'); more ||= $('more-now').innerHTML;
  $('more').classList.toggle('on', !!a); $('more-now').innerHTML = a ? t('{0}<span class="sr">, altre pagine</span>', esc((a.firstChild as Text).data)) : more;
}
