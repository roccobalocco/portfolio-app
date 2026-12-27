// "Frontiera efficiente" in the simulations page: calculated only on request, it shows and never changes the strategy.
import {$, busy, input, message, select} from '../lib/dom';
import {esc, fmtDate, fmtMonth, num, pct} from '../lib/format';
import {api} from '../lib/api';
import {forms} from '../lib/forms';
import {label, t} from '../lib/lang';
import {bars, chart, instead} from '../lib/panes';
import {annotate, narrow, plot, type Drawn, type Trace} from '../lib/plot';
import {S} from '../lib/state';
import {mark} from '../lib/terms';
import type {FrontierPoint, FrontierPortfolio, FrontierResult, LabRow} from '../lib/types';
import {C, colorFor, CUR as NOW, CUR_EQ as NOW_EQ, FILL, LAB, series, shown, soft} from '../lib/theme';
import {substitutes, ownOnly} from '../lib/substitutes';
import {loadComponents, riskFree, strategyPortfolio} from '../lib/portfolios';
const SHAPES: [symbol: string, text: string][] = [['circle', '●'], ['diamond', '◆'], ['square', '■'], ['triangle-up', '▲'], ['star', '★'], ['triangle-down', '▼'], ['pentagon', '⬟'], ['hexagon', '⬢']];
const BOND = 'Obbligazionario';
type Weights = Record<string, number>;
interface Choices { body: {components: {chain: string[]; label: string; weight: number; group?: string}[]; portfolios: {name: string; weights: Weights}[]; [k: string]: unknown}; warn: string[]; current: string; choices: string }
type Result = FrontierResult & Choices;
let R: Result | null = null, runs = 0, lab = (): LabRow[] => []; // R: last result, with the choices it was made with

const choose = () => { if (R) { drawChart(R); drawWeights(R) } };
export function init(rows: () => LabRow[]) {
  lab = rows; $('fr-form').onsubmit = run;
  $('fr-point').oninput = choose;
  $('fr-vs').onchange = () => { if (R) drawWeights(R) };
}

// ---- request
async function request(): Promise<Choices> {
  const comps = await loadComponents(), byRegion = select('fr-by').value === 'region', bonds = input('fr-bonds').checked;
  const region = (id: number) => S.pf?.positions.find(p => p.id === id)?.region || 'n/d';
  const mine = comps.filter(c => bonds || c.class !== BOND), out = new Set(comps.filter(c => !mine.includes(c)).map(c => c.label));
  const components: Choices['body']['components'] = mine.map(c => ({chain: c.chain, label: c.label, weight: c.weight, ...(byRegion && {group: region(c.asset_id)})}));
  const sum = (list: [string, number][]) => list.reduce<Weights>((w, [k, v]) => ({...w, [k]: (w[k] || 0) + v}), {});
  const warn: string[] = [], current = out.size ? NOW_EQ : NOW;
  const portfolios = [{name: current, weights: sum(mine.map(c => [c.label, c.weight]))}];
  S.strats.forEach(s => {
    const weights = byRegion ? s.targets : sum(strategyPortfolio(s, warn).components.map(c => [c.label, c.weight]));
    if (Object.values(weights).some(v => v > 0)) portfolios.push({name: s.name, weights});
  });
  // the laboratory starts as a copy of the current weights: shown only once it differs
  const test = lab().filter(r => r.w > 0 && !out.has(r.label)), tot = test.reduce((a, r) => a + r.w, 0), all = mine.reduce((a, c) => a + c.weight, 0);
  const now = sum(mine.map(c => [c.label, c.weight / all])), next = sum(test.map(r => [r.label, r.w / tot]));
  if (test.length && Object.keys({...now, ...next}).some(k => Math.abs((now[k] || 0) - (next[k] || 0)) > .001)) {
    test.filter(r => !(r.label in now)).forEach(r => components.push({chain: r.chain, label: r.label, weight: 0})); // instruments tried there, not owned
    portfolios.push({name: LAB, weights: next});
  }
  if (new Set(components.map(c => c.group || c.label)).size < 2)
    throw new Error((byRegion ? t('Servono almeno due regioni da combinare.') : t('Servono almeno due titoli da combinare.')) + (out.size ? ' ' + t('Prova a includere le obbligazioni.') : byRegion ? ' ' + t('Prova a calcolare per singolo titolo.') : ''));
  const min = Number(input('fr-min').value), max = Number(input('fr-max').value), n = Number(input('fr-n').value);
  const limits = [num(min, 0), num(max, 0), num(n, 0)];
  return {body: {components, portfolios, min_w: min / 100, max_w: max / 100, start: input('fr-start').value || null, n, rf: riskFree(), own_only: ownOnly()},
    warn, current, choices: byRegion
      ? out.size ? t('Calcolata per regione, senza obbligazioni, pesi tra {0}% e {1}%, {2} simulazioni.', ...limits) : t('Calcolata per regione, pesi tra {0}% e {1}%, {2} simulazioni.', ...limits)
      : out.size ? t('Calcolata per singolo titolo, senza obbligazioni, pesi tra {0}% e {1}%, {2} simulazioni.', ...limits) : t('Calcolata per singolo titolo, pesi tra {0}% e {1}%, {2} simulazioni.', ...limits)};
}
async function run(e: Event) {
  e.preventDefault(); const b = $<HTMLButtonElement>('fr-go'), msg = $('fr-msg');
  b.disabled = true; msg.className = 'note'; msg.textContent = t('Calcolo in corso…'); busy($('fr-out'), true);
  try {
    const q = await request(), r = await api<FrontierResult>('/api/frontier', {method: 'POST', body: q.body});
    R = {...r, ...q, warnings: [...q.warn, ...r.warnings]}; runs++;
    const at = r.portfolios.find(p => p.name === q.current)?.vol ?? 0, near = r.resampled.reduce((k, p, i) => Math.abs(p.vol - at) < Math.abs(r.resampled[k]!.vol - at) ? i : k, 0);
    input('fr-point').max = String(r.resampled.length - 1); input('fr-point').value = String(near); // start from the risk of today
    const others = r.portfolios.filter(p => p.name !== q.current);
    $('fr-vs').innerHTML = others.map(p => `<option value="${esc(p.name)}">${esc(shown(p.name))}</option>`).join(''); $('fr-vs').parentElement!.hidden = !others.length;
    msg.textContent = q.choices + ' ' + t('Storico: {0} mesi, da {1} a {2}.', r.history.months, fmtMonth(r.history.from), fmtMonth(r.history.to)) + (r.frontier.length < 2 || r.frontier.at(-1)!.vol - r.frontier[0]!.vol < .0005 ? ' ' + t('La frontiera è un punto solo: la combinazione meno rischiosa è anche quella che rende di più.') : '');
    $('fr-out').hidden = false; draw();
  } catch (x) { R = null; $('fr-out').hidden = true; msg.className = 'warn err'; msg.textContent = message(x) }
  finally { b.disabled = false; busy($('fr-out'), false) }
}
const year = (x: number) => pct(x, 1, false);
export const draw = () => { if (R) { drawChart(R); drawList(R); drawWeights(R); drawNotes(R); mark($('fr-out')) } }; // also when the page opens again: colours may have changed

// ---- chart
interface Mark extends FrontierPortfolio { shape: [symbol: string, text: string]; color: string; ref?: boolean }
/** A region, translated, or the name of an asset. */
const entry = (R: Result, k: string) => R.body.components.some(c => c.group === k) ? label(k) : k;
const LEAST = t('Rischio minimo'), BEST = t('Massimo Sharpe');
const marks = (R: Result): Mark[] => [...R.portfolios.map((p, i) => ({...p, name: shown(p.name), shape: SHAPES[i % SHAPES.length]!, color: colorFor(p.name)})),
  ...([[LEAST, R.references.min_variance, 'circle-open', '○'], [BEST, R.references.max_sharpe, 'diamond-open', '◇'], [t('Pesi uguali'), R.references.equal_weight, 'square-open', '□']] as const)
    .flatMap(([name, p, ...shape]): Mark[] => p ? [{...p, name, shape, color: C.ink, ref: true}] : [])];
async function drawChart(R: Result) {
  const hue = series(6), assets = R.assets.map(a => ({...a, label: entry(R, a.label)})), pts = marks(R), sel = R.resampled[Number(input('fr-point').value)]!, el = $<Drawn>('fr-plot');
  const xs = [...R.assets, ...pts, ...R.frontier, ...R.resampled].map(p => p.vol), ys = [...R.assets, ...pts, ...R.frontier].map(p => p.ret).concat(R.band.flatMap(b => [b.lo, b.hi]));
  const span = (v: number[]): Span => { const a = Math.min(...v), b = Math.max(...v), m = Math.max((b - a) * .07, (.02 - b + a) / 2); return [a - m, b + m] }, X = span(xs), Y = span(ys);
  type P = FrontierPoint & {name?: string; label?: string};
  const line = (list: P[], name: string, color: string, width: number, extra?: Trace): Trace => ({x: list.map(p => p.vol), y: list.map(p => p.ret), name, type: 'scatter', mode: 'lines', line: {color, width}, hovertemplate: t('{0}<br>rischio %{x:.1%}, rendimento %{y:.1%}<extra></extra>', name), ...extra});
  const dots = (list: P[], marker: object, extra?: Trace): Trace => ({x: list.map(p => p.vol), y: list.map(p => p.ret), text: list.map(p => esc(p.name || p.label)), type: 'scatter', mode: 'markers', marker, showlegend: false, hovertemplate: t('{0}<br>rischio %{x:.1%}, rendimento %{y:.1%}<extra></extra>', '%{text}'), ...extra});
  const edge = (k: 'lo' | 'hi', extra?: Trace): Trace => ({x: R.band.map(b => b.vol), y: R.band.map(b => b[k]), type: 'scatter', mode: 'lines', line: {width: 0}, hoverinfo: 'skip', showlegend: false, ...extra});
  await plot('fr-plot', [
    edge('hi'), edge('lo', {fill: 'tonexty', fillcolor: soft(hue), name: t('Incertezza (8 simulazioni su 10)'), showlegend: true}),
    line(R.frontier, t('Frontiera semplice'), C.muted, 1.5),
    line(R.resampled, t('Frontiera ricampionata'), hue, 4, {meta: 'pick'}),
    dots(assets, {color: C.other, size: 6, opacity: .7}, {name: R.body.components.some(c => c.group) ? t('Singole regioni') : t('Singoli titoli'), showlegend: true}),
    dots([{...sel, name: t('Punto scelto')}], {color: hue, size: 24, symbol: 'circle-open', line: {width: 3}}), // a ring: what is under it stays visible
    dots(pts, {color: pts.map(p => p.color), size: 12, symbol: pts.map(p => p.shape[0]), line: {width: pts.map(p => p.ref ? 2 : 1), color: pts.map(p => p.ref ? p.color : C.panel)}}),
  ], {hovermode: 'closest', uirevision: runs, margin: {l: 60, r: 16, t: 8, b: 52}, legend: {orientation: 'h', y: -.2, font: {size: 12}},
    xaxis: {range: X, gridcolor: C.line, zeroline: false, tickformat: '.1~%', title: {text: t('Rischio (volatilità annua)'), standoff: 8}},
    yaxis: {range: Y, gridcolor: C.line, zerolinecolor: C.muted, tickformat: '.1~%', title: {text: t('Rendimento medio annuo'), standoff: 6}}});
  if (!el._fullLayout) return; // charts not downloaded
  annotate(el, labels(R, el._fullLayout._size, X, Y, [...pts, ...assets.map(a => ({...a, name: a.label, small: true}))])); // the room is known only once it is drawn
  if (!el.dataset.on) { // a click on the thick line chooses the point, like the slider
    el.dataset.on = '1';
    el.on('plotly_click', ev => { const p = ev.points.find(p => p.data.meta === 'pick'); if (p) { input('fr-point').value = String(p.pointIndex); choose() } });
  }
}
// names next to the points, the important ones first and, when crowded, further away with a thin line.
// An asset without room stays without a name: the tooltip has it
type Span = [low: number, high: number];
const NEAR: [number, number][] = [[1, 0], [-1, 0], [0, -1], [0, 1], [1, -1], [-1, -1], [1, 1], [-1, 1]], FAR = [30, 50, 70].flatMap((d): [number, number][] => [[0, -d], [0, d], [-d, -d], [d, -d], [-d, d], [d, d]]);
type Place = [dx: number, dy: number, far?: boolean];
function labels(R: Result, {w, h}: {w: number; h: number}, X: Span, Y: Span, pts: (FrontierPoint & {name: string; small?: boolean})[]) {
  const taken: [number, number, number, number][] = [], notes: object[] = [], at = (p: FrontierPoint): [number, number] => [(p.vol - X[0]) / (X[1] - X[0]) * w, (Y[1] - p.ret) / (Y[1] - Y[0]) * h];
  const spot = (x: number, y: number, r: number) => taken.push([x - r, y - r, x + r, y + r]);
  pts.forEach(p => spot(...at(p), 7));
  [R.frontier, R.resampled].forEach(l => l.slice(1).forEach((p, i) => { const [a, b] = [at(l[i]!), at(p)] as const, n = Math.ceil(Math.abs(b[0] - a[0]) / 8) || 1; for (let k = 0; k <= n; k++) spot(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n, 2) }));
  pts.forEach(p => {
    const s = p.name.length > 26 ? p.name.slice(0, 25) + '…' : p.name, tw = s.length * (p.small ? 6 : 7) + 4, [x, y] = at(p);
    for (const [dx, dy, far] of [...NEAR.map(([a, b]): Place => [a * (tw / 2 + 9), b * 17]), ...(p.small ? [] : [...FAR, ...[30, 50, 70].flatMap((d): [number, number][] => [[tw / 2 + 9, d], [tw / 2 + 9, -d], [-tw / 2 - 9, d], [-tw / 2 - 9, -d]])].map(([a, b]): Place => [a, b, true]))]) {
      const box: typeof taken[number] = [x + dx - tw / 2, y + dy - 8, x + dx + tw / 2, y + dy + 8];
      if (box[0] < 0 || box[1] < 0 || box[2] > w || box[3] > h || taken.some(o => box[0] < o[2] && box[2] > o[0] && box[1] < o[3] && box[3] > o[1])) continue;
      taken.push(box);
      notes.push({x: p.vol, y: p.ret, text: esc(s), ax: dx, ay: dy, showarrow: true, arrowhead: 0, arrowwidth: 1, arrowcolor: far ? C.muted : 'rgba(0,0,0,0)', standoff: 6, borderpad: 0, font: {size: p.small ? 11 : 12, color: p.small ? C.muted : C.ink}});
      break;
    }
  });
  return notes;
}

// ---- words: a distance inside the estimation error is a tie
function verdict(p: FrontierPortfolio) {
  const cap = p.within_limits ? '' : ' ' + t('Non rispetta i pesi minimi e massimi scelti.');
  if (p.gap == null) return t('più prudente di ogni combinazione ammessa dai limiti: manca un confronto a pari rischio.') + cap;
  if (p.gap < -.0005 && !p.within_limits) return t('a pari rischio ha reso più della frontiera, perché non rispetta i pesi minimi e massimi scelti.');
  if (p.similar) return t('simile all\'ottimo: la distanza è dentro l\'errore di stima.') + cap;
  return t('a pari rischio la frontiera avrebbe reso circa {0} punti l\'anno in più.', num(Math.max(p.gap, .001) * 100, 1)) + cap;
}
const riskReturn = (p: FrontierPoint) => t('rischio {0}, rendimento {1} l\'anno', year(p.vol), year(p.ret));
const REF: Record<string, (R: Result) => string> = {[LEAST]: () => t('la combinazione che ha oscillato meno.'), [BEST]: R => t('il miglior rapporto tra rendimento e rischio, con un tasso privo di rischio del {0}% (si cambia in Analisi).', num(R.method.rf * 100))};
function drawList(R: Result) {
  $('fr-subs').innerHTML = substitutes({...R, limit: {date: R.history.from, label: R.limit}}, true);
  $('fr-list').innerHTML = marks(R).map(p => { const about = REF[p.name];
    return `<li><span aria-hidden="true" style="color:${p.color}">${p.shape[1]}</span><div><b>${esc(p.name)}</b> <span class="muted small">${riskReturn(p)}</span><br>${esc(p.ref && about ? about(R) : verdict(p))}</div></li>` }).join('');
}

// ---- weights of the chosen point against mine
function drawWeights(R: Result) {
  const i = Number(input('fr-point').value), p = R.resampled[i]!, own = R.portfolios.find(x => x.name === R.current), vs = R.portfolios.find(x => x.name === select('fr-vs').value && x !== own);
  const text = riskReturn(p);
  $('fr-point').setAttribute('aria-valuetext', t('Punto {0} di {1}: {2}', i + 1, R.resampled.length, text)); $('fr-at').textContent = text;
  const w = (x: {weights: Weights}, k: string) => x.weights[k] || 0, cols = [own, vs].filter(x => !!x);
  const diff = (d: number) => { const v = Math.round(d * 1000) / 10; return v ? (v > 0 ? '+' : '') + num(v, 1) : num(0, 1) };
  const rows = R.assets.map(a => a.label).filter(k => p.range?.[k] || w(p, k) || cols.some(c => w(c, k))).sort((a, b) => w(p, b) - w(p, a));
  forms('fr-w', ['tabella', 'barre', 'area'], f => {
    $('fr-w').hidden = f !== 'tabella'; $('fr-range-note').hidden = f === 'area';
    if (f === 'area') return drawMix(R, p);
    const top = Math.max(...rows.flatMap(k => [w(p, k), p.range?.[k]?.[1] ?? 0, ...cols.map(c => w(c, k))]));
    instead('fr-w-plot', f === 'barre' ? t('Il punto scelto accanto ai tuoi pesi. La riga sottile va da un estremo all\'altro di 8 simulazioni su 10.') : '', f !== 'barre' ? '' : rows.map(k => `<h4>${esc(entry(R, k))}</h4>` +
      bars([{head: t('Punto scelto'), value: year(w(p, k)), to: w(p, k), color: series(6), ...(p.range?.[k] && {mark: p.range[k]})}, ...cols.map(c => ({head: esc(shown(c.name)), value: year(w(c, k)), to: w(c, k), color: colorFor(c.name)}))], top, 'one')).join(''));
  });
  $('fr-weights').innerHTML = `<thead><tr><th>${R.body.components.some(c => c.group) ? t('Regione') : t('Titolo')}</th><th class="num">${t('Punto scelto')}</th><th class="num">${t('8 simulazioni su 10')}</th>${cols.map(c => `<th class="num">${esc(shown(c.name))}</th><th class="num">${t('Differenza (punti)')}</th>`).join('')}</tr></thead><tbody>${rows.map(k => {
    const [lo, hi] = p.range?.[k] || [0, 0];
    return `<tr><td class="name"><b title="${esc(entry(R, k))}">${esc(entry(R, k))}</b></td><td class="num"><b>${year(w(p, k))}</b></td><td class="num muted">${num(lo * 100, 0)}–${pct(hi, 0, false)}</td>${cols.map(c => `<td class="num">${year(w(c, k))}</td><td class="num">${diff(w(p, k) - w(c, k))}</td>`).join('')}</tr>` }).join('')}</tbody>`;
}
// the same weights from the least to the most risk
const BANDS = 7;
function drawMix(R: Result, now: Result['resampled'][number]) {
  const sum = (l: number[]) => l.reduce((a, v) => a + v, 0);
  const pts = R.resampled.toSorted((a, b) => a.vol - b.vol), w = (k: string) => pts.map(p => p.weights[k] || 0), names = R.assets.map(a => a.label).map(k => ({k: entry(R, k), now: now.weights[k], y: w(k)})).filter(a => a.y.some(v => v > .0005)).sort((a, b) => sum(b.y) - sum(a.y));
  const rest = names.slice(BANDS), list = [...names.slice(0, BANDS), ...(rest.length ? [{k: t('Altri {0}', rest.length), now: 0, y: pts.map((_, i) => sum(rest.map(x => x.y[i]!)))}] : [])], under = pts.map(() => 0), labels: object[] = [];
  const crowd = list.length > (narrow() ? 2 : 4); // many bands: a number inside, the names below
  list.forEach(({k, y}, i) => { // inside the band, where it is widest
    const at = y.indexOf(Math.max(...y)); if (y[at]! >= .08) labels.push({x: pts[at]!.vol, y: under[at]! + y[at]! / 2, text: crowd ? String(i + 1) : esc(k.length > 22 ? k.slice(0, 21) + '…' : k), showarrow: false, xanchor: at < pts.length / 3 ? 'left' : at > pts.length * 2 / 3 ? 'right' : 'center', xshift: at < pts.length / 3 ? 6 : at > pts.length * 2 / 3 ? -6 : 0, bgcolor: C.panel, borderpad: 3, font: {size: 12, color: C.ink}});
    y.forEach((v, i) => under[i]! += v);
  });
  chart('fr-w-plot', t('Quanto pesa ogni voce lungo la frontiera, da meno a più rischio. La linea verticale è il punto scelto.'), list.map(({k, y}, i): Trace => ({x: pts.map(p => p.vol), y, name: crowd ? `${i + 1}. ${k}` : k, type: 'scatter', mode: 'lines', stackgroup: 'w', line: {width: 1.5, color: C.panel},
    fillcolor: i < BANDS ? series(i) : C.other, fillpattern: {shape: FILL[i % FILL.length], fgcolor: C.panel, bgcolor: i < BANDS ? series(i) : C.other, size: 7, solidity: .2}, hovertemplate: '%{y:.1%}'})),
    {xaxis: {type: 'linear', gridcolor: C.line, tickformat: '.1~%', hoverformat: '.1%', title: {text: t('Rischio (volatilità annua)'), standoff: 8}}, yaxis: {range: [0, 1], gridcolor: C.line, tickformat: '.0%'}, legend: {orientation: 'h', y: -.2, traceorder: 'normal', font: {size: 12}}, annotations: labels,
      shapes: [{type: 'line', x0: now.vol, x1: now.vol, yref: 'paper', y0: 0, y1: 1, line: {color: C.ink, width: 3}}]}, narrow() && crowd ? 380 + list.length * 18 : 0, list.flatMap(({k, now}) => now ? [`${k} ${year(now)}`] : []));
}
function drawNotes(R: Result) {
  const n = R.warnings.length;
  $('fr-notes').innerHTML = `<summary>${!n ? t('Avvisi, storico usato e strumenti simili') : n === 1 ? t('Avvisi, storico usato e strumenti simili (1 avviso)') : t('Avvisi, storico usato e strumenti simili ({0} avvisi)', n)}</summary>
    ${n ? `<ul>${R.warnings.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}
    <p>${t('Rendimenti mensili in euro da {0} a {1}: il periodo parte quando esistono i dati di tutti, e decide {2}.', fmtMonth(R.history.from), fmtMonth(R.history.to), esc(R.limit))}</p>`;
}
