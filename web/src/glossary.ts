// Technical terms explained: a dotted word (or a "?") opens a short text with a link; "Glossario" lists them all.
import {$, dialog, input} from './lib/dom';
import {esc} from './lib/format';
import {LANG, LOCALE, t} from './lib/lang';
import {TERMS, type Term} from './glossary-terms';
const KEY = new Map(Object.entries(TERMS).flatMap(([k, term]) => term[2].split('|').filter(Boolean).map((w): [string, string] => [w.toLowerCase(), k])));
const RE = new RegExp(`(?<![\\p{L}\\d])(${[...KEY.keys()].sort((a, b) => b.length - a.length).map(w => w.replace(/[.()]/g, '\\$&')).join('|')})(?![\\p{L}\\d])`, 'iu');

// ---- words that open the explanation. Call mark after drawing: it adds only what is missing, once for each box
const IN = 'h2, h3, h4, p, li, dt, dd small, label, th, #b-metrics td:first-child, #lab-metrics td:first-child';
const OUT = 'a, button, select, textarea, summary, .name, .tag, .tick, .checks, .drop, .plot, .due, .adm, #ribbon, #imp-out, #fr-notes li, #b-warn p, #dlg-gloss, #dlg-term, #dlg-custom', BOX = 'details, .card, .facts, dialog, .view';
function link(k: string, text?: string) { // a link and not a button: inside a label a button would take the place of the field
  const a = document.createElement('a'); a.href = '#'; a.dataset.g = k; a.className = text ? 'term' : 'term q'; a.textContent = text || '?';
  a.setAttribute('role', 'button'); a.setAttribute('aria-haspopup', 'dialog'); if (!text) a.setAttribute('aria-label', t('Che cos\'è: {0}', TERMS[k]![0]));
  return a;
}
export function mark(root: HTMLElement) {
  // sort buttons and check boxes keep their own click: a "?" next to them
  root.querySelectorAll('button.th, .tick').forEach(b => { const m = RE.exec(b.textContent); if (m && !b.nextElementSibling?.matches('.q')) b.after(link(KEY.get(m[0].toLowerCase())!)) });
  const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT), found: Text[] = [];
  while (w.nextNode()) { const n = w.currentNode as Text, p = n.parentElement!; if (RE.test(n.data) && p.closest(IN) && !p.closest(OUT)) found.push(n) }
  found.forEach(n => {
    const box = n.parentElement!.closest(BOX);
    if (n.parentElement!.matches('label')) { const s = document.createElement('span'); n.replaceWith(s); s.append(n) } // labels are grids: keep the text on one line
    for (let m: RegExpExecArray | null; (m = RE.exec(n.data));) {
      const k = KEY.get(m[0].toLowerCase())!, word = n.splitText(m.index); n = word.splitText(m[0].length);
      if (![...(box || document).querySelectorAll(`[data-g="${k}"]`)].some(a => a.closest(BOX) === box)) word.replaceWith(link(k, word.data));
    }
  });
}

// ---- explanation next to the word (at the bottom on phones), and the whole list
function site(u: string) { // the name, and the language of the page when it is not the one of the app
  const name = u.includes('wikipedia') ? 'Wikipedia' : u.includes('borsaitaliana') ? 'Borsa Italiana' : 'Omni Calculator';
  const lang = name === 'Borsa Italiana' ? 'it' : /(?:\/\/|\.com\/)(\w\w)[./]/.exec(u)?.[1] ?? 'en';
  return lang === LANG ? name : lang === 'it' ? t('{0}, in italiano', name) : t('{0}, in inglese', name);
}
const body = ([, full, , text, ex, url]: Term) => `${full ? `<p class="muted small">${esc(full)}</p>` : ''}<p>${esc(text)}</p>${ex ? `<p>${t('<b>Esempio:</b> {0}', esc(ex))}</p>` : ''}${url ? `<p><a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${t('Approfondisci ({0})<span class="sr">, si apre in una nuova scheda</span>', site(url))}</a></p>` : ''}`;
let from: HTMLElement | null = null;
function show(a: HTMLElement) {
  const d = dialog('dlg-term'), r = a.getBoundingClientRect(), k = a.dataset.g!; from = a;
  $('gl-name').textContent = TERMS[k]![0]; $('gl-text').innerHTML = body(TERMS[k]!); d.style.cssText = ''; d.showModal();
  if (innerWidth <= 760) return;
  const under = r.bottom + 6, fits = under + d.offsetHeight < innerHeight - 8;
  d.style.left = Math.max(8, Math.min(r.left, innerWidth - d.offsetWidth - 16)) + 'px'; d.style.top = (fits ? under : Math.max(8, r.top - d.offsetHeight - 6)) + 'px';
}
function filter() {
  const q = input('gl-find').value.trim().toLowerCase(), all = [...$('gl-list').children] as HTMLDetailsElement[]; let n = 0;
  all.forEach(d => { d.hidden = !d.textContent.toLowerCase().includes(q); if (!d.hidden) n++ });
  all.forEach(d => d.open = !!q && !d.hidden && n <= 3);
  $('gl-count').textContent = n === 1 ? t('1 termine') : n ? t('{0} termini', n) : t('Nessun termine trovato');
}
function all() {
  if (!$('gl-list').children.length) $('gl-list').innerHTML = Object.values(TERMS).sort((a, b) => a[0].localeCompare(b[0], LOCALE, {numeric: true})).map(term => `<details><summary>${esc(term[0])}</summary>${body(term)}</details>`).join('');
  input('gl-find').value = ''; filter(); dialog('dlg-gloss').showModal();
}
document.addEventListener('click', e => {
  const at = e.target as Element, a = at.closest<HTMLElement>('[data-g]'), g = at.closest('[data-gloss]');
  if (a) { e.preventDefault(); show(a) }
  if (g) { g.closest('dialog')?.close(); all() }
});
document.addEventListener('keydown', e => { const a = e.target as HTMLElement; if (e.key === ' ' && a.matches?.('[data-g]')) { e.preventDefault(); show(a) } });
$('gl-find').oninput = filter; $('gl-close').onclick = () => dialog('dlg-gloss').close(); $('gl-ok').onclick = () => dialog('dlg-term').close();
// prices refresh every minute and draw the words again: the focus goes back to the new one
$('dlg-term').addEventListener('close', () => { if (from && !from.isConnected) document.querySelector<HTMLElement>(`.view.on [data-g="${from.dataset.g}"]`)?.focus() });
