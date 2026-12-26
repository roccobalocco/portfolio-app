// Whose portfolio this is: the button and the top of the menu, with the name and the sign the person chose.
import {$, input} from './lib/dom';
import {esc} from './lib/format';
import {t} from './lib/lang';
import {look, p, save} from './lib/prefs';
import {wedge} from './lib/shapes';
import {S} from './lib/state';
let who = {name: '', note: t('I dati restano su questo computer')}; // without a login
export function me(name: string, note: string) { who = {name, note}; drawMe() }

/** A pie with the real weights, cut like the logo: the second holding comes out at the top right. */
function pie(values: number[]) {
  const v = values.filter(x => x > 0).sort((a, b) => b - a), sum = v.reduce((a, b) => a + b, 0); if (!sum) return '';
  if (v.length === 1) return '<circle cx="16" cy="16" r="10"/>';
  const first = v.slice(0, 6), rest = sum - first.reduce((a, b) => a + b, 0), parts = [first[1]!, first[0]!, ...first.slice(2), ...(rest > 0 ? [rest] : [])];
  let at = 0;
  return parts.map((x, i) => {
    const a = at, b = at += x / sum * 2 * Math.PI, out = i ? 0 : 2.5, mid = (a + b) / 2;
    return `<path d="${wedge(16, 10, a, b)}" transform="translate(${(out * Math.sin(mid)).toFixed(2)} ${(-out * Math.cos(mid)).toFixed(2)})"/>`;
  }).join('');
}
export function drawMe() {
  const name = p.name.trim() || who.name, letter = [...(name || t('Portafoglio'))][0]!.toUpperCase();
  const sign = `<svg class="sign" viewBox="0 0 32 32" aria-hidden="true">${p.sign === 'pesi' && pie((S.pf?.positions ?? []).map(x => x.value)) || `<text x="16" y="22.5" text-anchor="middle">${esc(letter)}</text>`}</svg>`;
  $('tools-now').innerHTML = sign + (name ? t('<span class="sr">Menu di </span><span class="who">{0}</span>', esc(name)) : `<span class="sr">${t('Menu')}</span><span class="who">${t('Menu')}</span>`);
  $('me-sign').innerHTML = sign; $('me-name').textContent = name || t('Il mio portafoglio'); $('me-note').textContent = who.note;
  document.querySelectorAll<HTMLInputElement>('#me-color input').forEach(x => x.checked = x.value === p.accent);
  input('cz-name').placeholder = who.name;
}
export function initMe(changed: () => void) {
  $('me-color').onchange = e => { p.accent = (e.target as HTMLInputElement).value; save(); look(); changed() };
  drawMe();
}
