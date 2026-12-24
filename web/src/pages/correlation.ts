// Analysis: correlation and share of risk
import {$} from '../lib/dom';
import {esc, num, pct} from '../lib/format';
import {narrow, plot} from '../lib/plot';
import {mark} from '../lib/terms';
import {C} from '../lib/theme';
import type {Correlation} from '../lib/types';
export function renderCorr(c: Correlation) {
  $('b-corr').hidden = !c.matrix?.length;
  if (!c.matrix || !c.matrix.length) { $('b-corr-note').textContent = c.error || 'Storico comune insufficiente.'; $('b-risk').innerHTML = ''; return }
  const cut = (l: string) => l.replace(/UCITS ETF|USD|EUR|\(Acc\)|\(Dist\)|Swap|Screened|1C|iShares|Xtrackers|Amundi IS|Amundi|Core/g, '').replace(/\s+/g, ' ').trim();
  // two funds on the same index get the issuer back: equal names would merge into one row
  const short = c.labels.map((l, i) => c.labels.some((x, j) => j !== i && cut(x) === cut(l)) ? `${l.split(' ')[0]} ${cut(l)}` : cut(l));
  const risk = c.labels.map((l, i) => ({l, w: c.weight[i]!, r: c.risk[i]!})).sort((a, b) => b.r - a.r);
  $('b-risk').innerHTML = `<thead><tr><th>Titolo</th><th class="num">Peso</th><th class="num">Quota di rischio</th></tr></thead><tbody>${risk.map(x => `<tr><td class="name"><b>${esc(x.l)}</b></td><td class="num">${pct(x.w, 1, false)}</td><td class="num"><b>${pct(x.r, 1, false)}</b></td></tr>`).join('')}</tbody>`; mark($('b-risk'));
  plot('b-corr', [{z: c.matrix, x: short, y: short, type: 'heatmap', zmin: -1, zmax: 1,
    colorscale: [[0, C.dneg], [0.5, C.dmid], [1, C.dpos]], xgap: 2, ygap: 2,
    text: c.matrix.map(r => r.map(v => v == null || narrow() ? '' : num(v))), texttemplate: '%{text}', textfont: {size: 11},
    hovertemplate: '%{y} · %{x}: %{z:.2f}<extra></extra>', colorbar: {thickness: 10, outlinewidth: 0}}],
    {margin: {l: 170, r: 16, t: 8, b: 130}, hovermode: 'closest', xaxis: {tickangle: -35, gridcolor: 'rgba(0,0,0,0)'}, yaxis: {autorange: 'reversed', gridcolor: 'rgba(0,0,0,0)'}});
  $('b-corr-note').textContent = `${c.months} mesi, da ${c.from} a ${c.to}.`;
}
