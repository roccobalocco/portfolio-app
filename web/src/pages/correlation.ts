// Analysis: correlation and share of risk
import {$} from '../lib/dom';
import {esc, num, pct} from '../lib/format';
import {forms} from '../lib/forms';
import {t} from '../lib/lang';
import {chart, heat, instead} from '../lib/panes';
import {narrow} from '../lib/plot';
import {mark} from '../lib/terms';
import {C} from '../lib/theme';
import type {Correlation} from '../lib/types';
export function renderCorr(c: Correlation) {
  $('b-corr').hidden = !c.matrix?.length;
  if (!c.matrix || !c.matrix.length) { $('b-corr-note').textContent = c.error || t('Storico comune insufficiente.'); $('b-risk').innerHTML = ''; return }
  const cut = (l: string) => l.replace(/UCITS ETF|USD|EUR|\(Acc\)|\(Dist\)|Swap|Screened|1C|iShares|Xtrackers|Amundi IS|Amundi|Core/g, '').replace(/\s+/g, ' ').trim();
  // two funds on the same index get the issuer back: equal names would merge into one row
  const short = c.labels.map((l, i) => c.labels.some((x, j) => j !== i && cut(x) === cut(l)) ? `${l.split(' ')[0]} ${cut(l)}` : cut(l));
  const risk = c.labels.map((l, i) => ({l, w: c.weight[i]!, r: c.risk[i]!})).sort((a, b) => b.r - a.r);
  $('b-risk').innerHTML = `<thead><tr><th>${t('Titolo')}</th><th class="num">${t('Peso')}</th><th class="num">${t('Quota di rischio')}</th></tr></thead><tbody>${risk.map(x => `<tr><td class="name"><b>${esc(x.l)}</b></td><td class="num">${pct(x.w, 1, false)}</td><td class="num"><b>${pct(x.r, 1, false)}</b></td></tr>`).join('')}</tbody>`; mark($('b-risk'));
  forms('b-corr', ['mappa', 'tabella'], f => f === 'tabella' ? pairs(c.matrix, short) : chart('b-corr', '', [{z: c.matrix, x: short, y: short, type: 'heatmap', zmin: -1, zmax: 1,
    colorscale: [[0, C.dneg], [0.5, C.dmid], [1, C.dpos]], xgap: 2, ygap: 2,
    text: c.matrix.map(r => r.map(v => v == null || narrow() ? '' : num(v))), texttemplate: '%{text}', textfont: {size: 11},
    hovertemplate: '%{y} · %{x}: %{z:.2f}<extra></extra>', colorbar: {thickness: 10, outlinewidth: 0}}],
    {margin: {l: 170, r: 16, t: 8, b: 130}, hovermode: 'closest', xaxis: {tickangle: -35, gridcolor: 'rgba(0,0,0,0)'}, yaxis: {autorange: 'reversed', gridcolor: 'rgba(0,0,0,0)'}}));
  $('b-corr-note').textContent = t('{0} mesi, da {1} a {2}.', c.months, c.from!, c.to!);
}
const ENDS = 10; // pairs shown at each end of a long list
function pairs(m: Correlation['matrix'], names: string[]) {
  const all = m.flatMap((r, i) => r.slice(0, i).map((v, j) => ({v, a: names[j]!, b: names[i]!}))).filter((x): x is {v: number; a: string; b: string} => x.v != null).sort((a, b) => b.v - a.v), cut = all.length > ENDS * 2;
  const row = (x: typeof all[number]) => `<tr><td>${t('{0} <span class="muted">con</span> {1}', esc(x.a), esc(x.b))}</td>${heat(x.v, 1, `<b>${num(x.v)}</b>`)}</tr>`;
  const part = (title: string, l: typeof all) => `<div><h4>${title}</h4><table class="pairs"><thead class="sr"><tr><th>${t('Coppia')}</th><th>${t('Correlazione')}</th></tr></thead><tbody>${l.map(row).join('')}</tbody></table></div>`;
  instead('b-corr', cut ? t('Le {0} coppie più simili e le {0} più diverse, su {1}.', ENDS, all.length) : t('Tutte le coppie, dalla più simile alla più diversa.'),
    all.length ? cut ? `<div class="grid g2">${part(t('Si muovono più insieme'), all.slice(0, ENDS))}${part(t('Si muovono meno insieme'), all.slice(-ENDS).reverse())}</div>` : part(t('Correlazione di ogni coppia'), all) : `<p class="muted">${t('Serve almeno una coppia di titoli.')}</p>`);
}
