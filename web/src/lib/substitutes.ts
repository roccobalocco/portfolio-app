// The instruments used in place of yours for the years before their first price, and how similar they are
import {esc, fmtDate, pct} from './format';
import {p, save} from './prefs';
import type {History, N} from './types';
/** The person's choice for the years before the first price of an instrument: true = no substitutes. One for the whole app. */
export const ownOnly = () => p.ctl.past === 'own';
export function initPast(change: () => void) {
  const all = document.querySelectorAll<HTMLSelectElement>('[data-past]');
  all.forEach(x => { x.value = ownOnly() ? 'own' : ''; x.onchange = () => { if (x.value) p.ctl.past = x.value; else delete p.ctl.past; save(); all.forEach(y => { y.value = x.value }); if (x.closest('#v-analisi')) change() } });
}
/** The bands chosen by the user: 95% good, 85% medium, below it the result changes; the server refuses less than 75%. */
const band = (x: N) => x == null ? ['alert', '⚠ similarità non misurabile'] : x >= .95 ? ['good', '✓ buono'] : x >= .85 ? ['', '≈ medio'] : ['alert', '⚠ cambia il risultato'];
const share = (x: N) => x == null ? '' : `${pct(x, 0, false)} `;
export function substitutes(h: History, open = false) {
  const {proxies, refused} = h, bad = proxies.filter(x => x.similarity == null || x.similarity < .85), known = proxies.filter(x => x.similarity != null), worst = proxies[0];
  if (h.own_only) return '<p class="note" style="margin:6px 0 10px">Calcolato solo con i dati dei tuoi titoli, senza sostituti. Se il periodo è corto può saltare le grandi crisi, e i risultati sembrano migliori.</p>';
  if (!worst && !refused.length) return '';
  const names = [...new Set(bad.map(x => x.asset))].map(esc).join(', ');
  return (bad.length ? `<div class="warn"><b>⚠ Risultato poco affidabile.</b> Per ${names} una parte dello storico viene da uno strumento ${bad.some(x => x.similarity == null) ? 'scelto da te, che non si può confrontare con il titolo, o ' : ''}che si muove in modo diverso: i numeri cambiano, e non poco.</div>` : '') +
    `<details class="note" style="margin:6px 0 10px"${open && bad.length ? ' open' : ''}><summary>${worst ? `Storico allungato con ${proxies.length === 1 ? 'un sostituto' : proxies.length + ' sostituti'}${known[0] ? `, similarità minima ${share(known[0].similarity)}` : ''}${known.length < proxies.length ? `, ${proxies.length - known.length} non misurabil${proxies.length - known.length === 1 ? 'e' : 'i'}` : ''}` : `Nessun sostituto usato, ${refused.length === 1 ? 'uno scartato' : refused.length + ' scartati'}`}</summary>
    <ul class="subs">${proxies.map(x => { const [cls, text] = band(x.similarity); return `<li><span class="tag ${cls}">${share(x.similarity)}${text}</span> <b>${esc(x.proxy)}</b> al posto di ${esc(x.asset)}, ${fmtDate(x.from)} – ${fmtDate(x.to)}</li>` }).join('')}
    ${refused.map(x => `<li><span class="tag">${share(x.similarity)}✕ non usato</span> <b>${esc(x.proxy)}</b> per ${esc(x.asset)}: ${x.similarity == null ? 'meno di un anno di prezzi in comune' : 'sotto il minimo del 75%'}</li>`).join('')}</ul>
    <p>La percentuale dice quanto il sostituto si è mosso come il titolo, nella direzione e nell'ampiezza, settimana per settimana e in euro.</p></details>`;
}
/** Which instrument decides the first day. */
export const limited = (h: History) => `Lo storico parte dal ${fmtDate(h.limit.date)} per via di ${esc(h.limit.label)}.`;
