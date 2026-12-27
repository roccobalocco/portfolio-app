// "Esposizione": what is inside the funds
import {$, busy, confirmBtn, input, message, select, toast} from '../lib/dom';
import {amt, esc, eur, fmtDate, nf, num, pct} from '../lib/format';
import {api} from '../lib/api';
import {forms} from '../lib/forms';
import {label, t} from '../lib/lang';
import {narrow, plot} from '../lib/plot';
import {blocks, pie, top, type Part} from '../lib/shapes';
import {C, series} from '../lib/theme';
import type {Exposure, Holding, Overlap} from '../lib/types';
const DIMS = [['country', t('Paese')], ['region', t('Regione')], ['area', t('Area')], ['sector', t('Settore')], ['company', t('Società')], ['ops', t('Dove vendono')]];
const EXP_OPS = `<span class="tag exp" title="${esc(t('Stima: solo una parte delle società pubblica le vendite per paese'))}">${t('Sperimentale')}</span>`;
const METHOD: Record<string, string> = {real: t('Reale'), upload: t('Reale (caricato)'), index: t('Indice'), estimate: t('Stima da indice'), direct: t('Titolo diretto'), missing: t('Non disponibile'), none: t('Senza società')};
let EX: Exposure = {assets: [], countries: {}}, dim = 'country', exLimit = 200, exCos: {key: string; rows: Holding[]} = {key: '', rows: []};
export async function load(keepCompanies = false) {
  const v = EX.assets.length ? null : $('v-esposizione'); busy(v, true);
  try { EX = await api<Exposure>('/api/exposure'); if (!keepCompanies) exCos.key = ''; await renderExposure(); renderSources(); api<Overlap>('/api/exposure/overlap').then(renderOverlap).catch(e => { $('x-pairs-note').textContent = t('Errore: {0}', message(e)) }) }
  catch (e) { $('x-warn').innerHTML = `<div class="warn err">${esc(message(e))}</div>` } finally { busy(v, false) }
}
/** The list as a pie or blocks. The table is always written: hidden, it is ready for the next choice. Of the companies only the largest are drawn. */
function shapes(parts: Part[], companies = false) {
  const BIG = narrow() ? 12 : 30, box = $('x-shape'), list = $('x-table').parentElement!;
  forms('x-shape', companies ? ['tabella', 'mappa'] : ['tabella', 'torta', 'mappa'], f => {
    list.hidden = f !== 'tabella'; box.innerHTML = ''; if (!parts.length || !list.hidden) return;
    const some = companies ? parts.slice(0, BIG) : top(parts, BIG);
    box.innerHTML = f === 'torta' ? pie(parts) : (companies && parts.length > BIG ? `<p class="note">${t('Solo le {0} società più grandi: insieme sono il {1} del totale.', BIG, pct(some.reduce((s, x) => s + x.weight, 0), 1, false))}</p>` : '') + blocks(box, some, companies ? 2 : 1);
  });
}
const exFund = () => select('x-fund').value;
const exAssets = () => EX.assets.filter(a => exFund() ? String(a.id) === exFund() : input('x-bonds').checked || !a.bond);
async function renderExposure() {
  const keep = exFund();
  $('x-fund').innerHTML = `<option value="">${t('Tutto il portafoglio')}</option>` + EX.assets.map(a => `<option value="${a.id}">${esc(a.name)}</option>`).join('');
  select('x-fund').value = EX.assets.some(a => String(a.id) === keep) ? keep : '';
  $('x-bond-l').style.visibility = exFund() ? 'hidden' : '';
  $('x-dim').innerHTML = DIMS.map(([k, l]) => `<button data-d="${k}" aria-pressed="${k === dim}" class="${k === dim ? 'on' : ''}">${l}${k === 'ops' ? ' ' + EXP_OPS : ''}</button>`).join('');
  $('x-dim').querySelectorAll('button').forEach(b => b.onclick = () => { dim = b.dataset.d!; exLimit = 200; $('x-table').parentElement!.classList.remove('all'); renderExposure() });
  const list = exAssets(), total = list.reduce((s, a) => s + a.value, 0);
  const names = (l: typeof list) => l.map(a => esc(a.name)).join(', '), miss = list.filter(a => a.method === 'missing'), alone = list.filter(a => a.method === 'direct' && a.countries.ND), none = list.filter(a => a.method === 'none');
  $('x-warn').innerHTML = miss.length ? `<div class="warn">${t('Composizione non disponibile per: {0}. Conta come "Non classificato": carica il file dell\'emittente qui sotto.', names(miss))}</div>` : '';
  if (alone.length) $('x-warn').innerHTML += `<div class="warn">${t('Paese sconosciuto per: {0}. Conta come "Non classificato": se è un titolo singolo controlla l\'ISIN, se è un fondo scrivi "Fondo" o "ETF" nello strumento e carica la composizione.', names(alone))}</div>`;
  if (none.length) $('x-warn').innerHTML += `<p class="note">${t('{0}: materie prime, cripto e liquidità non hanno un Paese né società. Sono nella riga "Senza Paese" e contano nel totale.', names(none))}</p>`;
  const ops = dim === 'ops', byCountry = ops || dim === 'country';
  $('x-map').hidden = !byCountry; $('x-map-note').hidden = byCountry; $('x-ops').hidden = !ops; $('x-find-l').hidden = dim !== 'company';
  if (dim === 'company') return renderCompanies(total);
  $('x-more').hidden = true; delete $('x-table').dataset.total;
  const g: Record<string, {name: string; sub: string; v: number; by: Record<string, number>}> = {}, seat: Record<string, number> = {};
  if (ops) {
    list.forEach(a => Object.entries(a.countries).forEach(([k, w]) => seat[k] = (seat[k] || 0) + w * a.value));
    const co = list.filter(a => !a.bond && a.reported != null), v = co.reduce((s, a) => s + a.value, 0);
    $('x-ops-rep').textContent = v ? t('Il {0} viene dai bilanci delle società, il resto è stimato (obbligazioni escluse da questa percentuale).', pct(co.reduce((s, a) => s + a.value * (a.reported ?? 0), 0) / v, 0, false)) : '';
  }
  list.forEach(a => Object.entries(dim === 'sector' ? a.sectors : ops ? a.operations || {ND: 1} : a.countries).forEach(([k, w]) => {
    const c = EX.countries[k] || {name: k, region: k, area: k};
    const key = dim === 'sector' ? (a.bond ? 'Obbligazioni' : k) : byCountry ? k : c[dim as 'region' | 'area'];
    const x = g[key] ??= {name: label(byCountry ? c.name : key), sub: byCountry && c.region !== c.name ? label(c.region) : '', v: 0, by: {}};
    x.v += w * a.value; const s = a.symbol || a.name; x.by[s] = (x.by[s] || 0) + w * a.value;
  }));
  const rows = Object.entries(g).map(([key, x]) => ({key, ...x})).filter(x => x.v > 0).sort((a, b) => b.v - a.v);
  const max = rows[0]?.v || 1, bar = ops ? 'hide-sm' : '', title = DIMS.find(d => d[0] === dim)![1]!;
  $('x-title').textContent = t('{0}: {1} voci, {2}', title, rows.length, eur(total));
  $('x-table').innerHTML = `<thead><tr><th>${ops ? t('Paese') : title}</th><th class="${bar}" style="width:35%"><span class="hide-sm">${t('Peso')}</span></th><th class="num">%</th>${ops ? `<th class="num" title="${esc(t('Quota per sede legale'))}">${t('Sede')}</th>` : ''}<th class="num">€</th><th class="hide-sm">${t('Viene soprattutto da')}</th></tr></thead><tbody>` + rows.map(x =>
    `<tr><td class="name"><b>${esc(x.name)}</b>${x.sub ? `<small>${esc(x.sub)}</small>` : ''}</td><td class="${bar}"><div class="wbar" style="width:${(x.v / max * 100).toFixed(2)}%;height:12px"></div></td>
      <td class="num"><b>${pct(x.v / total, 2, false)}</b></td>${ops ? `<td class="num muted">${pct((seat[x.key] || 0) / total, 2, false)}</td>` : ''}<td class="num">${amt(x.v)}</td>
      <td class="small muted hide-sm">${Object.entries(x.by).sort((a, b) => b[1] - a[1]).slice(0, 3).map(([s, v]) => `${esc(s.replace('BIT:', ''))} ${pct(v / x.v, 0, false)}`).join(' · ')}</td></tr>`).join('') + '</tbody>';
  shapes(rows.map(x => ({label: x.name, value: x.v, weight: x.v / total})));
  if (byCountry) {
    const m = rows.filter(x => x.key !== 'ND' && x.key !== 'XX');
    plot('x-map', [{type: 'choropleth', locationmode: 'ISO-3', locations: m.map(x => x.key), z: m.map(x => x.v / total), text: m.map(x => `${x.name}<br>${pct(x.v / total, 2, false)} · ${eur(x.v)}`),
      hovertemplate: '%{text}<extra></extra>', colorscale: [[0, C.dmid], [1, series(0)]], zmin: 0, showscale: !narrow(), /* on a phone the scale takes the room of the map; the list below has the numbers */ marker: {line: {color: C.panel, width: 0.5}}, colorbar: {tickformat: '.0%', thickness: 10, len: 0.7, outlinewidth: 0}}],
      {margin: {l: 0, r: 0, t: 0, b: 0}, hovermode: 'closest', geo: {projection: {type: 'natural earth'}, bgcolor: 'rgba(0,0,0,0)', showframe: false, showcoastlines: false, showcountries: true, countrycolor: C.line, showland: true, landcolor: C.dmid, lataxis: {range: [-56, 80]}}});
  }
}
async function renderCompanies(total: number) {
  const q = new URLSearchParams({bonds: String(exFund() ? true : input('x-bonds').checked)}); if (exFund()) q.set('asset', exFund());
  if (exCos.key !== q.toString()) {
    $('x-title').textContent = t('Carico tutte le società…'); $('x-table').innerHTML = $('x-shape').innerHTML = '';
    const rows = await api<Holding[]>('/api/exposure/holdings?' + q); exCos = {key: q.toString(), rows};
    if (dim !== 'company') return;
  }
  const f = input('x-find').value.trim().toLowerCase();
  const name = (r: Holding) => label(EX.countries[r[2]]!.name);
  const rows = exCos.rows.map((r, i) => [i + 1, r] as const).filter(([, r]) => !f || (r[0] + ' ' + name(r) + ' ' + label(r[3]) + ' ' + r[1]).toLowerCase().includes(f));
  const s = rows.reduce((a, [, r]) => a + r[4], 0);
  $('x-title').textContent = f ? t('{0} società trovate, {1} del totale', nf(0).format(rows.length), pct(s / total, 2, false)) : t('{0} società, {1}', nf(0).format(rows.length), eur(total));
  $('x-table').dataset.total = String(rows.length);
  $('x-table').innerHTML = `<thead><tr><th class="num">#</th><th>${t('Società')}</th><th>${t('Paese')}</th><th class="hide-sm">${t('Settore')}</th><th class="num">%</th><th class="num">€</th><th class="hide-sm">${t('In')}</th></tr></thead><tbody>` + rows.slice(0, exLimit).map(([i, r]) =>
    `<tr><td class="num muted">${i}</td><td class="name"><b>${esc(r[0])}</b><small>${esc(r[1])}</small></td><td>${esc(name(r))}</td><td class="hide-sm">${esc(label(r[3]))}</td><td class="num"><b>${pct(r[4] / total, 3, false)}</b></td><td class="num">${amt(r[4])}</td><td class="small muted hide-sm">${esc(r[5].map(x => x.replace('BIT:', '')).join(', '))}</td></tr>`).join('') + '</tbody>';
  $('x-more').hidden = rows.length <= exLimit;
  shapes(rows.map(([, r]) => ({label: r[0], value: r[4], weight: r[4] / total})), true);
}
function renderPairs(o: Overlap) {
  const {pairs, same} = o, short = (i: number) => esc(o.labels[i]!.replace('BIT:', '')), twins = (i: number) => (same.find(g => g[0] === i) || []).slice(1), one = (i: number) => `<b title="${esc(o.names[i]!)}">${esc(o.names[i]!)}</b><small>${short(i)}</small>`, fund = (i: number) => one(i) + twins(i).map(j => `<small class="twin">${t('con il doppione {0}', short(j))}</small>`).join('');
  $('x-pairs').innerHTML = pairs.length ? `<thead><tr><th>${t('I due ETF')}</th><th class="num">${t('In comune')}</th><th title="${esc(t('Le più pesanti'))}">${t('Società comuni')}</th></tr></thead><tbody>${pairs.map(p =>
    `<tr><td class="name">${fund(p.a)}${fund(p.b)}</td><td class="num"><b>${pct(p.share, 0, false)}</b><br><small class="muted">${p.share >= 0.8 ? t('quasi uguali') : p.share >= 0.4 ? t('molto simili') : t('in parte')}</small></td><td class="small">${esc(p.top.join(', '))}</td></tr>`).join('')}</tbody>` : '';
  $('x-same').innerHTML = same.map(g => `<p>${t('<b>{0}</b> seguono lo stesso indice: qui contano come un solo ETF.', g.map(short).join(t(' e ')))}</p>`).join('');
  $('x-pairs-note').textContent = pairs.length ? t('Due ETF quasi uguali comprano le stesse società: tenerli entrambi aggiunge poca diversificazione. Va bene se è una scelta, per esempio per le commissioni.') : t('Nessuna coppia di ETF ha in comune almeno il 5%.');
}
function renderOverlap(o: Overlap) {
  renderPairs(o);
  if (o.labels.length < 2) { $('x-over').textContent = t('Servono almeno due ETF con la composizione disponibile.'); return }
  plot('x-over', [{type: 'heatmap', x: o.labels, y: o.labels, z: o.matrix.map((r, i) => r.map((v, j) => i === j ? null : v)), customdata: o.names.map(a => o.names.map(b => `${a}<br>${b}`)), zmin: 0, zmax: 1, xgap: 2, ygap: 2, hoverongaps: false,
    colorscale: [[0, C.dmid], [1, series(0)]], showscale: false, text: o.matrix.map((r, i) => r.map((v, j) => i === j ? '' : num(v * 100, 0))), texttemplate: '%{text}', textfont: {size: 11}, hovertemplate: '%{customdata}: %{z:.0%}<extra></extra>'}],
    {hovermode: 'closest', margin: {l: 90, r: 16, t: 8, b: 70}, xaxis: {type: 'category', tickangle: -45, gridcolor: 'rgba(0,0,0,0)'}, yaxis: {type: 'category', autorange: 'reversed', gridcolor: 'rgba(0,0,0,0)'}});
}
function renderSources() {
  $('x-src').innerHTML = `<thead><tr><th>${t('Titolo')}</th><th>${t('Composizione')}</th><th class="num">${t('Titoli dentro')}</th><th>${t('Aggiornata')}</th><th></th></tr></thead><tbody>` + EX.assets.map(a =>
    `<tr><td class="name"><b>${esc(a.name)}</b><small>${esc((a.symbol || '').replace('BIT:', ''))}</small></td><td><span class="tag">${METHOD[a.method]}</span> <span class="small muted">${esc(a.source)}</span></td>
      <td class="num">${['direct', 'missing', 'none'].includes(a.method) ? '–' : nf(0).format(a.count)}</td><td>${fmtDate(a.date)}</td>
      <td style="white-space:nowrap">${a.method === 'direct' ? '' : a.method === 'upload' ? `<button class="ghost danger" data-xdel="${a.id}">${t('Togli il file')}</button>` : `<label class="btn up">${t('Carica file')}<input type="file" accept=".csv,.xlsx,.xls" data-xup="${a.id}"></label>`}</td></tr>`).join('') + '</tbody>';
  $('x-src').querySelectorAll<HTMLInputElement>('[data-xup]').forEach(i => i.onchange = async () => {
    const f = new FormData(); f.append('file', i.files![0]!);
    try { const r = await api<{count: number}>(`/api/assets/${i.dataset.xup}/composition`, {method: 'POST', body: f}); toast(t('Composizione caricata: {0} titoli', r.count)); load() } catch (e) { toast(t('Errore: {0}', message(e))); i.value = '' }
  });
  $('x-src').querySelectorAll<HTMLElement>('[data-xdel]').forEach(b => b.onclick = () => confirmBtn(b, async () => { await api(`/api/assets/${b.dataset.xdel}/composition`, {method: 'DELETE'}); load() }));
}

export function init() {
  $('x-fund').onchange = $('x-bonds').onchange = () => { exLimit = 200; renderExposure() };
  $('x-find').oninput = () => { exLimit = 200; renderExposure() };
  $('x-more').onclick = () => { exLimit += 200; renderExposure() };
}
