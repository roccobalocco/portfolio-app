{
// ====================================================================== helpers
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const nf = (d = 2) => new Intl.NumberFormat('it-IT', {minimumFractionDigits: d, maximumFractionDigits: d, useGrouping: 'always'});
const MASK = '•••'; // shown instead of the amounts when the user hides them
const eur = (x, d = UI.p.dec) => x == null ? '–' : UI.p.hide ? MASK + ' €' : nf(d).format(x) + ' €';
const amt = (x, d = UI.p.dec) => x == null ? '–' : UI.p.hide ? MASK : nf(d).format(x);
const num = (x, d = 2) => x == null ? '–' : nf(d).format(x);
const pct = (x, d = 2, sign = true) => x == null ? '–' : (sign && x > 0 ? '+' : '') + nf(d).format(x * 100) + '%';
const sgn = x => x == null ? '' : x > 0 ? 'pos' : x < 0 ? 'neg' : '';
const eurS = (x, d = UI.p.dec) => x == null ? '–' : (x > 0 ? '+' : '') + eur(x, d);
const facts = (id, list) => { $(id).innerHTML = list.map(([l, v, c, s]) => `<div><dt>${esc(l)}</dt><dd class="${c || ''}">${esc(v)}${s ? `<small>${esc(s)}</small>` : ''}</dd></div>`).join('') };
const localISO = (d = new Date()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const fmtDate = s => s ? s.slice(8, 10) + '/' + s.slice(5, 7) + '/' + s.slice(0, 4) : '–';

let getToken = null; // set by the Firebase login; null in local mode
async function call(path, opt = {}) {
  const headers = {};
  let body = opt.body;
  if (body && !(body instanceof FormData)) {
    headers['Content-Type'] = 'application/json';
    if (typeof body !== 'string') body = JSON.stringify(body);
  }
  if (getToken) headers.Authorization = 'Bearer ' + await getToken();
  const r = await fetch(path, {...opt, headers, body});
  if (!r.ok) {
    let m = r.statusText; try { m = (await r.json()).detail || m } catch {}
    throw new Error(Array.isArray(m) ? 'controlla i campi inseriti' : m);
  }
  return r;
}
const api = async (path, opt) => (await call(path, opt)).json();
async function download(path, name) {
  const u = URL.createObjectURL(await (await call(path)).blob());
  const a = document.createElement('a'); a.href = u; a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(u), 10000);
}
function toast(msg) { const t = $('toast'); (document.querySelector('dialog[open]') || document.body).append(t); t.textContent = msg; t.classList.add('show'); clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove('show'), 2600) }
function busy(el, on) { el && el.classList.toggle('loading', on) }

// resolved theme colours (CSS light-dark() → rgb) for Plotly
function cssColor(v) {
  const p = document.createElement('span'); p.style.color = `var(${v})`; p.style.display = 'none';
  document.body.appendChild(p); const c = getComputedStyle(p).color; p.remove(); return c;
}
let C = {};
function readColors() {
  C = {ink: cssColor('--ink'), muted: cssColor('--muted'), line: cssColor('--line'), panel: cssColor('--panel'),
       pos: cssColor('--pos'), neg: cssColor('--neg'), other: cssColor('--other'),
       dneg: cssColor('--div-neg'), dmid: cssColor('--div-mid'), dpos: cssColor('--div-pos'),
       s: [1, 2, 3, 4, 5, 6, 7, 8].map(i => cssColor('--s' + i))};
}
// colour follows the entity: Attuale = 1, Laboratorio = 2, benchmark i = 3+i, custom = grey
let BENCH = [], STRATS = [];
const CUR = 'Attuale', CUR_EQ = 'Attuale senza obbligazioni';
const DASH = ['solid', 'dash', 'dot', 'dashdot', 'longdash', 'longdashdot'], FILL = ['', '/', '.', 'x', '-', '+'], SVG_DASH = ['', '5 3', '2 2', '5 2 1 2', '8 2', '8 2 2 2'];
// hue = family (mine, desired, benchmarks), line style = variant inside the family
function variant(name) { return name === CUR_EQ ? 1 : Math.max(0, STRATS.findIndex(s => s.name === name)) }
function colorFor(name) {
  if (name === CUR || name === CUR_EQ) return C.s[0];
  if (name === 'Laboratorio' || STRATS.some(s => s.name === name)) return C.s[1];
  const i = BENCH.findIndex(b => b.name === name);
  return i >= 0 && i < 6 ? C.s[2 + i] : C.other;
}
const swatch = name => `<svg width="24" height="10" aria-hidden="true" style="vertical-align:0;margin-right:6px"><line x1="0" x2="24" y1="5" y2="5" stroke="${colorFor(name)}" stroke-width="3" stroke-dasharray="${SVG_DASH[variant(name)]}"/></svg>`;
const baseLayout = (extra = {}) => ({
  paper_bgcolor: 'rgba(0,0,0,0)', plot_bgcolor: 'rgba(0,0,0,0)',
  font: {family: 'Manrope, system-ui, sans-serif', color: C.ink, size: 12},
  margin: {l: 56, r: 16, t: 8, b: 36}, hovermode: 'x unified',
  hoverlabel: {bgcolor: C.panel, bordercolor: C.line, font: {color: C.ink}},
  xaxis: {gridcolor: C.line, linecolor: C.line, zeroline: false},
  yaxis: {gridcolor: C.line, linecolor: C.line, zerolinecolor: C.muted, tickformat: ',.0f'},
  legend: {orientation: 'h', y: -0.15, font: {size: 12}},
  separators: ',.', ...extra,
});
const PCFG = {displaylogo: false, responsive: true, modeBarButtonsToRemove: ['lasso2d', 'select2d', 'autoScale2d']};
// on touch screens a drag must scroll the page, not zoom the chart: values appear with a tap
const TOUCH = matchMedia('(pointer: coarse)').matches, narrow = () => innerWidth < 640;
const MONEY = {'p-value': 'yaxis', 'mc-fan': 'yaxis', 'mc-hist': 'xaxis'}; // charts with the user's own amounts
function plot(id, data, layout) {
  const l = baseLayout(layout), ax = MONEY[id];
  if (TOUCH) { l.dragmode = false; ['xaxis', 'yaxis'].forEach(a => l[a] = {...l[a], fixedrange: true}) }
  if (narrow()) { l.margin = {...l.margin, l: Math.min(l.margin.l, 110), r: 4}; l.legend = {...l.legend, y: -0.3}; l.xaxis = {nticks: 8, ...l.xaxis} }
  if (UI.p.hide && ax) { l[ax] = {...l[ax], showticklabels: false}; data = data.map(d => ({...d, hovertemplate: d.hovertemplate && MASK})) }
  Plotly.react($(id), data, l, {...PCFG, displayModeBar: TOUCH ? false : 'hover'});
}

// ====================================================================== routing
const VIEWS = ['dashboard', 'esposizione', 'andamento', 'analisi', 'simulazioni', 'movimenti'];
const loaded = {};
let view = 'dashboard';
function route() {
  const v = VIEWS.includes(location.hash.slice(1)) ? location.hash.slice(1) : UI.p.start;
  VIEWS.forEach(x => $('v-' + x).classList.toggle('on', x === v));
  document.querySelectorAll('#nav a').forEach(a => { const on = a.hash === '#' + v; a.classList.toggle('on', on); on ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current') });
  $('more').classList.toggle('on', ['simulazioni', 'movimenti'].includes(v)); $('dlg-more').close(); view = v;
  if (!loaded[v]) { loaded[v] = true; ({dashboard: loadIncome, esposizione: loadExposure, andamento: loadPerf, analisi: loadBacktest, simulazioni: initSim, movimenti: loadMov}[v] || (() => {}))() }
  setTimeout(() => document.querySelectorAll('#v-' + v + ' .js-plotly-plot').forEach(p => Plotly.Plots.resize(p)), 30);
}

// ====================================================================== dashboard
let PF = null, sortKey = 'value', sortDir = -1;
async function loadPortfolio(force = false) {
  try {
    PF = force ? await api('/api/refresh', {method: 'POST'}) : await api('/api/portfolio');
    renderDashboard();
    $('updated').textContent = 'Aggiornato ' + new Date().toLocaleTimeString('it-IT', {hour: '2-digit', minute: '2-digit'});
  } catch (e) { $('updated').textContent = 'Errore: ' + e.message }
}
function renderDashboard() {
  const t = PF.totals;
  $('h-value').textContent = eur(t.value);
  $('h-pnl').textContent = `${eurS(t.pnl)} (${pct(t.pnl_pct)})`;
  $('h-day').textContent = `${eurS(t.day_change)} (${pct(t.day_change_pct)})`;
  const k = {
    cost: ['Valore di carico', eur(t.cost)], net: ['Netto se vendi oggi', eur(t.net), '', 'stima, dopo le imposte'],
    tax: ['Imposte stimate', eur(t.tax), '', 'le perdite non le riducono'],
    ter: ['Costo annuo degli ETF', eur(t.ter_cost), '', t.ter_missing ? `TER da inserire in ${t.ter_missing} titoli` : 'già dentro i prezzi'],
    stamp: ['Bollo annuo stimato', eur(t.stamp), '', '0,2% del valore'],
    accrued: ['Rateo maturato', eur(t.accrued), '', 'escluso dal valore'], gross: ['Valore con rateo', eur(t.value + t.accrued)],
    realized: ['Plusvalenze realizzate', eurS(t.realized), sgn(t.realized)], income: ['Dividendi e cedole incassati', eur(t.income)],
    n: ['Posizioni aperte', t.n_positions]};
  facts('kpis', UI.keys('kpis').map(x => k[x]));
  renderRibbon();
  renderPosTable();
  const bars = (id, arr) => {
    $(id).innerHTML = arr.map((a, i) => `<div class="r"><span title="${esc(a.label)}" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(a.label)}</span>
      <div class="t" title="${esc(eur(a.value))}"><div class="f" style="width:${(a.weight * 100).toFixed(2)}%;background:${C.s[0]}"></div></div>
      <span class="num">${pct(a.weight, 1, false)}</span></div>`).join('');
  };
  if (!$('st-table').contains(document.activeElement) && !stDirty) renderStrategy();
  bars('al-area', PF.allocation.area);
  bars('al-region', PF.allocation.region);
  bars('al-class', PF.allocation.asset_class);
  bars('al-instr', PF.allocation.instrument);
}
// ---- the portfolio as a strip: one segment per region, the desired weights underneath
let ribSel = null;
function byRegion(targets) { // regions inside the strategy (all of them when there is none) with current and desired share
  const g = {}, some = Object.keys(targets).length;
  Object.keys(targets).forEach(k => g[k] = 0);
  PF.positions.filter(p => p.qty > 0).forEach(p => { const k = p.region || 'n/d'; if (!some || k in targets) g[k] = (g[k] || 0) + p.value });
  const tot = Object.values(g).reduce((a, v) => a + v, 0), sum = Object.values(targets).reduce((a, v) => a + v, 0);
  return {tot, rows: Object.entries(g).map(([k, v]) => ({k, v, now: tot ? v / tot : 0, want: sum ? targets[k] / sum : null})).sort((a, b) => b.v - a.v)};
}
function renderRibbon() {
  const {tot, rows} = byRegion(STRATS[stCur]?.targets || {}); if (!tot) { $('ribbon').innerHTML = ''; return }
  const plan = rows.some(r => r.want != null), far = rows.reduce((a, r) => Math.abs(r.now - r.want) > Math.abs(a.now - a.want) ? r : a, rows[0]);
  const s = rows.find(r => r.k === ribSel) || (plan ? far : rows[0]), gap = (s.want - s.now) * tot, focus = document.activeElement?.dataset?.r;
  const text = r => `${r.k}: ${pct(r.now, 1, false)}${r.want == null ? '' : `, desiderato ${pct(r.want, 1, false)}`}`;
  $('ribbon').innerHTML = `<div class="rib" role="group" aria-label="Pesi attuali per regione">${rows.filter(r => r.v > 0).map(r => `<button data-r="${esc(r.k)}" style="flex-grow:${r.now}" aria-pressed="${r === s}" aria-label="${esc(text(r))}" title="${esc(text(r))}"><span>${esc(r.k)}</span><span>${pct(r.now, 0, false)}</span></button>`).join('')}</div>
    ${plan ? `<div class="rib want" aria-hidden="true">${rows.map(r => `<i class="${r === s ? 'on' : ''}" style="flex:${r.want} 1 0"></i>`).join('')}</div>` : ''}
    <p aria-live="polite">${esc(text(s))}${plan ? `. ${Math.abs(gap) < 1 ? 'In linea.' : gap > 0 ? `Mancano ${eur(gap, 0)}.` : `${eur(-gap, 0)} di troppo.`}${s === far && !ribSel ? ' È lo scarto maggiore.' : ''}` : ''}</p>`;
  $('ribbon').querySelectorAll('button').forEach(b => { b.onclick = () => { ribSel = b.dataset.r; renderRibbon() }; if (b.dataset.r === focus) b.focus() });
}
// ---- expected income
async function loadIncome() {
  try {
    const r = await api('/api/income?months=' + $('inc-months').value);
    $('inc-out').innerHTML = (r.events.length ? `<p>Netto previsto <b>${eur(r.net)}</b> <span class="muted">(lordo ${eur(r.gross)}, rimborsi esclusi)</span></p>
      <div class="scroll" style="max-height:360px"><table><thead><tr><th>Data</th><th>Titolo</th><th class="num">Lordo €</th><th class="num">Netto €</th></tr></thead><tbody>${r.events.map(e =>
        `<tr><td>${fmtDate(e.date)}</td><td class="name"><b>${esc(e.name)}</b><small>${esc(e.kind)}</small></td><td class="num">${amt(e.gross, 2)}</td><td class="num"><b>${amt(e.net, 2)}</b></td></tr>`).join('')}</tbody></table></div>` : '<p class="muted">Nessun incasso previsto nel periodo.</p>') +
      (r.missing.length ? `<div class="warn">Manca la cedola di ${r.missing.map(m => esc(m.name)).join(', ')}: scrivila in Movimenti, "Modifica" sul titolo.</div>` : '') +
      '<p class="note">Le cedole dei BTP vengono dalle condizioni del titolo. I dividendi degli ETF sono una stima: ripetono quelli degli ultimi 12 mesi.</p>';
  } catch (e) { $('inc-out').innerHTML = `<p class="err">${esc(e.message)}</p>` }
}
// ---- new money without selling
async function invest(e) {
  e.preventDefault();
  const targets = STRATS[stCur]?.targets;
  if (!targets) { $('inv-out').innerHTML = '<div class="warn">Salva prima una desiderata in "Strategia": serve per sapere cosa comprare.</div>'; return }
  busy($('inv-out'), true);
  try {
    const r = await api('/api/invest', {method: 'POST', body: {amount: +$('inv-amount').value, min_order: +$('inv-min').value || 0, targets}}), buy = r.orders.filter(o => o.qty);
    $('inv-out').innerHTML = (buy.length ? `<div class="scroll"><table><thead><tr><th>Compra</th><th class="num">Quote</th><th class="num">€</th><th class="num">Peso dopo</th><th class="num hide-sm">Desiderato</th></tr></thead><tbody>${buy.map(o =>
      `<tr><td class="name"><b>${esc(o.name)}</b><small>${esc(o.symbol || '')} a ${num(o.price, 2)}</small></td><td class="num"><b>${o.qty}</b></td><td class="num">${num(o.amount)}</td><td class="num">${pct(o.after, 1, false)}</td><td class="num hide-sm">${pct(o.target, 1, false)}</td></tr>`).join('')}</tbody></table></div>` : '<p>Con questo importo non si compra nemmeno una quota utile.</p>') +
      `<p class="note">Restano ${num(r.left)} €. Desiderata usata: ${esc(STRATS[stCur].name)}. ${r.full > 1 ? `Per arrivare ai pesi desiderati senza vendere servirebbero circa ${eur(r.full, 0)}.` : ''}${r.empty.length ? ` Non hai titoli in ${esc(r.empty.join(', '))}: quota ripartita sul resto.` : ''} Commissioni escluse.</p>`;
  } catch (x) { $('inv-out').innerHTML = `<p class="err">${esc(x.message)}</p>` } finally { busy($('inv-out'), false) }
}
// ---- strategy: desired weight by region against the current one
let TARGETS = {}, stCur = 0, stDirty = false;
function useStrategy(i) { stCur = Math.max(0, Math.min(i, STRATS.length - 1)); TARGETS = STRATS[stCur]?.targets || {}; stDirty = false; $('st-name').value = STRATS[stCur]?.name || 'Desiderata' }
async function saveStrategies(list, i, msg) {
  try { STRATS = await api('/api/strategies', {method: 'PUT', body: list}); useStrategy(i); renderStrategy(); renderRibbon(); initBenchChecks(); loaded.analisi = false; toast(msg) }
  catch (e) { toast('Errore: ' + e.message) }
}
function renderStrategy() {
  $('st-pick').innerHTML = STRATS.map((s, i) => `<option value="${i}">${esc(s.name)}</option>`).join('') || '<option value="0">nessuna salvata</option>'; $('st-pick').value = stCur;
  $('st-copy').disabled = $('st-del').disabled = !STRATS.length;
  const g = {};
  Object.keys(TARGETS).forEach(k => g[k] = {v: 0, items: []});
  PF.positions.filter(p => p.qty > 0).forEach(p => { const k = p.region || 'n/d'; (g[k] = g[k] || {v: 0, items: []}).v += p.value; g[k].items.push(p) });
  const base = Object.entries(g).reduce((a, [k, x]) => a + (k in TARGETS ? x.v : 0), 0);
  const rows = Object.entries(g).sort((a, b) => (b[0] in TARGETS) - (a[0] in TARGETS) || b[1].v - a[1].v);
  $('st-table').innerHTML = `<thead><tr><th>Regione</th><th class="num hide-sm">Valore €</th><th class="num">Attuale</th><th class="num">Desiderato %</th><th class="num hide-sm">Scarto</th><th class="num">Correzione</th></tr></thead><tbody>` + rows.map(([k, x]) => {
    const on = k in TARGETS && base > 0, cur = on ? x.v / base : null, d = on ? TARGETS[k] / 100 - cur : null, e = on ? d * base : null;
    return `<tr><td class="name"><b>${esc(k)}</b><small>${esc(x.items.map(p => (p.symbol || p.name).replace('BIT:', '')).join(' + '))}</small></td><td class="num hide-sm">${amt(x.v)}</td><td class="num">${pct(cur, narrow() ? 1 : 2, false)}</td>
      <td class="num"><input type="number" min="0" max="100" step="any" data-target="${esc(k)}" aria-label="Peso desiderato ${esc(k)}" value="${TARGETS[k] ?? ''}" style="width:90px;text-align:right"></td>
      <td class="num hide-sm">${d == null ? '–' : pct(d)}</td><td class="num">${on ? `<b class="${sgn(e)}">${eurS(e, 0)}</b><br><small class="muted">${x.items.filter(p => p.last).map(p => `${e > 0 ? '+' : ''}${UI.p.hide ? MASK : num(e / p.last, 1)} ${esc(p.symbol || p.name)}`).join('<br>o ')}</small>` : '<small class="muted">fuori strategia</small>'}</td></tr>`;
  }).join('') + '</tbody>';
  const inputs = [...$('st-table').querySelectorAll('[data-target]')];
  const sum = () => { const s = inputs.reduce((a, i) => a + (+i.value || 0), 0); $('st-sum').innerHTML = `Totale: <b class="${Math.abs(s - 100) > 0.05 ? 'neg' : ''}">${num(s)}%</b>` };
  inputs.forEach(i => i.oninput = () => { stDirty = true; sum() }); sum();
  const read = () => { const t = {}; inputs.forEach(i => { if (i.value !== '') t[i.dataset.target] = +i.value }); return t };
  $('st-name').oninput = () => { stDirty = true };
  $('st-pick').onchange = () => { if (stDirty) toast('Modifiche non salvate scartate'); useStrategy(+$('st-pick').value); renderStrategy(); renderRibbon() };
  $('st-save').onclick = () => { const l = [...STRATS]; l[stCur] = {name: $('st-name').value, targets: read()}; saveStrategies(l, stCur, 'Desiderata salvata') };
  // the copy takes the weights on screen, so unsaved changes become a new version and the original stays as it was
  $('st-copy').onclick = () => {
    const base = (STRATS[stCur].name + ' (copia').slice(0, 35); let n = 1, name;
    do { name = base + (n > 1 ? ' ' + n : '') + ')'; n++ } while (STRATS.some(s => s.name.toLowerCase() === name.toLowerCase()));
    saveStrategies([...STRATS, {name, targets: read()}], STRATS.length, 'Copia creata');
  };
  $('st-del').onclick = () => confirmBtn($('st-del'), () => saveStrategies(STRATS.filter((_, i) => i !== stCur), 0, 'Desiderata eliminata'));
}
const px = r => r.price_mult === 0.01 ? 2 : r.last < 20 ? 3 : 2;
const POS_COLS = { // key: label, cell, total
  name: ['Titolo', r => `<b title="${esc(r.name)}">${esc(r.name)}</b><small>${esc(r.price_source === 'fixed' ? 'prezzo fisso' : r.symbol ? r.symbol.replace('BIT:', 'Borsa Italiana ') : 'prezzo manuale')}</small>`, () => '<b>Totale</b>'],
  value: ['Valore €', r => `<b>${amt(r.value)}</b>`, t => `<b>${amt(t.value)}</b>`],
  pnl_pct: ['Var %', r => pct(r.pnl_pct), t => pct(t.pnl_pct), 1], pnl: ['Var €', r => eurS(r.pnl), t => eurS(t.pnl), 1],
  day_change_pct: ['Oggi', r => pct(r.day_change_pct), t => pct(t.day_change_pct), 1],
  weight: ['Peso', (r, max) => `<div style="display:flex;gap:6px;align-items:center;justify-content:flex-end">${pct(r.weight, 1, false)}<div class="wbar" style="width:${(r.weight / max * 40).toFixed(1)}px"></div></div>`, () => '100%'],
  qty: ['Quantità', r => amt(r.qty, r.qty % 1 ? 3 : 0)], avg_price: ['P.zo medio', r => num(r.avg_price, px(r) + 1)], last: ['Prezzo', r => num(r.last, px(r))],
  cost: ['Carico €', r => amt(r.cost), t => amt(t.cost)], accrued: ['Rateo €', r => r.accrued ? amt(r.accrued, 2) : '', t => amt(t.accrued, 2)],
  tax: ['Imposte stimate €', r => amt(r.tax), t => amt(t.tax)], net: ['Netto stimato €', r => amt(r.net), t => amt(t.net)],
  ter: ['TER %', r => num(r.ter)], ter_cost: ['Costo annuo €', r => amt(r.ter_cost, 2), t => amt(t.ter_cost, 2)],
  region: ['Regione', r => esc(r.region)], isin: ['ISIN', r => esc(r.isin)]};
function renderPosTable() {
  const rows = PF.positions.filter(p => p.qty > 0).sort((a, b) => {
    const x = a[sortKey], y = b[sortKey];
    return typeof x === 'string' ? sortDir * x.localeCompare(y) : sortDir * ((x ?? -1e18) - (y ?? -1e18));
  });
  const max = Math.max(...rows.map(r => r.weight), 0.0001), cols = UI.keys('cols-pos'), left = {name: 'name', region: '', isin: ''};
  const td = (k, r, html) => `<td class="${left[k] ?? 'num'} ${POS_COLS[k][3] ? sgn(r[k]) : ''}">${html}</td>`;
  $('pos-table').innerHTML = `<thead><tr>${cols.map(k => `<th class="${k in left ? '' : 'num'}" aria-sort="${sortKey === k ? sortDir > 0 ? 'ascending' : 'descending' : 'none'}"><button class="th" data-k="${k}">${POS_COLS[k][0]}${sortKey === k ? (sortDir > 0 ? ' ▲' : ' ▼') : ''}</button></th>`).join('')}</tr></thead>
    <tbody>${rows.map(r => `<tr>${cols.map(k => td(k, r, POS_COLS[k][1](r, max))).join('')}</tr>`).join('')}</tbody>
    <tfoot><tr>${cols.map(k => td(k, PF.totals, POS_COLS[k][2]?.(PF.totals) ?? '')).join('')}</tr></tfoot>`;
  $('pos-table').querySelectorAll('[data-k]').forEach(b => b.onclick = () => {
    const k = b.dataset.k; if (sortKey === k) sortDir = -sortDir; else { sortKey = k; sortDir = k in left ? 1 : -1 }
    UI.p.ctl.sort = [sortKey, sortDir]; UI.save(); renderPosTable(); $('pos-table').querySelector(`[data-k="${k}"]`).focus();
  });
}

// ====================================================================== exposure (look-through)
const DIMS = [['country', 'Paese'], ['region', 'Regione'], ['area', 'Area'], ['sector', 'Settore'], ['company', 'Società']];
const METHOD = {real: 'Reale', upload: 'Reale (caricato)', index: 'Indice', estimate: 'Stima da indice', direct: 'Titolo diretto', missing: 'Non disponibile'};
let EX = null, dim = 'country', exLimit = 200, exCos = {key: '', rows: []};
async function loadExposure() {
  const v = $('v-esposizione'); if (!EX) busy(v, true);
  try { EX = await api('/api/exposure'); exCos.key = ''; await renderExposure(); renderSources(); api('/api/exposure/overlap').then(renderOverlap).catch(() => {}) }
  catch (e) { $('x-warn').innerHTML = `<div class="warn err">${esc(e.message)}</div>` } finally { busy(v, false) }
}
const exFund = () => $('x-fund').value;
const exAssets = () => EX.assets.filter(a => exFund() ? String(a.id) === exFund() : $('x-bonds').checked || !a.bond);
async function renderExposure() {
  const keep = exFund();
  $('x-fund').innerHTML = '<option value="">Tutto il portafoglio</option>' + EX.assets.map(a => `<option value="${a.id}">${esc(a.name)}</option>`).join('');
  $('x-fund').value = EX.assets.some(a => String(a.id) === keep) ? keep : '';
  $('x-bond-l').style.visibility = exFund() ? 'hidden' : '';
  $('x-dim').innerHTML = DIMS.map(([k, l]) => `<button data-d="${k}" aria-pressed="${k === dim}" class="${k === dim ? 'on' : ''}">${l}</button>`).join('');
  $('x-dim').querySelectorAll('button').forEach(b => b.onclick = () => { dim = b.dataset.d; exLimit = 200; renderExposure() });
  const list = exAssets(), total = list.reduce((s, a) => s + a.value, 0);
  const miss = list.filter(a => a.method === 'missing');
  $('x-warn').innerHTML = miss.length ? `<div class="warn">Composizione non disponibile per: ${miss.map(a => esc(a.name)).join(', ')}. Conta come "Non classificato": carica il file dell'emittente qui sotto.</div>` : '';
  $('x-map').hidden = dim !== 'country'; $('x-map-note').hidden = dim === 'country'; $('x-find-l').hidden = dim !== 'company';
  if (dim === 'company') return renderCompanies(total);
  $('x-more').hidden = true;
  const g = {};
  list.forEach(a => Object.entries(dim === 'sector' ? a.sectors : a.countries).forEach(([k, w]) => {
    const c = EX.countries[k];
    const key = dim === 'sector' ? (a.bond ? 'Obbligazioni' : k) : dim === 'country' ? k : c[dim];
    const x = g[key] = g[key] || {name: dim === 'country' ? c.name : key, sub: dim === 'country' && c.region !== c.name ? c.region : '', v: 0, by: {}};
    x.v += w * a.value; const s = a.symbol || a.name; x.by[s] = (x.by[s] || 0) + w * a.value;
  }));
  const rows = Object.entries(g).map(([key, x]) => ({key, ...x})).filter(x => x.v > 0).sort((a, b) => b.v - a.v);
  const max = rows[0]?.v || 1, label = DIMS.find(d => d[0] === dim)[1];
  $('x-title').textContent = `${label}: ${rows.length} voci, ${eur(total)}`;
  $('x-table').innerHTML = `<thead><tr><th>${label}</th><th style="width:35%"><span class="hide-sm">Peso</span></th><th class="num">%</th><th class="num">€</th><th class="hide-sm">Viene soprattutto da</th></tr></thead><tbody>` + rows.map(x =>
    `<tr><td class="name"><b>${esc(x.name)}</b>${x.sub ? `<small>${esc(x.sub)}</small>` : ''}</td><td><div class="wbar" style="width:${(x.v / max * 100).toFixed(2)}%;height:12px"></div></td>
      <td class="num"><b>${pct(x.v / total, 2, false)}</b></td><td class="num">${amt(x.v)}</td>
      <td class="small muted hide-sm">${Object.entries(x.by).sort((a, b) => b[1] - a[1]).slice(0, 3).map(([s, v]) => `${esc(s.replace('BIT:', ''))} ${pct(v / x.v, 0, false)}`).join(' · ')}</td></tr>`).join('') + '</tbody>';
  if (dim === 'country') {
    const m = rows.filter(x => x.key !== 'ND');
    plot('x-map', [{type: 'choropleth', locationmode: 'ISO-3', locations: m.map(x => x.key), z: m.map(x => x.v / total), text: m.map(x => `${x.name}<br>${pct(x.v / total, 2, false)} · ${eur(x.v)}`),
      hovertemplate: '%{text}<extra></extra>', colorscale: [[0, C.dmid], [1, C.s[0]]], zmin: 0, marker: {line: {color: C.panel, width: 0.5}}, colorbar: {tickformat: '.0%', thickness: 10, len: 0.7, outlinewidth: 0}}],
      {margin: {l: 0, r: 0, t: 0, b: 0}, hovermode: 'closest', geo: {projection: {type: 'natural earth'}, bgcolor: 'rgba(0,0,0,0)', showframe: false, showcoastlines: false, showcountries: true, countrycolor: C.line, showland: true, landcolor: C.dmid, lataxis: {range: [-56, 80]}}});
  }
}
async function renderCompanies(total) {
  const q = new URLSearchParams({bonds: exFund() ? true : $('x-bonds').checked}); if (exFund()) q.set('asset', exFund());
  if (exCos.key !== q.toString()) {
    $('x-title').textContent = 'Carico tutte le società…'; $('x-table').innerHTML = '';
    const rows = await api('/api/exposure/holdings?' + q); exCos = {key: q.toString(), rows};
    if (dim !== 'company') return;
  }
  const f = $('x-find').value.trim().toLowerCase();
  const name = r => EX.countries[r[2]].name;
  const rows = exCos.rows.map((r, i) => [i + 1, r]).filter(([, r]) => !f || (r[0] + ' ' + name(r) + ' ' + r[3] + ' ' + r[1]).toLowerCase().includes(f));
  const s = rows.reduce((a, [, r]) => a + r[4], 0);
  $('x-title').textContent = `${nf(0).format(rows.length)} società${f ? ` trovate, ${pct(s / total, 2, false)} del totale` : `, ${eur(total)}`}`;
  $('x-table').innerHTML = `<thead><tr><th class="num">#</th><th>Società</th><th>Paese</th><th class="hide-sm">Settore</th><th class="num">%</th><th class="num">€</th><th class="hide-sm">In</th></tr></thead><tbody>` + rows.slice(0, exLimit).map(([i, r]) =>
    `<tr><td class="num muted">${i}</td><td class="name"><b>${esc(r[0])}</b><small>${esc(r[1])}</small></td><td>${esc(name(r))}</td><td class="hide-sm">${esc(r[3])}</td><td class="num"><b>${pct(r[4] / total, 3, false)}</b></td><td class="num">${amt(r[4])}</td><td class="small muted hide-sm">${esc(r[5].map(x => x.replace('BIT:', '')).join(', '))}</td></tr>`).join('') + '</tbody>';
  $('x-more').hidden = rows.length <= exLimit;
}
function renderOverlap(o) {
  if (o.labels.length < 2) { $('x-over').textContent = 'Servono almeno due ETF con la composizione disponibile.'; return }
  plot('x-over', [{type: 'heatmap', x: o.labels, y: o.labels, z: o.matrix.map((r, i) => r.map((v, j) => i === j ? null : v)), customdata: o.names.map(a => o.names.map(b => `${a}<br>${b}`)), zmin: 0, zmax: 1, xgap: 2, ygap: 2, hoverongaps: false,
    colorscale: [[0, C.dmid], [1, C.s[0]]], showscale: false, text: o.matrix.map((r, i) => r.map((v, j) => i === j ? '' : num(v * 100, 0))), texttemplate: '%{text}', textfont: {size: 11}, hovertemplate: '%{customdata}: %{z:.0%}<extra></extra>'}],
    {hovermode: 'closest', margin: {l: 90, r: 16, t: 8, b: 70}, xaxis: {type: 'category', tickangle: -45, gridcolor: 'rgba(0,0,0,0)'}, yaxis: {type: 'category', autorange: 'reversed', gridcolor: 'rgba(0,0,0,0)'}});
}
function renderSources() {
  $('x-src').innerHTML = `<thead><tr><th>Titolo</th><th>Composizione</th><th class="num">Titoli dentro</th><th>Aggiornata</th><th></th></tr></thead><tbody>` + EX.assets.map(a =>
    `<tr><td class="name"><b>${esc(a.name)}</b><small>${esc((a.symbol || '').replace('BIT:', ''))}</small></td><td><span class="tag">${METHOD[a.method]}</span> <span class="small muted">${esc(a.source)}</span></td>
      <td class="num">${a.method === 'direct' || a.method === 'missing' ? '–' : nf(0).format(a.count)}</td><td>${fmtDate(a.date)}</td>
      <td style="white-space:nowrap">${a.method === 'direct' ? '' : a.method === 'upload' ? `<button class="ghost danger" data-xdel="${a.id}">Togli il file</button>` : `<label class="btn up">Carica file<input type="file" accept=".csv,.xlsx,.xls" data-xup="${a.id}"></label>`}</td></tr>`).join('') + '</tbody>';
  $('x-src').querySelectorAll('[data-xup]').forEach(i => i.onchange = async () => {
    const f = new FormData(); f.append('file', i.files[0]);
    try { const r = await api(`/api/assets/${i.dataset.xup}/composition`, {method: 'POST', body: f}); toast(`Composizione caricata: ${r.count} titoli`); loadExposure() } catch (e) { toast('Errore: ' + e.message); i.value = '' }
  });
  $('x-src').querySelectorAll('[data-xdel]').forEach(b => b.onclick = () => confirmBtn(b, async () => { await api(`/api/assets/${b.dataset.xdel}/composition`, {method: 'DELETE'}); loadExposure() }));
}

// ====================================================================== andamento
const PERIODS = [['1M', 'Un mese'], ['3M', '3 mesi'], ['6M', '6 mesi'], ['YTD', 'Da inizio anno'], ['1A', 'Un anno'], ['3A', '3 anni'], ['MAX', 'Tutto']];
let period = UI.p.ctl.period || 'YTD';
function periodStart(p) {
  const d = new Date();
  if (p === 'YTD') return `${d.getFullYear()}-01-01`;
  if (p === 'MAX') return '';
  const m = {'1M': 1, '3M': 3, '6M': 6, '1A': 12, '3A': 36}[p];
  d.setMonth(d.getMonth() - m); return localISO(d);
}
function initPerfControls() {
  $('p-chips').innerHTML = PERIODS.map(([k, l]) => `<button data-p="${k}" title="${esc(l)}" class="${k === period ? 'on' : ''}">${k === '1A' ? '1 anno' : k === '3A' ? '3 anni' : k === 'MAX' ? 'Tutto' : k}</button>`).join('');
  $('p-chips').querySelectorAll('button').forEach(b => b.onclick = () => {
    period = UI.p.ctl.period = b.dataset.p; UI.save(); $('p-start').value = periodStart(period); $('p-end').value = '';
    $('p-chips').querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b)); loadPerf();
  });
  $('p-start').value = periodStart(period);
  $('p-go').onclick = () => { $('p-chips').querySelectorAll('button').forEach(x => x.classList.remove('on')); loadPerf() };
}
let lastPerf = null;
async function loadPerf() {
  const v = $('v-andamento'); busy(v, true);
  try {
    const q = new URLSearchParams();
    if ($('p-start').value) q.set('start', $('p-start').value);
    if ($('p-end').value) q.set('end', $('p-end').value);
    if ($('p-bench').value) q.set('benchmark', $('p-bench').value.trim().toUpperCase());
    const r = await api('/api/performance?' + q);
    if (r.empty) { $('p-warn').innerHTML = '<div class="warn">Nessun movimento nel periodo.</div>'; return }
    renderPerf(r);
  } catch (e) { $('p-warn').innerHTML = `<div class="warn err">${esc(e.message)}</div>` } finally { busy(v, false) }
}
function renderPerf(r) {
  const k = r.kpi;
  const short = (new Date(r.end) - new Date(r.first_date)) / 864e5 < 30;
  $('p-warn').innerHTML = short ? `<div class="warn">Il primo movimento registrato è del ${fmtDate(r.first_date)}, quindi lo storico reale è ancora corto. Se i titoli li hai comprati prima, anticipa "Inizio dello storico" quando carichi l'estratto in "Movimenti". Intanto la pagina "Analisi" mostra come sarebbe andato negli anni il portafoglio attuale.</div>` : '';
  const year = k.annualized != null, f = {
    period: ['Periodo', `${fmtDate(r.start)} – ${fmtDate(r.end)}`], start: ['Valore iniziale', eur(k.start_value)], end: ['Valore finale', eur(k.end_value)],
    flows: ['Versato netto', eurS(k.flows)], gain: ['Guadagno', eurS(k.gain), sgn(k.gain)], twr: ['TWR', pct(k.twr), sgn(k.twr), 'senza l’effetto dei versamenti'],
    irr: [year ? 'IRR annuo' : 'IRR nel periodo', pct(year ? k.irr : k.irr_period), sgn(k.irr), 'conta quando hai versato'],
    ann: ['TWR annualizzato', pct(k.annualized), sgn(k.annualized)], dd: ['Discesa massima', pct(k.max_drawdown), sgn(k.max_drawdown)]};
  facts('p-kpis', UI.keys('kpis-perf').map(x => f[x])); lastPerf = r;
  const s = r.series;
  plot('p-value', [
    {x: s.dates, y: s.value, name: 'Valore', type: 'scatter', mode: 'lines', line: {color: C.s[0], width: 2}, hovertemplate: '%{y:,.2f} €'},
    {x: s.dates, y: s.invested, name: 'Capitale versato', type: 'scatter', mode: 'lines', line: {color: C.muted, width: 2, dash: 'dot', shape: 'hv'}, hovertemplate: '%{y:,.2f} €'},
  ], {});
  const tr = [{x: s.dates, y: s.twr, name: 'Portafoglio', type: 'scatter', mode: 'lines', line: {color: C.s[0], width: 2}, hovertemplate: '%{y:+.2%}'}];
  if (r.benchmark) tr.push({x: s.dates, y: r.benchmark.values, name: r.benchmark.symbol, type: 'scatter', mode: 'lines', line: {color: C.s[2], width: 2}, hovertemplate: '%{y:+.2%}'});
  plot('p-ret', tr, {yaxis: {gridcolor: C.line, tickformat: '+.1%', zerolinecolor: C.muted}, showlegend: tr.length > 1});
  plot('p-dd', [{x: s.dates, y: s.drawdown, type: 'scatter', mode: 'lines', fill: 'tozeroy', line: {color: C.dneg, width: 1.5}, hovertemplate: '%{y:.1%}<extra></extra>'}], {yaxis: {gridcolor: C.line, tickformat: '.0%', zerolinecolor: C.muted}});
  // per asset
  $('p-assets').innerHTML = `<thead><tr><th>Titolo</th><th class="num">Guadagno €</th><th class="num">Rendimento</th><th class="num">Contributo</th><th class="num">Valore inizio</th><th class="num">Versato netto</th><th class="num">Valore fine</th></tr></thead><tbody>` +
    r.per_asset.map(a => `<tr><td class="name"><b>${esc(a.name)}</b><small>${esc((a.symbol || 'manuale').replace('BIT:', ''))}</small></td><td class="num ${sgn(a.gain)}">${eurS(a.gain)}</td><td class="num ${sgn(a.return)}">${pct(a.return)}</td><td class="num ${sgn(a.contribution)}">${pct(a.contribution)}</td>
      <td class="num">${amt(a.start_value)}</td><td class="num">${amt(a.flows)}</td><td class="num">${amt(a.end_value)}</td></tr>`).join('') + '</tbody>';
  // monthly heat
  const byY = {};
  r.monthly.forEach(m => { const [y, mo] = m.month.split('-'); (byY[y] = byY[y] || {})[+mo] = m });
  const yr = {}; r.yearly.forEach(y => yr[y.year] = y);
  const mn = ['Gen', 'Feb', 'Mar', 'Apr', 'Mag', 'Giu', 'Lug', 'Ago', 'Set', 'Ott', 'Nov', 'Dic'];
  $('p-heat').innerHTML = `<thead><tr><th>Anno</th>${mn.map(m => `<th>${m}</th>`).join('')}<th>Anno</th></tr></thead><tbody>` +
    Object.keys(byY).sort().reverse().map(y => `<tr><th>${y}</th>${mn.map((_, i) => { const m = byY[y][i + 1]; return heatCell(m?.return, m ? `${m.month}: ${eurS(m.gain)}` : '') }).join('')}${heatCell(yr[y]?.return, '', true)}</tr>`).join('') + '</tbody>';
  $('p-years').innerHTML = `<thead><tr><th>Anno</th><th class="num">Valore a fine anno</th><th class="num">Versato netto</th><th class="num">Guadagno €</th><th class="num">TWR</th></tr></thead><tbody>` +
    r.yearly.slice().reverse().map(y => `<tr><td>${y.year}</td><td class="num">${eur(y.value)}</td><td class="num">${eurS(y.flows)}</td><td class="num ${sgn(y.gain)}">${eurS(y.gain)}</td><td class="num ${sgn(y.return)}">${pct(y.return)}</td></tr>`).join('') + '</tbody>';
}
// diverging cell: red ← grey → blue, intensity capped at ±8% per month
function mix(a, b, t) {
  const p = s => s.match(/\d+(\.\d+)?/g).map(Number);
  const x = p(a), y = p(b); return `rgb(${x.slice(0, 3).map((v, i) => Math.round(v + (y[i] - v) * t)).join(',')})`;
}
function heatCell(v, title, bold) {
  if (v == null) return '<td></td>';
  const t = Math.min(Math.abs(v) / (bold ? 0.25 : 0.08), 1);
  const bg = mix(C.dmid, v >= 0 ? C.dpos : C.dneg, t);
  const ink = t > 0.55 ? '#fff' : C.ink;
  return `<td title="${esc(title)}" style="background:${bg};color:${ink};${bold ? 'font-weight:700' : ''}">${pct(v, 1)}</td>`;
}

// ====================================================================== analisi
let COMPONENTS = [], lastBT = null;
function initBenchChecks() {
  const box = (value, name, on) => `<label><input type="checkbox" value="${esc(value)}" ${UI.p.ctl['b:' + value] ?? on ? 'checked' : ''}>${swatch(name)}${esc(name)}</label>`;
  const bonds = (PF?.positions || []).some(p => p.qty > 0 && p.asset_class === 'Obbligazionario');
  $('b-strats').innerHTML = (bonds ? box('eq', CUR_EQ, true) : '') + STRATS.map(s => box('s:' + s.name, s.name, true)).join('');
  $('b-benchs').innerHTML = BENCH.map(b => box(b.id, b.name, ['world', '6040'].includes(b.id))).join('');
  $('bench-list').innerHTML = ['IWDA.AS', 'VWCE.DE', 'EIMI.MI', 'CSSPX.MI', 'XGLE.DE', 'IITB.MI'].map(s => `<option value="${s}">`).join('');
}
const pickBench = e => { UI.p.ctl['b:' + e.target.value] = e.target.checked; UI.save(); loadBacktest() };
// regions -> today's assets of that region, each with its share of the region
function strategyPortfolio(s, warn) {
  const region = {}; PF.positions.forEach(p => region[p.id] = p.region || 'n/d');
  const comps = [];
  Object.entries(s.targets).filter(([, w]) => w > 0).forEach(([k, w]) => {
    const mine = COMPONENTS.filter(c => region[c.asset_id] === k), tot = mine.reduce((a, c) => a + c.weight, 0);
    if (!mine.length) warn.push(`${s.name}: non hai titoli in "${k}" (${num(w)}%), quota ripartita sul resto`);
    mine.forEach(c => comps.push({chain: c.chain, label: c.label, weight: w * c.weight / tot}));
  });
  return {name: s.name, components: comps};
}
async function loadBacktest() {
  const v = $('v-analisi'); busy(v, true); $('b-warn').innerHTML = '';
  try {
    COMPONENTS = await api('/api/components');
    const ports = [{name: 'Attuale', components: COMPONENTS.map(c => ({chain: c.chain, weight: c.weight, label: c.label}))}];
    const warn = [], mine = [...$('b-strats').querySelectorAll('input:checked')].map(i => i.value);
    if (mine.includes('eq')) ports.push({name: CUR_EQ, components: COMPONENTS.filter(c => c.class !== 'Obbligazionario').map(c => ({chain: c.chain, weight: c.weight, label: c.label}))});
    STRATS.filter(s => mine.includes('s:' + s.name)).forEach(s => { const p = strategyPortfolio(s, warn); if (p.components.length) ports.push(p) });
    const sel = [...$('b-benchs').querySelectorAll('input:checked')].map(i => i.value);
    BENCH.filter(b => sel.includes(b.id)).forEach(b => ports.push({name: b.name, components: b.components, is_benchmark: true}));
    const cust = $('b-custom').value.trim().toUpperCase();
    if (cust) ports.push({name: cust, components: [{chain: [cust], weight: 1}], is_benchmark: true});
    const r = await api('/api/backtest', {method: 'POST', body: {portfolios: ports, start: $('b-start').value || null, end: $('b-end').value || null, rebalance: $('b-reb').value, rf: (+$('b-rf').value || 0) / 100,
      band: (+$('b-band').value || 0) / 100, band_rel: (+$('b-bandr').value || 0) / 100, initial: +$('b-init').value || 10000, monthly: +$('b-month').value || 0, inflation: (+$('b-infl').value || 0) / 100}});
    if (r.error) throw new Error(r.error);
    r.warnings = [...warn, ...(r.warnings || [])];
    r.money = {initial: +$('b-init').value || 10000, monthly: +$('b-month').value || 0, inflation: +$('b-infl').value || 0};
    lastBT = r; renderBacktest(r);
    api('/api/correlation' + ($('b-start').value ? '?start=' + $('b-start').value : '')).then(renderCorr).catch(() => {});
  } catch (e) { $('b-warn').innerHTML = `<div class="warn err">${esc(e.message)}</div>` } finally { busy(v, false) }
}
function proxyNote(r) {
  const px = (r.proxies || []).filter(x => x.portfolio === 'Attuale' || x.portfolio === 'Laboratorio');
  if (!px.length) return '';
  return `<details class="note" style="margin:6px 0 10px"><summary>Storico allungato con le alternative più vicine: ${px.length} tratti con proxy (clic per i dettagli)</summary>
    <div class="scroll"><table><thead><tr><th>Titolo</th><th>Proxy usato</th><th>Dal</th><th>Al</th></tr></thead><tbody>${px.map(x =>
      `<tr><td class="name"><b>${esc(x.asset)}</b></td><td>${esc(x.proxy)}</td><td>${fmtDate(x.from)}</td><td>${fmtDate(x.to)}</td></tr>`).join('')}</tbody></table></div></details>`;
}
function histNote(r) {
  const n = Object.keys(r.repairs || {}).length;
  return `<p class="note" style="margin:0 0 10px">Storico comune dal ${fmtDate(r.limit.date)}: il limite è ${esc(r.limit.label)}.${n ? ` Corretti salti di prezzo falsi di Yahoo in ${n} titoli (${Object.entries(r.repairs).map(([k, v]) => `${esc(k)}: ${v}`).join(', ')}).` : ''}</p>`;
}
const METRICS = {total: ['Rendimento totale', pct], cagr: ['Rendimento medio annuo (CAGR)', pct], final: ['Capitale finale', v => eur(v, 0)], invested: ['Versato in tutto', v => eur(v, 0)], irr: ['IRR annuo con i versamenti', pct],
  vol: ['Volatilità annua', v => pct(v, 1, false)], sharpe: ['Sharpe', v => num(v)], sortino: ['Sortino', v => num(v)],
  max_dd: ['Drawdown massimo', pct], dd_peak: ['Dal picco del', fmtDate], dd_trough: ['Al minimo del', fmtDate], dd_recovery: ['Recuperato il', v => v ? fmtDate(v) : 'non ancora'],
  underwater: ['Più lungo tempo sotto il massimo', v => num(v / 365.25, 1) + ' anni'], ulcer: ['Indice Ulcer (discese, in media)', v => pct(v, 1, false)], upi: ['Rendimento per unità di Ulcer', v => num(v)], calmar: ['Calmar', v => num(v)],
  best_month: ['Mese migliore', pct], worst_month: ['Mese peggiore', pct], pos_months: ['Mesi positivi', v => pct(v, 0, false)], best_year: ['Anno migliore', pct], worst_year: ['Anno peggiore', pct],
  rebalances: ['Ribilanciamenti', v => num(v, 0)], beta: ['Beta', v => num(v)], corr: ['Correlazione', v => num(v)], tracking_error: ['Tracking error', v => pct(v, 1, false)],
  excess_cagr: ['Extra rendimento annuo', pct], info_ratio: ['Information ratio', v => num(v)]};
function renderBacktest(r) {
  $('b-warn').innerHTML = (r.warnings || []).map(w => `<div class="warn">${esc(w)}</div>`).join('') + proxyNote(r) + histNote(r);
  const log = $('b-log').checked;
  const lines = (key, fmt, scale = 1) => r.results.map(s => ({x: s.dates, y: s[key].map(v => v == null ? null : v * scale), name: s.name, type: 'scatter', mode: 'lines',
    line: {color: colorFor(s.name), dash: DASH[variant(s.name)], width: s.name === CUR ? 2.5 : 2}, hovertemplate: fmt}));
  const own = r.money.initial !== 10000 || r.money.monthly, lost = UI.p.hide && own;
  $('b-growth-title').textContent = `Crescita di ${eur(r.money.initial, 0)}${r.money.monthly ? ` più ${eur(r.money.monthly, 0)} al mese` : ''}${r.money.inflation ? ', in euro del primo giorno' : ''}`;
  plot('b-growth', lines('wealth', lost ? MASK : '%{y:,.0f} €'), {yaxis: {type: log ? 'log' : 'linear', gridcolor: C.line, tickformat: ',.0f', showticklabels: !lost}});
  plot('b-dd', lines('drawdown', '%{y:.1%}'), {yaxis: {gridcolor: C.line, tickformat: '.0%', zerolinecolor: C.muted}});
  renderRolling(r);
  plot('b-years', r.results.map(s => ({x: s.yearly.map(y => String(y.year)), y: s.yearly.map(y => y.return), name: s.name, type: 'bar',
    marker: {color: colorFor(s.name), pattern: {shape: FILL[variant(s.name)], size: 5, solidity: 0.45}, line: {color: C.panel, width: 1}}, hovertemplate: '%{y:+.1%}'})),
    {barmode: 'group', bargap: 0.25, bargroupgap: 0.08, yaxis: {gridcolor: C.line, tickformat: '+.0%', zerolinecolor: C.muted}, xaxis: {type: 'category', gridcolor: 'rgba(0,0,0,0)'}});
  const M = UI.keys('rows-metrics').map(k => { const [l, f] = METRICS[k]; return [l, k, f] });
  const signed = new Set(['total', 'cagr', 'irr', 'max_dd', 'best_month', 'worst_month', 'best_year', 'worst_year', 'excess_cagr']);
  $('b-metrics').innerHTML = `<thead><tr><th>Metrica</th>${r.results.map(s => `<th class="num">${swatch(s.name)}${esc(s.name)}</th>`).join('')}</tr></thead><tbody>` +
    M.map(([l, k, f]) => `<tr><td>${esc(l)}</td>${r.results.map(s => `<td class="num ${signed.has(k) ? sgn(s.metrics[k]) : ''}">${esc(s.metrics[k] == null && k !== 'dd_recovery' ? '–' : f(s.metrics[k]))}</td>`).join('')}</tr>`).join('') + '</tbody>';
  const vs = r.results.find(s => s.vs)?.vs;
  $('b-note').textContent = `Periodo ${fmtDate(r.start)} – ${fmtDate(r.end)}. ` + (vs ? `Beta, correlazione, tracking error ed extra rendimento sono calcolati rispetto a ${vs}, su rendimenti settimanali.` : 'Seleziona un benchmark per avere beta e correlazione.');
  const sc = r.results[0].scenarios;
  $('b-scen').innerHTML = `<thead><tr><th>Scenario</th>${r.results.map(s => `<th class="num">${esc(s.name)}</th>`).join('')}</tr></thead><tbody>` +
    sc.map((x, i) => `<tr><td><b>${esc(x.name)}</b><br><small class="muted">${fmtDate(x.from)} – ${fmtDate(x.to)}</small></td>${r.results.map(s => { const v = s.scenarios[i].return; return `<td class="num ${sgn(v)}">${v == null ? 'n.d.' : pct(v, 1)}</td>` }).join('')}</tr>`).join('') + '</tbody>';
}
const years = h => h === '1' ? '1 anno' : h + ' anni';
function renderRolling(r) {
  const hs = Object.keys(r.results[0].rolling).sort((a, b) => a - b), old = $('r-h').value || UI.p.ctl['r-h'], oldP = $('r-p').value;
  $('r-h').innerHTML = hs.map(h => `<option value="${h}">${years(h)}</option>`).join(''); $('r-h').value = hs.includes(old) ? old : hs.includes('10') ? '10' : hs.at(-1);
  $('r-p').innerHTML = r.results.map(s => `<option>${esc(s.name)}</option>`).join(''); $('r-p').value = r.results.some(s => s.name === oldP) ? oldP : r.results[0].name;
  $('r-h').onchange = $('r-p').onchange = () => { UI.p.ctl['r-h'] = $('r-h').value; UI.save(); drawRolling(r) }; drawRolling(r);
}
function drawRolling(r) {
  const h = $('r-h').value, rows = r.results.filter(s => s.rolling[h]);
  if (!rows.length) { $('r-title').textContent = 'Storico troppo corto per le finestre mobili'; return }
  $('r-title').textContent = `Rendimento medio annuo tenendo l'investimento ${years(h)}: ${rows[0].rolling[h].n} partenze`;
  const end = d => localISO(new Date(+d.slice(0, 4) - h, +d.slice(5, 7) - 1, 1));
  plot('r-plot', rows.map(s => ({x: s.rolling[h].dates.map(end), y: s.rolling[h].cagr, name: s.name, type: 'scatter', mode: 'lines', line: {color: colorFor(s.name), dash: DASH[variant(s.name)], width: s.name === CUR ? 2.5 : 2}, hovertemplate: '%{y:+.1%}'})),
    {xaxis: {title: {text: 'mese di partenza', font: {size: 12, color: C.muted}}, gridcolor: C.line, linecolor: C.line}, yaxis: {gridcolor: C.line, tickformat: '+.0%', zerolinecolor: C.muted}, legend: {orientation: 'h', y: -0.25, font: {size: 12}}});
  const vs = r.results.find(s => s.vs)?.vs, p = v => `<td class="num ${sgn(v)}">${pct(v, 1)}</td>`;
  $('r-table').innerHTML = `<thead><tr><th>Portafoglio</th><th class="num">Peggiore</th><th>partendo da</th><th class="num">10% peggiori sotto</th><th class="num">Mediana</th><th class="num">10% migliori sopra</th><th class="num">Migliore</th><th class="num">Partenze in perdita</th><th class="num">Prelievo annuo sicuro</th><th class="num">Prelievo mediano</th><th class="num">${vs ? 'Batte ' + esc(vs) : ''}</th></tr></thead><tbody>` +
    rows.map(s => { const x = s.rolling[h]; return `<tr><td style="white-space:nowrap">${swatch(s.name)}${esc(s.name)}</td>${p(x.min)}<td>${x.worst_start.slice(5, 7)}/${x.worst_start.slice(0, 4)}</td>${p(x.p10)}${p(x.median)}${p(x.p90)}${p(x.max)}<td class="num">${pct(x.loss, 0, false)}</td><td class="num">${pct(x.swr_min, 1, false)}</td><td class="num">${pct(x.swr_median, 1, false)}</td><td class="num">${x.beats == null ? '' : pct(x.beats, 0, false) + ' delle volte'}</td></tr>` }).join('') + '</tbody>';
  // start year x end year, from the calendar-year returns
  const s = r.results.find(x => x.name === $('r-p').value), Y = s.yearly.filter(y => String(y.year) !== r.start.slice(0, 4) || r.start.slice(5) < '01-10');
  const z = Y.map((_, e) => Y.map((_, b) => b > e ? null : Math.pow(Y.slice(b, e + 1).reduce((a, y) => a * (1 + y.return), 1), 1 / (e - b + 1)) - 1));
  $('r-grid-title').textContent = `${s.name}: rendimento annuo per ogni anno di entrata e di uscita`;
  plot('r-grid', [{type: 'heatmap', x: Y.map(y => String(y.year)), y: Y.map(y => String(y.year)), z, zmin: -0.2, zmid: 0, zmax: 0.2, xgap: 1, ygap: 1, hoverongaps: false,
    colorscale: [[0, C.dneg], [0.5, C.dmid], [1, C.dpos]], text: z.map(q => q.map(v => v == null ? '' : num(v * 100, 0))), texttemplate: Y.length > 16 && innerWidth < 900 ? '' : '%{text}', textfont: {size: 10},
    hovertemplate: 'dentro dal %{x}, fuori a fine %{y}: %{z:+.1%} annuo<extra></extra>', colorbar: {thickness: 10, outlinewidth: 0, tickformat: '+.0%'}}],
    {hovermode: 'closest', xaxis: {type: 'category', title: {text: 'entrata', font: {size: 12, color: C.muted}}, gridcolor: 'rgba(0,0,0,0)'}, yaxis: {type: 'category', title: {text: 'uscita', font: {size: 12, color: C.muted}}, gridcolor: 'rgba(0,0,0,0)'}, margin: {l: 60, r: 16, t: 8, b: 56}});
}
function renderCorr(c) {
  if (!c.matrix || !c.matrix.length) { $('b-corr-note').textContent = 'Storico comune insufficiente.'; return }
  const cut = l => l.replace(/UCITS ETF|USD|EUR|\(Acc\)|\(Dist\)|Swap|Screened|1C|iShares|Xtrackers|Amundi IS|Amundi|Core/g, '').replace(/\s+/g, ' ').trim();
  // two funds on the same index get the issuer back: equal names would merge into one row
  const short = c.labels.map((l, i) => c.labels.some((x, j) => j !== i && cut(x) === cut(l)) ? `${l.split(' ')[0]} ${cut(l)}` : cut(l));
  const risk = c.labels.map((l, i) => ({l, w: c.weight[i], r: c.risk[i]})).sort((a, b) => b.r - a.r);
  $('b-risk').innerHTML = `<thead><tr><th>Titolo</th><th class="num">Peso</th><th class="num">Quota di rischio</th></tr></thead><tbody>${risk.map(x => `<tr><td class="name"><b>${esc(x.l)}</b></td><td class="num">${pct(x.w, 1, false)}</td><td class="num"><b>${pct(x.r, 1, false)}</b></td></tr>`).join('')}</tbody>`;
  plot('b-corr', [{z: c.matrix, x: short, y: short, type: 'heatmap', zmin: -1, zmax: 1,
    colorscale: [[0, C.dneg], [0.5, C.dmid], [1, C.dpos]], xgap: 2, ygap: 2,
    text: c.matrix.map(r => r.map(v => v == null || narrow() ? '' : num(v))), texttemplate: '%{text}', textfont: {size: 11},
    hovertemplate: '%{y} · %{x}: %{z:.2f}<extra></extra>', colorbar: {thickness: 10, outlinewidth: 0}}],
    {margin: {l: 170, r: 16, t: 8, b: 130}, hovermode: 'closest', xaxis: {tickangle: -35, gridcolor: 'rgba(0,0,0,0)'}, yaxis: {autorange: 'reversed', gridcolor: 'rgba(0,0,0,0)'}});
  $('b-corr-note').textContent = `${c.months} mesi, da ${c.from} a ${c.to}. Vicino a 1 = si muovono insieme (poca diversificazione); vicino a 0 o negativo = diversificano.`;
}

// ====================================================================== simulazioni
let LAB = null;
const LAB_KEY = 'portafoglio.lab.v1';
async function initSim() {
  if (!COMPONENTS.length) COMPONENTS = await api('/api/components');
  try { LAB = JSON.parse(localStorage.getItem(LAB_KEY) || 'null') } catch { LAB = null }
  if (!LAB) resetLab();
  renderLab();
  if (PF) $('mc-init').value = Math.round(PF.totals.value);
  runLab(); runMC();
}
function resetLab() { LAB = COMPONENTS.map(c => ({label: c.label, chain: c.chain, w: +(c.weight * 100).toFixed(2), cur: +(c.weight * 100).toFixed(2)})); saveLab() }
function saveLab() { try { localStorage.setItem(LAB_KEY, JSON.stringify(LAB)) } catch {} }
function renderLab() {
  const sum = LAB.reduce((a, b) => a + (+b.w || 0), 0);
  $('lab-table').innerHTML = `<thead><tr><th>Titolo</th><th class="num">Attuale</th><th class="num">Nuovo %</th><th></th></tr></thead><tbody>` +
    LAB.map((r, i) => `<tr><td class="name"><b title="${esc(r.label)}">${esc(r.label)}</b><small>${esc(r.chain.join(' → '))}</small></td><td class="num">${r.cur == null ? '–' : num(r.cur, 1)}</td>
      <td class="num"><input type="number" step="0.5" min="0" data-i="${i}" value="${r.w}" style="width:90px" aria-label="Peso ${esc(r.label)}"></td>
      <td><button class="ghost danger" data-del="${i}" title="Rimuovi" aria-label="Rimuovi">✕</button></td></tr>`).join('') + '</tbody>';
  $('lab-sum').innerHTML = `Totale: <b class="${Math.abs(sum - 100) > 0.05 ? 'neg' : ''}">${num(sum, 1)}%</b>. Se non è 100 i pesi vengono normalizzati nel calcolo.`;
  $('lab-table').querySelectorAll('input').forEach(inp => inp.oninput = () => { LAB[+inp.dataset.i].w = +inp.value; saveLab(); renderLabSum() });
  $('lab-table').querySelectorAll('[data-del]').forEach(b => b.onclick = () => { LAB.splice(+b.dataset.del, 1); saveLab(); renderLab() });
}
function renderLabSum() { const sum = LAB.reduce((a, b) => a + (+b.w || 0), 0); $('lab-sum').innerHTML = `Totale: <b class="${Math.abs(sum - 100) > 0.05 ? 'neg' : ''}">${num(sum, 1)}%</b>. Se non è 100 i pesi vengono normalizzati nel calcolo.` }
const labComponents = () => LAB.filter(r => +r.w > 0).map(r => ({chain: r.chain, weight: +r.w, label: r.label}));
async function runLab() {
  const card = $('lab-plot').parentElement; busy(card, true);
  try {
    const r = await api('/api/backtest', {method: 'POST', body: {portfolios: [
      {name: 'Attuale', components: COMPONENTS.map(c => ({chain: c.chain, weight: c.weight, label: c.label}))},
      {name: 'Laboratorio', components: labComponents()}], rebalance: 'Y'}});
    if (r.error) throw new Error(r.error);
    plot('lab-plot', r.results.map(s => ({x: s.dates, y: s.index.map(v => v * 10000), name: s.name, type: 'scatter', mode: 'lines', line: {color: colorFor(s.name), width: 2}, hovertemplate: '%{y:,.0f} €'})), {margin: {l: 56, r: 16, t: 8, b: 30}});
    const M = [['CAGR', 'cagr', pct], ['Volatilità', 'vol', v => pct(v, 1, false)], ['Sharpe', 'sharpe', v => num(v)], ['Max drawdown', 'max_dd', pct], ['Anno peggiore', 'worst_year', pct]];
    $('lab-metrics').innerHTML = `<thead><tr><th></th>${r.results.map(s => `<th class="num"><span class="sw" style="background:${colorFor(s.name)}"></span>${esc(s.name)}</th>`).join('')}</tr></thead><tbody>` +
      M.map(([l, k, f]) => `<tr><td>${l}</td>${r.results.map(s => `<td class="num">${esc(s.metrics[k] == null ? '–' : f(s.metrics[k]))}</td>`).join('')}</tr>`).join('') +
      `<tr><td colspan="${r.results.length + 1}" class="small muted">Dal ${fmtDate(r.start)}, ribilanciamento annuale${r.warnings?.length ? ' · ' + esc(r.warnings.join('; ')) : ''}${r.proxies?.length ? ' · storico allungato con proxy per ' + new Set(r.proxies.map(x => x.asset)).size + ' titoli' : ''}</td></tr></tbody>`;
  } catch (e) { $('lab-metrics').innerHTML = `<tr><td class="err">${esc(e.message)}</td></tr>` } finally { busy(card, false) }
}
async function runMC() {
  const v = $('mc-fan').closest('.grid'); busy(v, true);
  try {
    const body = {years: +$('mc-years').value || 10, monthly: +$('mc-month').value || 0, method: $('mc-method').value,
      initial: $('mc-init').value ? +$('mc-init').value : null, inflation: (+$('mc-infl').value || 0) / 100, n: 5000,
      exp_return: $('mc-ret').value === '' ? null : +$('mc-ret').value / 100, exp_vol: $('mc-vol').value === '' ? null : +$('mc-vol').value / 100};
    if ($('mc-alloc').value === 'lab') body.components = labComponents();
    const r = await api('/api/montecarlo', {method: 'POST', body});
    if (r.error) throw new Error(r.error);
    const now = new Date(); const xs = Array.from({length: r.months + 1}, (_, i) => localISO(new Date(now.getFullYear(), now.getMonth() + i, 1)));
    const b = r.bands, band = C.s[0];
    const fill = a => band.replace('rgb', 'rgba').replace(')', `,${a})`);
    plot('mc-fan', [
      {x: xs, y: b['95'], line: {width: 0}, hoverinfo: 'skip', showlegend: false, type: 'scatter'},
      {x: xs, y: b['5'], fill: 'tonexty', fillcolor: fill(0.15), line: {width: 0}, name: '5–95° percentile', type: 'scatter', hovertemplate: '%{y:,.0f} €'},
      {x: xs, y: b['75'], line: {width: 0}, hoverinfo: 'skip', showlegend: false, type: 'scatter'},
      {x: xs, y: b['25'], fill: 'tonexty', fillcolor: fill(0.3), line: {width: 0}, name: '25–75° percentile', type: 'scatter', hovertemplate: '%{y:,.0f} €'},
      {x: xs, y: b['50'], line: {color: band, width: 2.5}, name: 'Mediana', type: 'scatter', hovertemplate: '%{y:,.0f} €'},
      {x: xs, y: r.invested, line: {color: C.muted, width: 2, dash: 'dot'}, name: 'Versato', type: 'scatter', hovertemplate: '%{y:,.0f} €'},
      {x: xs, y: b['95'], line: {width: 0}, name: '95°', type: 'scatter', showlegend: false, hovertemplate: '%{y:,.0f} €'},
    ], {});
    const e = r.histogram.edges, mids = e.slice(0, -1).map((x, i) => (x + e[i + 1]) / 2);
    plot('mc-hist', [{x: mids, y: r.histogram.counts.map(c => c / r.n), type: 'bar', marker: {color: band, line: {color: C.panel, width: 1}}, name: 'Probabilità', hovertemplate: '%{x:,.0f} €: %{y:.1%}<extra></extra>'}],
      {hovermode: 'closest', bargap: 0.05, yaxis: {gridcolor: C.line, tickformat: '.0%'}, xaxis: {gridcolor: C.line, tickformat: ',.0f'}, showlegend: false,
       shapes: [{type: 'line', x0: r.invested.at(-1), x1: r.invested.at(-1), yref: 'paper', y0: 0, y1: 1, line: {color: C.muted, dash: 'dot', width: 2}}],
       annotations: [{x: r.invested.at(-1), yref: 'paper', y: 1, text: 'versato', showarrow: false, xanchor: 'left', font: {color: C.muted}}]});
    const f = r.final;
    facts('mc-kpis', [
      ['Mediana finale', eur(f['50'], 0), ''], ['Scenario sfavorevole (5%)', eur(f['5'], 0), ''], ['Scenario favorevole (95%)', eur(f['95'], 0), ''],
      ['Versato totale', eur(r.invested.at(-1), 0), ''], ['Probabilità di perdere', pct(r.prob_loss, 1, false), ''],
      ['Probabilità di raddoppiare', pct(r.prob_double, 1, false), ''], ['Drawdown tipico lungo il percorso', pct(r.worst_path_dd, 1), 'neg'],
    ]);
    $('mc-note').textContent = `${num(r.n, 0)} simulazioni su ${r.months} mesi. Metodo: ${r.method === 'bootstrap' ? 'blocchi di 6 mesi estratti a caso dallo storico' : 'rendimenti lognormali'} (${r.history_months} mesi di storico dal ${fmtDate(r.history_from)}: CAGR ${pct(r.hist_cagr)}, volatilità ${pct(r.hist_vol, 1, false)}).` +
      (r.inflation ? ` Valori in euro di oggi, al netto di un'inflazione del ${num(r.inflation * 100, 1)}%.` : '') + ' Il passato non garantisce i rendimenti futuri.';
  } catch (e) { $('mc-note').innerHTML = `<span class="err">${esc(e.message)}</span>` } finally { busy(v, false) }
}

// ====================================================================== movimenti
let ASSETS = [], TXS = [];
async function loadMov() {
  [ASSETS, TXS] = await Promise.all([api('/api/assets'), api('/api/transactions')]);
  const pos = {}; (PF?.positions || []).forEach(p => pos[p.id] = p);
  $('a-table').innerHTML = `<thead><tr><th>Titolo</th><th>Simbolo</th><th class="hide-sm">Proxy storico</th><th>Classe / area</th><th class="num">Quantità</th><th class="num">Prezzo</th><th></th></tr></thead><tbody>` +
    ASSETS.map(a => `<tr><td class="name"><b title="${esc(a.name)}">${esc(a.name)}</b><small>${esc(a.isin)}</small></td><td>${esc(a.price_source === 'fixed' ? 'fisso' : a.price_source === 'manual' ? 'manuale' : (a.symbol || '').replace('BIT:', 'Borsa It. '))}</td>
      <td class="hide-sm small">${esc(a.proxy_symbol || '')}</td><td class="small">${esc(a.asset_class)} · ${esc(a.area)}<br><span class="muted">${esc(a.region)}</span></td>
      <td class="num">${amt(pos[a.id]?.qty ?? 0, 0)}</td><td class="num">${num(pos[a.id]?.last, 3)}</td>
      <td><button class="ghost" data-edit="${a.id}">Modifica</button></td></tr>`).join('') + '</tbody>';
  $('a-table').querySelectorAll('[data-edit]').forEach(b => b.onclick = () => openAsset(ASSETS.find(a => a.id === +b.dataset.edit)));
  $('tx-asset').innerHTML = ASSETS.map(a => `<option value="${a.id}">${esc(a.name)}</option>`).join('');
  const kind = {BUY: 'Acquisto', SELL: 'Vendita', DIV: 'Dividendo/cedola'};
  $('tx-table').innerHTML = `<thead><tr><th>Data</th><th>Titolo</th><th>Tipo</th><th class="num">Quantità</th><th class="num">Prezzo / importo</th><th class="num hide-sm">Commissioni</th><th class="hide-sm">Nota</th><th></th></tr></thead><tbody>` +
    TXS.map(t => `<tr><td>${fmtDate(t.date)}</td><td class="name"><b>${esc(t.asset_name)}</b></td><td>${kind[t.kind] || esc(t.kind)}</td>
      <td class="num">${t.kind === 'DIV' ? '' : amt(t.quantity, t.quantity % 1 ? 3 : 0)}</td><td class="num">${t.kind === 'DIV' ? amt(t.price, 2) : num(t.price, 4)}</td><td class="num hide-sm">${num(t.fees)}</td>
      <td class="hide-sm small">${t.source ? '<span class="tag">calcolato</span> ' : ''}${esc(t.note)}</td><td style="white-space:nowrap"><button class="ghost" data-tx="${t.id}">Modifica</button><button class="ghost danger" data-txd="${t.id}" aria-label="Elimina">✕</button></td></tr>`).join('') + '</tbody>';
  $('tx-table').querySelectorAll('[data-tx]').forEach(b => b.onclick = () => editTx(TXS.find(t => t.id === +b.dataset.tx)));
  $('tx-table').querySelectorAll('[data-txd]').forEach(b => b.onclick = () => confirmBtn(b, async () => { await api('/api/transactions/' + b.dataset.txd, {method: 'DELETE'}); toast('Movimento eliminato'); afterChange() }));
}
// two-step confirm on the button itself (confirm() is not used)
function confirmBtn(b, fn) {
  if (b.dataset.armed) { fn(); return }
  const old = b.textContent; b.dataset.armed = 1; b.textContent = 'Conferma?';
  setTimeout(() => { delete b.dataset.armed; b.textContent = old }, 3000);
}
function editTx(t) {
  $('tx-id').value = t.id; $('tx-asset').value = t.asset_id; $('tx-date').value = t.date; $('tx-kind').value = t.kind;
  $('tx-qty').value = t.quantity; $('tx-price').value = t.price; $('tx-fees').value = t.fees; $('tx-note').value = t.note || '';
  $('tx-save').textContent = 'Salva modifica'; $('tx-cancel').style.display = ''; kindChanged();
  if (t.source) toast('Riga calcolata: se la salvi resta come la scrivi e non si ricalcola più');
  $('tx-form').scrollIntoView({behavior: 'smooth', block: 'center'});
}
function resetTx() { $('tx-form').reset(); $('tx-id').value = ''; $('tx-date').value = localISO(); $('tx-save').textContent = 'Aggiungi'; $('tx-cancel').style.display = 'none'; kindChanged() }
function kindChanged() { $('tx-price-l').firstChild.textContent = $('tx-kind').value === 'DIV' ? 'Importo €' : 'Prezzo' }
async function afterChange() {
  await loadPortfolio(); await loadMov(); loaded.dashboard = false;
  loaded.andamento = loaded.analisi = loaded.esposizione = false; COMPONENTS = []; LAB = null; try { localStorage.removeItem(LAB_KEY) } catch {}
  loaded.simulazioni = false;
}
let editingAsset = null;
async function openAsset(a) {
  editingAsset = a || null;
  $('asset-title').textContent = a ? 'Modifica titolo' : 'Nuovo titolo';
  const f = {name: 'name', isin: 'isin', symbol: 'symbol', proxy: 'proxy_symbol', source: 'price_source', mult: 'price_mult', mprice: 'manual_price',
             accrued: 'accrued', class: 'asset_class', area: 'area', region: 'region', instr: 'instrument', cur: 'currency', notes: 'notes', repl: 'replication', ter: 'ter', tax: 'tax_rate', coupon: 'coupon', freq: 'coupon_freq'};
  const d = a || {price_source: 'yahoo', price_mult: 1, asset_class: 'Azionario', area: 'Sviluppati', instrument: 'ETF', currency: 'EUR', accrued: 0, coupon_freq: 2};
  Object.entries(f).forEach(([k, v]) => $('af-' + k).value = d[v] ?? '');
  $('af-mult').value = String(d.price_mult ?? 1);
  $('af-search').value = a?.isin || ''; $('af-cands').innerHTML = '';
  $('af-del').style.display = a ? '' : 'none';
  $('af-mprices').innerHTML = '';
  if (a && (a.price_source === 'manual' || (a.price_mult ?? 1) !== 1)) {
    const mp = await api(`/api/assets/${a.id}/prices`);
    $('af-mprices').innerHTML = `<h3 style="margin-top:6px">Prezzi manuali registrati</h3>
      <div class="controls"><label>Data<input type="date" id="mp-date" value="${localISO()}"></label><label>Prezzo<input type="number" step="any" id="mp-price"></label><label>Rateo €<input type="number" step="any" id="mp-acc" value="${a.accrued ?? ''}"></label><button type="button" id="mp-add">Registra prezzo</button></div>
      <div class="scroll" style="max-height:180px"><table><tbody>${mp.slice().reverse().map(p => `<tr><td>${fmtDate(p.date)}</td><td class="num">${num(p.price, 3)}</td><td><button type="button" class="ghost danger" data-mpd="${esc(p.date)}">✕</button></td></tr>`).join('')}</tbody></table></div>`;
    $('mp-add').onclick = async () => {
      if (!$('mp-price').value) return;
      await api(`/api/assets/${a.id}/price`, {method: 'POST', body: {date: $('mp-date').value, price: +$('mp-price').value, accrued: $('mp-acc').value === '' ? null : +$('mp-acc').value}});
      toast('Prezzo registrato'); $('dlg-asset').close(); afterChange();
    };
    $('af-mprices').querySelectorAll('[data-mpd]').forEach(b => b.onclick = () => confirmBtn(b, async () => { await api(`/api/assets/${a.id}/prices/${b.dataset.mpd}`, {method: 'DELETE'}); $('dlg-asset').close(); afterChange() }));
  }
  $('dlg-asset').showModal();
}

// ====================================================================== wiring
let started = false;
async function boot() {
  document.body.classList.remove('signed-out');
  if (started) return; started = true;
  readColors();
  if (UI.p.ctl.sort) [sortKey, sortDir] = UI.p.ctl.sort;
  UI.initCards();
  UI.list('cols-pos', 'dashboard', 'Colonne delle posizioni', Object.entries(POS_COLS).map(([k, c]) => [k, c[0], narrow() ? ['name', 'value', 'pnl_pct'].includes(k) : !['tax', 'net', 'ter', 'ter_cost', 'region', 'isin'].includes(k)]), () => PF && renderPosTable(),
    {locked: ['name'], presets: {Essenziale: ['name', 'value', 'pnl_pct'], Completo: ['name', 'value', 'pnl_pct', 'pnl', 'day_change_pct', 'weight', 'qty', 'avg_price', 'last', 'cost', 'accrued'], 'Tasse e costi': ['name', 'value', 'pnl', 'tax', 'net', 'ter', 'ter_cost']}});
  UI.list('kpis', 'dashboard', 'Indicatori', [['cost', 'Valore di carico'], ['net', 'Netto se vendi oggi'], ['tax', 'Imposte stimate'], ['ter', 'Costo annuo degli ETF'], ['income', 'Dividendi e cedole incassati'], ['accrued', 'Rateo maturato', false], ['gross', 'Valore con rateo', false], ['realized', 'Plusvalenze realizzate', false], ['stamp', 'Bollo annuo stimato', false], ['n', 'Posizioni aperte', false]], () => PF && renderDashboard());
  UI.list('kpis-perf', 'andamento', 'Indicatori', [['period', 'Periodo'], ['start', 'Valore iniziale'], ['end', 'Valore finale'], ['flows', 'Versato netto'], ['gain', 'Guadagno'], ['twr', 'TWR'], ['irr', 'IRR'], ['ann', 'TWR annualizzato', false], ['dd', 'Discesa massima']], () => lastPerf && renderPerf(lastPerf));
  UI.list('rows-metrics', 'analisi', 'Metriche', Object.entries(METRICS).map(([k, m]) => [k, m[0], !['irr', 'invested', 'dd_peak', 'dd_trough', 'calmar', 'upi', 'info_ratio'].includes(k)]), () => lastBT && renderBacktest(lastBT),
    {presets: {Essenziale: ['cagr', 'final', 'vol', 'max_dd', 'underwater', 'worst_year'], Tutte: Object.keys(METRICS)}});
  UI.initKeep();
  // colours, decimals or hidden amounts changed: draw again what is on screen, the other pages when they open
  const redraw = () => { readColors(); $('hide').setAttribute('aria-pressed', UI.p.hide); if (!PF) return; renderDashboard(); initBenchChecks(); Object.keys(loaded).forEach(k => loaded[k] = false); if (EX) renderExposure(); route() };
  UI.initDialog(redraw); $('hide').setAttribute('aria-pressed', UI.p.hide);
  const TITLES = {dashboard: 'Riepilogo', esposizione: 'Esposizione', andamento: 'Andamento', analisi: 'Analisi', simulazioni: 'Simulazioni', movimenti: 'Movimenti'};
  $('custom').onclick = () => UI.openDialog(view, TITLES[view]);
  $('more').onclick = () => $('dlg-more').showModal();
  $('more-custom').onclick = () => { $('dlg-more').close(); $('custom').onclick() };
  document.querySelectorAll('#dlg-more a').forEach(a => a.onclick = () => $('dlg-more').close());
  document.querySelectorAll('.sheet').forEach(d => d.addEventListener('click', e => { if (e.target === d) d.close() }));
  $('hide').onclick = UI.toggleHide;
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', redraw);
  const bands = () => document.querySelectorAll('.band').forEach(x => x.hidden = $('b-reb').value !== 'B'); $('b-reb').addEventListener('change', bands); bands();
  $('inv-form').onsubmit = invest; $('inc-months').addEventListener('change', loadIncome);
  BENCH = await api('/api/benchmarks').catch(() => []);
  initBenchChecks(); initPerfControls();
  $('tx-date').value = localISO(); $('imp-date').value = localISO();
  const cfg = await api('/api/settings').catch(() => ({})); $('imp-opening').value = cfg.opening_date || ''; STRATS = cfg.strategies || []; useStrategy(0);
  if (!location.hash) history.replaceState(null, '', '#' + UI.p.start);
  window.addEventListener('hashchange', route);
  await loadPortfolio();
  initBenchChecks();
  route();
  setInterval(() => { if (UI.p.auto && !document.hidden) { loadPortfolio(); if (location.hash === '#esposizione') loadExposure() } }, 60000);

  $('refresh').onclick = async () => { $('updated').textContent = 'Aggiornamento…'; await loadPortfolio(true); toast('Prezzi aggiornati') };
  $('b-go').onclick = loadBacktest;
  $('x-fund').onchange = $('x-bonds').onchange = () => { exLimit = 200; renderExposure() };
  $('x-find').oninput = () => { exLimit = 200; renderExposure() };
  $('x-more').onclick = () => { exLimit += 200; renderExposure() };
  $('b-log').onchange = () => lastBT && renderBacktest(lastBT);
  $('b-benchs').onchange = $('b-strats').onchange = pickBench;
  $('lab-go').onclick = runLab;
  $('lab-reset').onclick = () => { resetLab(); renderLab(); runLab() };
  $('lab-norm').onclick = () => { const s = LAB.reduce((a, b) => a + (+b.w || 0), 0); if (s > 0) LAB.forEach(r => r.w = +((+r.w || 0) * 100 / s).toFixed(2)); saveLab(); renderLab() };
  $('lab-add').onclick = () => {
    const s = $('lab-sym').value.trim().toUpperCase(); if (!s) return;
    LAB.push({label: s, chain: [s], w: +$('lab-w').value || 0, cur: null}); $('lab-sym').value = ''; saveLab(); renderLab();
  };
  $('mc-go').onclick = runMC;
  $('tx-kind').onchange = kindChanged;
  $('tx-cancel').onclick = resetTx;
  $('tx-form').onsubmit = async e => {
    e.preventDefault();
    const body = {asset_id: +$('tx-asset').value, date: $('tx-date').value, kind: $('tx-kind').value, quantity: +$('tx-qty').value || 0,
      price: +$('tx-price').value || 0, fees: +$('tx-fees').value || 0, note: $('tx-note').value};
    try {
      const id = $('tx-id').value;
      await api('/api/transactions' + (id ? '/' + id : ''), {method: id ? 'PUT' : 'POST', body});
      toast(id ? 'Movimento modificato' : 'Movimento aggiunto'); resetTx(); afterChange();
    } catch (err) { toast('Errore: ' + err.message) }
  };
  $('a-new').onclick = () => openAsset(null);
  $('af-close').onclick = () => $('dlg-asset').close();
  $('af-source').onchange = () => { if ($('af-source').value === 'manual' && !$('af-proxy').value) $('af-proxy').value = 'IITB.MI' };
  $('af-resolve').onclick = async () => {
    const q = $('af-search').value.trim(); if (!q) return;
    $('af-cands').innerHTML = '<span class="muted small">Ricerca…</span>';
    try {
      const c = await api('/api/resolve?q=' + encodeURIComponent(q) + ($('af-mprice').value ? '&price=' + $('af-mprice').value : ''));
      if (/^[A-Z]{2}[A-Z0-9]{9}\d$/.test(q.toUpperCase()) && !$('af-isin').value) $('af-isin').value = q.toUpperCase();
      $('af-cands').innerHTML = c.length ? c.map(x => `<button type="button" data-s="${esc(x.symbol)}" data-c="${esc(x.currency)}" data-b="${x.bond ? 1 : ''}" title="${esc(x.desc || '')}">${esc(x.desc ? x.desc : x.symbol)} · ${num(x.last, 3)} ${esc(x.currency)}</button>`).join('') : '<span class="muted small">Nessun risultato: inserisci il simbolo a mano o usa il prezzo manuale.</span>';
      $('af-cands').querySelectorAll('button').forEach(b => b.onclick = () => { $('af-symbol').value = b.dataset.s; $('af-cur').value = b.dataset.c; $('af-source').value = 'yahoo';
        if (b.dataset.b) { $('af-mult').value = '0.01'; $('af-class').value = 'Obbligazionario'; $('af-area').value = 'Obbligazioni'; $('af-instr').value = $('af-instr').value || 'Obbligazione' } });
    } catch (e) { $('af-cands').innerHTML = `<span class="err small">${esc(e.message)}</span>` }
  };
  $('asset-form').onsubmit = async e => {
    e.preventDefault();
    const body = {name: $('af-name').value, isin: $('af-isin').value.trim().toUpperCase(), symbol: $('af-symbol').value.trim().toUpperCase(),
      proxy_symbol: $('af-proxy').value.replace(/\s/g, '').toUpperCase(), price_source: $('af-source').value, price_mult: +$('af-mult').value,
      manual_price: $('af-mprice').value === '' ? null : +$('af-mprice').value, accrued: +$('af-accrued').value || 0,
      asset_class: $('af-class').value, area: $('af-area').value, region: $('af-region').value, instrument: $('af-instr').value,
      currency: $('af-cur').value || 'EUR', notes: $('af-notes').value, replication: $('af-repl').value,
      ter: $('af-ter').value === '' ? null : +$('af-ter').value, tax_rate: $('af-tax').value === '' ? null : +$('af-tax').value, coupon: $('af-coupon').value.trim(), coupon_freq: +$('af-freq').value || 2};
    try {
      await api('/api/assets' + (editingAsset ? '/' + editingAsset.id : ''), {method: editingAsset ? 'PUT' : 'POST', body});
      $('dlg-asset').close(); toast('Titolo salvato'); afterChange();
    } catch (err) { toast('Errore: ' + err.message) }
  };
  $('af-del').onclick = () => confirmBtn($('af-del'), async () => {
    await api('/api/assets/' + editingAsset.id, {method: 'DELETE'}); $('dlg-asset').close(); toast('Titolo eliminato con i suoi movimenti'); afterChange();
  });
  // ---- upload: always preview first, then import the same files
  let picked = [], tables = [], manual = [];  // tables: columns of each file as read; manual: the user's choices, null = automatic
  const stale = () => { $('imp-go').disabled = true };
  const pick = files => {
    picked = [...files]; tables = []; manual = []; stale(); if (!picked.length) return;
    $('imp-names').textContent = picked.map(f => f.name).join(', ');
    // the download day is the best guess for the date of the statement
    $('imp-date').value = localISO(new Date(Math.min(...picked.map(f => f.lastModified))));
    doImport(true);
  };
  const STATE = {new: ['nuovo', 'pos'], dup: ['doppione', 'muted'], skip: ['saltato', 'muted'], unmatched: ['da abbinare', 'neg']};
  const doImport = async preview => {
    const f = new FormData();
    picked.forEach(x => f.append('files', x, x.name));
    f.append('text', $('imp-text').value); f.append('date', $('imp-date').value); f.append('opening', $('imp-opening').value);
    f.append('preview', preview);
    const map = {}; $('imp-out').querySelectorAll('[data-map]').forEach(x => { if (x.value) map[x.dataset.map] = x.value });
    f.append('mapping', JSON.stringify(map)); f.append('columns', JSON.stringify(Array.from(manual, m => m ?? null)));
    const focus = document.activeElement?.id;
    busy($('imp-out'), true); stale();
    try { renderImport(await api('/api/import', {method: 'POST', body: f}), map) }
    catch (e) { $('imp-out').innerHTML = `<p class="err">${esc(e.message)}</p>` + tables.map(columnsHtml).join(''); bindColumns() }
    finally { busy($('imp-out'), false); if (focus?.startsWith('col-')) $(focus)?.focus() }
    if (!preview && !$('imp-out').querySelector('.err')) {
      picked = []; tables = []; manual = []; $('imp-files').value = ''; $('imp-text').value = ''; $('imp-names').textContent = 'Importazione completata. Puoi caricare altri file.';
      afterChange();
    }
  };
  function columnsHtml(t, i) {
    const pickField = j => `<select id="col-${i}-${j}" data-col="${j}" data-file="${i}" aria-label="Contenuto della colonna ${j + 1} ${esc(t.names[j])}"><option value="">ignora</option>` +
      Object.entries(t.fields).map(([f, l]) => `<option value="${f}" ${t.cols[f] === j ? 'selected' : ''}>${esc(l)}</option>`).join('') + '</select>';
    return `<details class="cols" ${t.error || manual[i] ? 'open' : ''}><summary><b>${esc(t.name)}</b>: ${t.error ? `<span class="neg">${esc(t.error)}</span>` : 'controlla o cambia le colonne'}</summary>
      <div class="controls"><label>Contenuto<select id="col-${i}-kind" data-kind="${i}"><option value="orders">ordini eseguiti</option><option value="positions" ${t.kind === 'positions' ? 'selected' : ''}>portafoglio</option></select></label>
        <label>Riga delle intestazioni (0 = nessuna)<input type="number" min="0" id="col-${i}-head" data-head="${i}" value="${t.head + 1}"></label></div>
      <div class="scroll"><table><thead><tr>${t.names.map((n, j) => `<th>${pickField(j)}<div>${esc(n) || '–'}</div></th>`).join('')}</tr></thead>
        <tbody>${t.sample.map(r => `<tr>${r.map(c => `<td class="small">${esc(c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
      ${t.kind === 'orders' && t.cols.side == null ? '<p class="note">Senza la colonna del segno, le quantità negative sono vendite e le altre acquisti.</p>' : ''}</details>`;
  }
  function bindColumns() {
    const change = (i, patch) => {
      const t = tables[i];
      manual[i] = {kind: t.kind, head: t.head, cols: t.cols, ...patch};
      Object.assign(t, manual[i], {cols: manual[i].cols || {}});
      doImport(true);
    };
    const each = (sel, fn) => $('imp-out').querySelectorAll(sel).forEach(x => x.onchange = () => fn(x));
    each('[data-kind]', x => change(+x.dataset.kind, {kind: x.value, cols: null}));
    each('[data-head]', x => change(+x.dataset.head, {head: Math.max(0, Math.trunc(+x.value)) - 1, cols: null}));
    each('[data-col]', x => {
      const j = +x.dataset.col, cols = Object.fromEntries(Object.entries(tables[x.dataset.file].cols).filter(([, c]) => c !== j));
      if (x.value) cols[x.value] = j;
      change(+x.dataset.file, {cols});
    });
  }
  function renderImport(r, map) {
    tables = r.files;
    const n = k => r.orders.filter(o => o.state === k).length;
    const opts = v => `<option value="">scegli…</option><option value="new" ${v === 'new' ? 'selected' : ''}>crea un nuovo titolo</option>` +
      ASSETS.map(a => `<option value="${a.id}" ${v === String(a.id) ? 'selected' : ''}>${esc(a.name)}</option>`).join('');
    const asked = new Set();
    const chooser = o => {
      if (asked.has(o.name) || !(o.state === 'unmatched' || map[o.name])) return ''; asked.add(o.name);
      return ` <select data-map="${esc(o.name)}" aria-label="Abbina ${esc(o.name)}">${opts(map[o.name])}</select>`;
    };
    let h = `<p><b>${r.preview ? 'Anteprima, non ho ancora salvato nulla' : 'Importazione completata'}</b>: ${n('new')} ordini nuovi, ${n('dup')} doppioni, ${n('skip')} saltati${n('unmatched') ? `, <span class="neg">${n('unmatched')} da abbinare</span>` : ''}${r.positions ? `, ${r.positions} posizioni lette` : ''}.</p>`;
    if (r.preview) h += tables.map(columnsHtml).join('');
    if (r.orders.length) h += `<div class="scroll"><table><thead><tr><th>Data</th><th>Titolo</th><th>Tipo</th><th class="num">Quantità</th><th class="num">Prezzo</th><th>Esito</th></tr></thead><tbody>` +
      r.orders.map(o => `<tr><td>${fmtDate(o.when)}</td><td class="name"><b>${esc(o.name)}</b></td><td>${o.kind === 'BUY' ? 'Acquisto' : o.kind === 'SELL' ? 'Vendita' : '–'}</td><td class="num">${num(o.qty, o.qty % 1 ? 3 : 0)}</td><td class="num">${num(o.price, 4)}</td>
        <td class="small"><span class="${STATE[o.state][1]}">${STATE[o.state][0]}</span>${o.why && o.state !== 'unmatched' ? ' · ' + esc(o.why) : ''}${r.preview ? chooser(o) : ''}</td></tr>`).join('') + '</tbody></table></div>';
    if (r.derived.length) h += `<h3 style="margin-top:14px">Saldi calcolati dall'estratto</h3><div class="scroll"><table><thead><tr><th>Data</th><th>Titolo</th><th>Riga</th><th class="num">Quantità</th><th class="num">Prezzo medio</th><th class="num">Quantità finale</th></tr></thead><tbody>` +
      r.derived.map(d => `<tr><td>${fmtDate(d.date)}</td><td class="name"><b>${esc(d.name)}</b></td><td class="small">${d.source === 'opening' ? 'saldo iniziale' : d.kind === 'BUY' ? 'rettifica +' : 'rettifica −'}</td><td class="num">${num(d.qty, d.qty % 1 ? 3 : 0)}</td><td class="num">${num(d.price, 4)}</td><td class="num">${num(d.final_qty, d.final_qty % 1 ? 3 : 0)}</td></tr>`).join('') + '</tbody></table></div>';
    if (r.actions.length) h += `<ul class="small">${r.actions.map(a => `<li><b>${esc(a.name)}</b>: ${esc(a.action)}${a.symbol ? ' (' + esc(a.symbol) + ')' : ''}</li>`).join('')}</ul>`;
    $('imp-out').innerHTML = h; bindColumns();
    $('imp-out').querySelectorAll('[data-map]').forEach(x => x.onchange = () => doImport(true));
    $('imp-go').disabled = !r.preview || !(n('new') || r.positions) || tables.some(t => t.error);
  }
  $('imp-files').onchange = e => pick(e.target.files);
  const drop = $('imp-drop');
  ['dragenter', 'dragover'].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.add('over') }));
  ['dragleave', 'drop'].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.remove('over') }));
  drop.addEventListener('drop', e => pick(e.dataTransfer.files));
  ['imp-date', 'imp-opening'].forEach(id => $(id).oninput = stale);
  $('imp-text').oninput = () => { manual.length = Math.min(manual.length, picked.length); stale() };
  $('imp-preview').onclick = () => doImport(true);
  $('imp-go').onclick = () => doImport(false);
  document.querySelectorAll('[data-dl]').forEach(b => b.onclick = () => download(b.dataset.dl, b.dataset.name).catch(e => toast('Errore: ' + e.message)));
  $('restore').onchange = async e => {
    const f = e.target.files[0]; if (!f) return;
    try { await api('/api/restore', {method: 'POST', body: await f.text()}); toast('Backup ripristinato'); afterChange() } catch (err) { toast('Errore: ' + err.message) }
    e.target.value = '';
  };
}

// ====================================================================== login (only when the server runs in cloud mode)
const FB = 'https://www.gstatic.com/firebasejs/12.8.0/';
async function start() {
  const cfg = (await (await fetch('/api/config')).json()).firebase;
  if (!cfg) return boot();
  const [{initializeApp}, A] = await Promise.all([import(FB + 'firebase-app.js'), import(FB + 'firebase-auth.js')]);
  const auth = A.getAuth(initializeApp(cfg));
  auth.languageCode = 'it';
  const err = m => { $('login-err').textContent = m };
  $('login-go').onclick = () => { err(''); A.signInWithPopup(auth, new A.GoogleAuthProvider()).catch(e => {
    if (!['auth/popup-closed-by-user', 'auth/cancelled-popup-request'].includes(e.code)) err('Accesso non riuscito: ' + (e.code || e.message)) }) };
  $('logout').onclick = async () => { try { localStorage.removeItem(LAB_KEY) } catch {} await A.signOut(auth); location.reload() };
  A.onAuthStateChanged(auth, async u => {
    getToken = u ? () => u.getIdToken() : null;
    $('logout').hidden = !u; $('login').hidden = !!u;
    if (!u) return;
    try { await api('/api/settings'); await boot() } // the server decides who may enter
    catch (e) { $('login').hidden = false; await A.signOut(auth); err(e.message) }
  });
}
start().catch(e => { $('login').hidden = false; $('login-go').hidden = true; $('login-err').textContent = 'Avvio non riuscito: ' + e.message });
}
