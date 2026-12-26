// The portfolio by region with the desired weights: a strip (the usual form), bars, pie or blocks. In every form a region is a button.
import {$} from '../lib/dom';
import {esc, eur, pct} from '../lib/format';
import {forms, type Form} from '../lib/forms';
import {label, t} from '../lib/lang';
import {fits, place, slices, tiles, widthOf} from '../lib/shapes';
import {S} from '../lib/state';
let ribSel: string | null = null;
type Row = ReturnType<typeof byRegion>['rows'][number];
function byRegion(targets: Record<string, number>) { // regions inside the strategy (all of them when there is none) with current and desired share
  const g: Record<string, number> = {}, some = Object.keys(targets).length;
  Object.keys(targets).forEach(k => g[k] = 0);
  S.pf?.positions.filter(p => p.qty > 0).forEach(p => { const k = p.region || 'n/d'; if (!some || k in targets) g[k] = (g[k] || 0) + p.value });
  const tot = Object.values(g).reduce((a, v) => a + v, 0), sum = Object.values(targets).reduce((a, v) => a + v, 0);
  return {tot, rows: Object.entries(g).map(([k, v]) => ({k, v, now: tot ? v / tot : 0, want: sum ? targets[k]! / sum : null})).sort((a, b) => b.v - a.v)};
}
const text = (r: Row) => r.want == null ? `${label(r.k)}: ${pct(r.now, 1, false)}` : t('{0}: {1}, desiderato {2}', label(r.k), pct(r.now, 1, false), pct(r.want, 1, false));
const tap = (r: Row, on: boolean, inside: string, style = '') => `<button data-r="${esc(r.k)}" style="${style}" aria-pressed="${on}" aria-label="${esc(text(r))}" title="${esc(text(r))}">${inside}</button>`;
const cell = (r: Row, d = 0) => `<span>${esc(label(r.k))}</span><span>${pct(r.now, d, false)}</span>`;
/** A pie or blocks too small to touch: the same regions as a row of buttons. */
const chips = (rows: Row[], s: Row) => rows.length ? `<div class="rib-chips" role="group" aria-label="${esc(t('Regioni'))}">${rows.map(r => tap(r, r === s, cell(r))).join('')}</div>` : '';
const H = 200; // of the blocks, as in style.css
const DRAW: Partial<Record<Form, (rows: Row[], s: Row, plan: boolean) => string>> = {
  striscia: (rows, s, plan) => `<div class="rib" role="group" aria-label="${esc(t('Pesi attuali per regione'))}">${rows.filter(r => r.v > 0).map(r => tap(r, r === s, cell(r), `flex-grow:${r.now}`)).join('')}</div>
    ${plan ? `<div class="rib want" aria-hidden="true">${rows.map(r => `<i class="${r === s ? 'on' : ''}" style="flex:${r.want} 1 0"></i>`).join('')}</div>` : ''}`,
  barre: (rows, s, plan) => { const max = Math.max(...rows.flatMap(r => [r.now, r.want ?? 0])), w = (x: number) => (x / max * 100).toFixed(2) + '%';
    return `<div class="rib-bars" role="group" aria-label="${esc(t('Pesi attuali per regione'))}">${rows.map(r => tap(r, r === s, `<span>${esc(label(r.k))}</span><i><i style="width:${w(r.now)}"></i>${r.want == null ? '' : `<u style="left:${w(r.want)}"></u>`}</i><span>${pct(r.now, 0, false)}</span>`)).join('')}</div>${plan ? `<small>${t('La tacca è il peso desiderato.')}</small>` : ''}` },
  torta: (rows, s, plan) => { const cut = rows.length > 6 ? 5 : 6, more = rows.slice(cut), now = [...rows.slice(0, cut).map(r => ({weight: r.now})), ...(more.length ? [{weight: more.reduce((a, r) => a + r.now, 0)}] : [])], on = Math.min(rows.indexOf(s), cut);
    return `<div class="rib-pie"><svg viewBox="-8 0 216 200" aria-hidden="true">${slices(now, i => i === on ? 'on' : '')}</svg>${chips(rows, s)}</div>${more.length ? `<small>${t('Nella torta le {0} regioni più piccole stanno in uno spicchio solo.', more.length)}</small>` : ''}` },
  mappa: (rows, s) => { const own = rows.filter(r => r.v > 0), w = widthOf($('ribbon')), spots = tiles(own.map(r => r.now), w, H), big = own.filter((r, i) => spots[i]!.w > 44 && spots[i]!.h > 44 && fits(spots[i]!, label(r.k)));
    return `<div class="blocks" role="group" aria-label="${esc(t('Pesi attuali per regione'))}">${own.map((r, i) => big.includes(r) ? tap(r, r === s, cell(r), place(spots[i]!, w, H)) : `<i class="${r === s ? 'on' : ''}" style="${place(spots[i]!, w, H)}"></i>`).join('')}</div>${chips(rows.filter(r => !big.includes(r)), s)}` },
};
export function renderRibbon() {
  const {tot, rows} = byRegion(S.strats[S.picked]?.targets || {}); if (!tot) { $('ribbon').innerHTML = ''; return }
  const off = (r: Row) => Math.abs(r.now - (r.want ?? 0));
  const plan = rows.some(r => r.want != null), far = rows.reduce((a, r) => off(r) > off(a) ? r : a, rows[0]!);
  const s = rows.find(r => r.k === ribSel) || (plan ? far : rows[0]!), gap = ((s.want ?? 0) - s.now) * tot;
  forms('ribbon', ['striscia', 'barre', 'torta', 'mappa'], f => {
    const focus = (document.activeElement as HTMLElement | null)?.dataset?.r;
    $('ribbon').innerHTML = `${DRAW[f]!(rows, s, plan)}
    <p aria-live="polite">${esc(text(s))}${plan ? `. ${Math.abs(gap) < 1 ? t('In linea.') : gap > 0 ? t('Mancano {0}.', eur(gap, 0)) : t('{0} di troppo.', eur(-gap, 0))}${s === far && !ribSel ? ' ' + t('È lo scarto maggiore.') : ''}` : ''}</p>`;
    $('ribbon').querySelectorAll('button').forEach(b => { b.onclick = () => { ribSel = b.dataset.r!; renderRibbon() }; if (b.dataset.r === focus) b.focus() });
  });
}
