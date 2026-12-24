// The portfolio as a strip: one segment per region, the desired weights underneath
import {$} from '../lib/dom';
import {esc, eur, pct} from '../lib/format';
import {S} from '../lib/state';
let ribSel = null;
function byRegion(targets) { // regions inside the strategy (all of them when there is none) with current and desired share
  const g = {}, some = Object.keys(targets).length;
  Object.keys(targets).forEach(k => g[k] = 0);
  S.pf.positions.filter(p => p.qty > 0).forEach(p => { const k = p.region || 'n/d'; if (!some || k in targets) g[k] = (g[k] || 0) + p.value });
  const tot = Object.values(g).reduce((a, v) => a + v, 0), sum = Object.values(targets).reduce((a, v) => a + v, 0);
  return {tot, rows: Object.entries(g).map(([k, v]) => ({k, v, now: tot ? v / tot : 0, want: sum ? targets[k] / sum : null})).sort((a, b) => b.v - a.v)};
}
export function renderRibbon() {
  const {tot, rows} = byRegion(S.strats[S.picked]?.targets || {}); if (!tot) { $('ribbon').innerHTML = ''; return }
  const plan = rows.some(r => r.want != null), far = rows.reduce((a, r) => Math.abs(r.now - r.want) > Math.abs(a.now - a.want) ? r : a, rows[0]);
  const s = rows.find(r => r.k === ribSel) || (plan ? far : rows[0]), gap = (s.want - s.now) * tot, focus = document.activeElement?.dataset?.r;
  const text = r => `${r.k}: ${pct(r.now, 1, false)}${r.want == null ? '' : `, desiderato ${pct(r.want, 1, false)}`}`;
  $('ribbon').innerHTML = `<div class="rib" role="group" aria-label="Pesi attuali per regione">${rows.filter(r => r.v > 0).map(r => `<button data-r="${esc(r.k)}" style="flex-grow:${r.now}" aria-pressed="${r === s}" aria-label="${esc(text(r))}" title="${esc(text(r))}"><span>${esc(r.k)}</span><span>${pct(r.now, 0, false)}</span></button>`).join('')}</div>
    ${plan ? `<div class="rib want" aria-hidden="true">${rows.map(r => `<i class="${r === s ? 'on' : ''}" style="flex:${r.want} 1 0"></i>`).join('')}</div>` : ''}
    <p aria-live="polite">${esc(text(s))}${plan ? `. ${Math.abs(gap) < 1 ? 'In linea.' : gap > 0 ? `Mancano ${eur(gap, 0)}.` : `${eur(-gap, 0)} di troppo.`}${s === far && !ribSel ? ' È lo scarto maggiore.' : ''}` : ''}</p>`;
  $('ribbon').querySelectorAll('button').forEach(b => { b.onclick = () => { ribSel = b.dataset.r; renderRibbon() }; if (b.dataset.r === focus) b.focus() });
}
