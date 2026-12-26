// The instruments used in place of yours for the years before their first price, and how similar they are
import {esc, fmtDate, pct} from './format';
import {t} from './lang';
import {p, save} from './prefs';
import type {History, N} from './types';
/** The person's choice for the years before the first price of an instrument: true = no substitutes. One for the whole app. */
export const ownOnly = () => p.ctl.past === 'own';
export function initPast(change: () => void) {
  const all = document.querySelectorAll<HTMLSelectElement>('[data-past]');
  all.forEach(x => { x.value = ownOnly() ? 'own' : ''; x.onchange = () => { if (x.value) p.ctl.past = x.value; else delete p.ctl.past; save(); all.forEach(y => { y.value = x.value }); if (x.closest('#v-analisi')) change() } });
}
/** The bands chosen by the user: 95% good, 85% medium, below it the result changes; the server refuses less than 75%. */
const band = (x: N) => x == null ? ['alert', t('⚠ similarità non misurabile')] : x >= .95 ? ['good', t('✓ buono')] : x >= .85 ? ['', t('≈ medio')] : ['alert', t('⚠ cambia il risultato')];
const share = (x: N) => x == null ? '' : `${pct(x, 0, false)} `;
/** The line that is always visible: whole sentences, so each language can order them its own way. */
function summary(n: number, known: History['proxies'], refused: number) {
  if (!n) return refused === 1 ? t('Nessun sostituto usato, uno scartato') : t('Nessun sostituto usato, {0} scartati', refused);
  const off = n - known.length, min = share(known[0]?.similarity ?? null);
  if (n === 1) return off ? t('Storico allungato con un sostituto, 1 non misurabile') : t('Storico allungato con un sostituto, similarità minima {0}', min);
  if (!off) return t('Storico allungato con {0} sostituti, similarità minima {1}', n, min);
  if (!known.length) return t('Storico allungato con {0} sostituti, {1} non misurabili', n, off);
  return off === 1 ? t('Storico allungato con {0} sostituti, similarità minima {1}, 1 non misurabile', n, min) : t('Storico allungato con {0} sostituti, similarità minima {1}, {2} non misurabili', n, min, off);
}
export function substitutes(h: History, open = false) {
  const {proxies, refused} = h, bad = proxies.filter(x => x.similarity == null || x.similarity < .85), known = proxies.filter(x => x.similarity != null), worst = proxies[0];
  if (h.own_only) return `<p class="note" style="margin:6px 0 10px">${t('Calcolato solo con i dati dei tuoi titoli, senza sostituti. Se il periodo è corto può saltare le grandi crisi, e i risultati sembrano migliori.')}</p>`;
  if (!worst && !refused.length) return '';
  const names = [...new Set(bad.map(x => x.asset))].map(esc).join(', ');
  return (bad.length ? `<div class="warn">${bad.some(x => x.similarity == null) ? t('<b>⚠ Risultato poco affidabile.</b> Per {0} una parte dello storico viene da uno strumento scelto da te, che non si può confrontare con il titolo, o che si muove in modo diverso: i numeri cambiano, e non poco.', names)
    : t('<b>⚠ Risultato poco affidabile.</b> Per {0} una parte dello storico viene da uno strumento che si muove in modo diverso: i numeri cambiano, e non poco.', names)}</div>` : '') +
    `<details class="note" style="margin:6px 0 10px"${open && bad.length ? ' open' : ''}><summary>${summary(proxies.length, known, refused.length)}</summary>
    <ul class="subs">${proxies.map(x => { const [cls, text] = band(x.similarity); return `<li><span class="tag ${cls}">${share(x.similarity)}${text}</span> ${t('<b>{0}</b> al posto di {1}, {2} – {3}', esc(x.proxy), esc(x.asset), fmtDate(x.from), fmtDate(x.to))}</li>` }).join('')}
    ${refused.map(x => `<li><span class="tag">${share(x.similarity)}${t('✕ non usato')}</span> ${x.similarity == null ? t('<b>{0}</b> per {1}: meno di un anno di prezzi in comune', esc(x.proxy), esc(x.asset)) : t('<b>{0}</b> per {1}: sotto il minimo del 75%', esc(x.proxy), esc(x.asset))}</li>`).join('')}</ul>
    <p>${t('La percentuale dice quanto il sostituto si è mosso come il titolo, nella direzione e nell\'ampiezza, settimana per settimana e in euro.')}</p></details>`;
}
/** Which instrument decides the first day. */
export const limited = (h: History) => t('Lo storico parte dal {0} per via di {1}.', fmtDate(h.limit.date), esc(h.limit.label));
