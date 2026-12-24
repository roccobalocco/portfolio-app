// "Frontiera efficiente" in the simulations page: calculated only on request, it shows and never changes the strategy.
const Frontier = (() => {
  const $ = id => document.getElementById(id);
  const SHAPES = [['circle', '●'], ['diamond', '◆'], ['square', '■'], ['triangle-up', '▲'], ['star', '★'], ['triangle-down', '▼'], ['pentagon', '⬟'], ['hexagon', '⬢']];
  const NOW = 'Attuale', NOW_EQ = 'Attuale senza obbligazioni', BOND = 'Obbligazionario';
  let ctx, R = null, runs = 0; // ctx: helpers and live data of app.js; R: last result, with the choices it was made with

  function init(c) {
    ctx = c; $('fr-form').onsubmit = run;
    $('fr-point').oninput = () => { drawChart(); drawWeights() };
    $('fr-vs').onchange = drawWeights;
  }

  // ---- request
  async function request() {
    const {comps, strats, lab, region} = await ctx.data(), byRegion = $('fr-by').value === 'region', bonds = $('fr-bonds').checked;
    const mine = comps.filter(c => bonds || c.class !== BOND), out = new Set(comps.filter(c => !mine.includes(c)).map(c => c.label));
    const components = mine.map(c => ({chain: c.chain, label: c.label, weight: c.weight, ...(byRegion && {group: region(c.asset_id)})}));
    const sum = list => list.reduce((w, [k, v]) => ({...w, [k]: (w[k] || 0) + v}), {});
    const warn = [], current = out.size ? NOW_EQ : NOW;
    const portfolios = [{name: current, weights: sum(mine.map(c => [c.label, c.weight]))}];
    strats.forEach(s => {
      const weights = byRegion ? s.targets : sum(ctx.strategyPortfolio(s, warn).components.map(c => [c.label, c.weight]));
      if (Object.values(weights).some(v => v > 0)) portfolios.push({name: s.name, weights});
    });
    // the laboratory starts as a copy of the current weights: shown only once it differs
    const test = lab.filter(r => +r.w > 0 && !out.has(r.label)), tot = test.reduce((a, r) => a + +r.w, 0), all = mine.reduce((a, c) => a + c.weight, 0);
    const now = sum(mine.map(c => [c.label, c.weight / all])), next = sum(test.map(r => [r.label, r.w / tot]));
    if (test.length && Object.keys({...now, ...next}).some(k => Math.abs((now[k] || 0) - (next[k] || 0)) > .001)) {
      test.filter(r => !(r.label in now)).forEach(r => components.push({chain: r.chain, label: r.label, weight: 0})); // instruments tried there, not owned
      portfolios.push({name: 'Laboratorio', weights: next});
    }
    if (new Set(components.map(c => c.group || c.label)).size < 2)
      throw new Error(`Servono almeno due ${byRegion ? 'regioni' : 'titoli'} da combinare.${out.size ? ' Prova a includere le obbligazioni.' : byRegion ? ' Prova a calcolare per singolo titolo.' : ''}`);
    const min = +$('fr-min').value, max = +$('fr-max').value, n = +$('fr-n').value;
    return {body: {components, portfolios, min_w: min / 100, max_w: max / 100, start: $('fr-start').value || null, n, rf: ctx.rf()},
      warn, current, choices: `${byRegion ? 'per regione' : 'per singolo titolo'}, ${out.size ? 'senza obbligazioni, ' : ''}pesi tra ${ctx.num(min, 0)}% e ${ctx.num(max, 0)}%, ${ctx.num(n, 0)} simulazioni`};
  }
  async function run(e) {
    e.preventDefault(); const b = $('fr-go'), msg = $('fr-msg');
    b.disabled = true; msg.className = 'note'; msg.textContent = 'Calcolo in corso…'; ctx.busy($('fr-out'), true);
    try {
      const q = await request(), r = await ctx.api('/api/frontier', {method: 'POST', body: q.body});
      R = {...r, ...q, warnings: [...q.warn, ...r.warnings]}; runs++;
      const at = r.portfolios.find(p => p.name === R.current)?.vol ?? 0, near = r.resampled.reduce((k, p, i) => Math.abs(p.vol - at) < Math.abs(r.resampled[k].vol - at) ? i : k, 0);
      $('fr-point').max = r.resampled.length - 1; $('fr-point').value = near; // start from the risk of today
      const others = r.portfolios.filter(p => p.name !== R.current);
      $('fr-vs').innerHTML = others.map(p => `<option>${ctx.esc(p.name)}</option>`).join(''); $('fr-vs').parentElement.hidden = !others.length;
      msg.textContent = `Calcolata ${R.choices}. Storico: ${r.history.months} mesi, da ${month(r.history.from)} a ${month(r.history.to)}.`;
      $('fr-out').hidden = false; draw();
    } catch (x) { R = null; $('fr-out').hidden = true; msg.className = 'warn err'; msg.textContent = x.message }
    finally { b.disabled = false; ctx.busy($('fr-out'), false) }
  }
  const month = s => s.slice(5) + '/' + s.slice(0, 4), year = x => ctx.pct(x, 1, false);
  const draw = () => { if (R) { drawChart(); drawList(); drawWeights(); drawNotes(); Glossary.mark($('fr-out')) } }; // also when the page opens again: colours may have changed

  // ---- chart
  const marks = () => [...R.portfolios.map((p, i) => ({...p, shape: SHAPES[i % SHAPES.length], color: ctx.colorFor(p.name)})),
    ...[['Rischio minimo', R.references.min_variance, 'circle-open', '○'], ['Massimo Sharpe', R.references.max_sharpe, 'diamond-open', '◇'], ['Pesi uguali', R.references.equal_weight, 'square-open', '□']]
      .filter(x => x[1]).map(([name, p, ...shape]) => ({...p, name, shape, color: ctx.colors().ink, ref: true}))];
  async function drawChart() {
    const C = ctx.colors(), hue = C.s[6], pts = marks(), sel = R.resampled[+$('fr-point').value], el = $('fr-plot');
    const xs = [...R.assets, ...pts, ...R.frontier, ...R.resampled].map(p => p.vol), ys = [...R.assets, ...pts, ...R.frontier].map(p => p.ret).concat(R.band.flatMap(b => [b.lo, b.hi]));
    const span = v => { const a = Math.min(...v), b = Math.max(...v), m = (b - a || .01) * .07; return [a - m, b + m] }, X = span(xs), Y = span(ys);
    const line = (list, name, color, width, extra) => ({x: list.map(p => p.vol), y: list.map(p => p.ret), name, type: 'scatter', mode: 'lines', line: {color, width}, hovertemplate: `${name}<br>rischio %{x:.1%}, rendimento %{y:.1%}<extra></extra>`, ...extra});
    const dots = (list, marker, extra) => ({x: list.map(p => p.vol), y: list.map(p => p.ret), text: list.map(p => ctx.esc(p.name || p.label)), type: 'scatter', mode: 'markers', marker, showlegend: false, hovertemplate: '%{text}<br>rischio %{x:.1%}, rendimento %{y:.1%}<extra></extra>', ...extra});
    const edge = (k, extra) => ({x: R.band.map(b => b.vol), y: R.band.map(b => b[k]), type: 'scatter', mode: 'lines', line: {width: 0}, hoverinfo: 'skip', showlegend: false, ...extra});
    await ctx.plot('fr-plot', [
      edge('hi'), edge('lo', {fill: 'tonexty', fillcolor: ctx.soft(hue), name: 'Incertezza (8 simulazioni su 10)', showlegend: true}),
      line(R.frontier, 'Frontiera semplice', C.muted, 1.5),
      line(R.resampled, 'Frontiera ricampionata', hue, 4, {meta: 'pick'}),
      dots(R.assets, {color: C.other, size: 6, opacity: .7}, {name: R.body.components.some(c => c.group) ? 'Singole regioni' : 'Singoli titoli', showlegend: true}),
      dots([{...sel, name: 'Punto scelto'}], {color: hue, size: 24, symbol: 'circle-open', line: {width: 3}}), // a ring: what is under it stays visible
      dots(pts, {color: pts.map(p => p.color), size: 12, symbol: pts.map(p => p.shape[0]), line: {width: pts.map(p => p.ref ? 2 : 1), color: pts.map(p => p.ref ? p.color : C.panel)}}),
    ], {hovermode: 'closest', uirevision: runs, margin: {l: 60, r: 16, t: 8, b: 52}, legend: {orientation: 'h', y: -.2, font: {size: 12}},
      xaxis: {range: X, gridcolor: C.line, zeroline: false, tickformat: '.0%', title: {text: 'Rischio (volatilità annua)', standoff: 8}},
      yaxis: {range: Y, gridcolor: C.line, zerolinecolor: C.muted, tickformat: '.0%', title: {text: 'Rendimento medio annuo', standoff: 6}}});
    if (!el._fullLayout) return; // charts not downloaded
    Plotly.relayout(el, {annotations: labels(el._fullLayout._size, X, Y, [...pts, ...R.assets.map(a => ({...a, name: a.label, small: true}))])}); // the room is known only once it is drawn
    if (!el.dataset.on) { // a click on the thick line chooses the point, like the slider
      el.dataset.on = 1;
      el.on('plotly_click', ev => { const p = ev.points.find(p => p.data.meta === 'pick'); if (p) { $('fr-point').value = p.pointIndex; $('fr-point').oninput() } });
    }
  }
  // names next to the points, the important ones first and, when crowded, further away with a thin line.
  // An asset without room stays without a name: the tooltip has it
  const NEAR = [[1, 0], [-1, 0], [0, -1], [0, 1], [1, -1], [-1, -1], [1, 1], [-1, 1]], FAR = [30, 50, 70].flatMap(d => [[0, -d], [0, d], [-d, -d], [d, -d], [-d, d], [d, d]]);
  function labels({w, h}, X, Y, pts) {
    const C = ctx.colors(), taken = [], notes = [], at = p => [(p.vol - X[0]) / (X[1] - X[0]) * w, (Y[1] - p.ret) / (Y[1] - Y[0]) * h];
    const spot = (x, y, r) => taken.push([x - r, y - r, x + r, y + r]);
    pts.forEach(p => spot(...at(p), 7));
    [R.frontier, R.resampled].forEach(l => l.slice(1).forEach((p, i) => { const [a, b] = [at(l[i]), at(p)], n = Math.ceil(Math.abs(b[0] - a[0]) / 8) || 1; for (let k = 0; k <= n; k++) spot(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n, 2) }));
    pts.forEach(p => {
      const s = p.name.length > 26 ? p.name.slice(0, 25) + '…' : p.name, tw = s.length * (p.small ? 6 : 7) + 4, [x, y] = at(p);
      for (const [dx, dy, far] of [...NEAR.map(([a, b]) => [a * (tw / 2 + 9), b * 17]), ...(p.small ? [] : [...FAR, ...[30, 50, 70].flatMap(d => [[tw / 2 + 9, d], [tw / 2 + 9, -d], [-tw / 2 - 9, d], [-tw / 2 - 9, -d]])].map(d => [...d, true]))]) {
        const box = [x + dx - tw / 2, y + dy - 8, x + dx + tw / 2, y + dy + 8];
        if (box[0] < 0 || box[1] < 0 || box[2] > w || box[3] > h || taken.some(o => box[0] < o[2] && box[2] > o[0] && box[1] < o[3] && box[3] > o[1])) continue;
        taken.push(box);
        notes.push({x: p.vol, y: p.ret, text: ctx.esc(s), ax: dx, ay: dy, showarrow: true, arrowhead: 0, arrowwidth: 1, arrowcolor: far ? C.muted : 'rgba(0,0,0,0)', standoff: 6, borderpad: 0, font: {size: p.small ? 11 : 12, color: p.small ? C.muted : C.ink}});
        break;
      }
    });
    return notes;
  }

  // ---- words: a distance inside the estimation error is a tie
  function verdict(p) {
    const cap = p.within_limits ? '' : ' Non rispetta i pesi minimi e massimi scelti.';
    if (p.gap == null) return 'più prudente di ogni combinazione ammessa dai limiti: manca un confronto a pari rischio.' + cap;
    if (p.gap < -.0005 && !p.within_limits) return 'a pari rischio ha reso più della frontiera, perché non rispetta i pesi minimi e massimi scelti.';
    if (p.similar) return 'simile all\'ottimo: la distanza è dentro l\'errore di stima.' + cap;
    return `a pari rischio la frontiera avrebbe reso circa ${p.gap < .001 ? '0,1' : ctx.num(p.gap * 100, 1)} punti l'anno in più.${cap}`;
  }
  const REF = {'Rischio minimo': 'la combinazione che ha oscillato meno.', 'Massimo Sharpe': () => `il miglior rapporto tra rendimento e rischio, con un tasso privo di rischio del ${ctx.num(R.method.rf * 100)}% (si cambia in Analisi).`};
  function drawList() {
    $('fr-list').innerHTML = marks().map(p => { const t = REF[p.name];
      return `<li><span aria-hidden="true" style="color:${p.color}">${p.shape[1]}</span><div><b>${ctx.esc(p.name)}</b> <span class="muted small">rischio ${year(p.vol)}, rendimento ${year(p.ret)} l'anno</span><br>${ctx.esc(!p.ref || !t ? verdict(p) : typeof t === 'string' ? t : t())}</div></li>` }).join('');
  }

  // ---- weights of the chosen point against mine
  function drawWeights() {
    const i = +$('fr-point').value, p = R.resampled[i], own = R.portfolios.find(x => x.name === R.current), vs = R.portfolios.find(x => x.name === $('fr-vs').value && x !== own);
    const text = `rischio ${year(p.vol)}, rendimento ${year(p.ret)} l'anno`;
    $('fr-point').setAttribute('aria-valuetext', `Punto ${i + 1} di ${R.resampled.length}: ${text}`); $('fr-at').textContent = text;
    const w = (x, k) => x.weights[k] || 0, cols = [own, vs].filter(Boolean);
    const diff = d => { const v = Math.round(d * 1000) / 10; return v ? (v > 0 ? '+' : '') + ctx.num(v, 1) : '0,0' };
    const rows = R.assets.map(a => a.label).filter(k => p.range?.[k] || w(p, k) || cols.some(c => w(c, k))).sort((a, b) => w(p, b) - w(p, a));
    $('fr-weights').innerHTML = `<thead><tr><th>${R.body.components.some(c => c.group) ? 'Regione' : 'Titolo'}</th><th class="num">Punto scelto</th><th class="num">8 simulazioni su 10</th>${cols.map(c => `<th class="num">${ctx.esc(c.name)}</th><th class="num">Differenza (punti)</th>`).join('')}</tr></thead><tbody>${rows.map(k => {
      const [lo, hi] = p.range?.[k] || [0, 0];
      return `<tr><td class="name"><b title="${ctx.esc(k)}">${ctx.esc(k)}</b></td><td class="num"><b>${year(w(p, k))}</b></td><td class="num muted">${ctx.num(lo * 100, 0)}–${ctx.num(hi * 100, 0)}%</td>${cols.map(c => `<td class="num">${year(w(c, k))}</td><td class="num">${diff(w(p, k) - w(c, k))}</td>`).join('')}</tr>` }).join('')}</tbody>`;
  }
  function drawNotes() {
    const n = R.warnings.length;
    $('fr-notes').innerHTML = `<summary>Avvisi, storico usato e strumenti simili${n ? ` (${n === 1 ? '1 avviso' : n + ' avvisi'})` : ''}</summary>
      ${n ? `<ul>${R.warnings.map(x => `<li>${ctx.esc(x)}</li>`).join('')}</ul>` : ''}
      <p>Rendimenti mensili in euro da ${month(R.history.from)} a ${month(R.history.to)}: il periodo parte quando esistono i dati di tutti.</p>
      ${R.proxies.length ? `<p>Prima della quotazione dei tuoi titoli sono stati usati questi strumenti simili:</p><div class="scroll"><table><thead><tr><th>Titolo</th><th>Strumento usato</th><th>Dal</th><th>Al</th></tr></thead><tbody>${R.proxies.map(x =>
        `<tr><td class="name"><b>${ctx.esc(x.asset)}</b></td><td>${ctx.esc(x.proxy)}</td><td>${ctx.fmtDate(x.from)}</td><td>${ctx.fmtDate(x.to)}</td></tr>`).join('')}</tbody></table></div>` : ''}`;
  }
  return {init, draw};
})();
