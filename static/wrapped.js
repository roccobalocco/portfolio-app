// "Il mio anno in portafoglio": a story of cards to look at, save or share as pictures. app.js imports this file when it is opened.
// What is on screen is the picture itself: one 1080x1920 canvas, scaled down. Everything is drawn here, nothing is uploaded.
const W = 1080, H = 1920, M = 84, INK = '#101418', INDEX = {symbol: 'IWDA.AS', name: 'MSCI World'};
const SOLID = 1, SOFT = .62, FAINT = .28; // the three strengths of the strip in "Riepilogo"
const SHORT = 30; // days: under this the app calls the history "ancora corto"
const PERIODS = {anno: 'Quest\'anno', '12-mesi': 'Ultimi 12 mesi', inizio: 'Dall\'inizio dello storico'};
const MONTHS = ['gennaio', 'febbraio', 'marzo', 'aprile', 'maggio', 'giugno', 'luglio', 'agosto', 'settembre', 'ottobre', 'novembre', 'dicembre'];

const nf = d => new Intl.NumberFormat('it-IT', {minimumFractionDigits: d, maximumFractionDigits: d, useGrouping: 'always'});
const num = (x, d = 0) => { const s = nf(d).format(Math.abs(x)); return (x < 0 && /[1-9]/.test(s) ? '−' : '') + s };
const pct = (x, d = 1) => { const s = num(x * 100, d); return (x > 0 && /[1-9]/.test(s) ? '+' : '') + s + '%' };
// ETFs are bought in whole pieces at public prices: exact weights, or blocks drawn in exact proportion, could give the amounts away
const coarse = x => x < .005 ? .004 : Math.round(x * 100) / 100;
const share = x => x < .005 ? '<1%' : num(x * 100) + '%';
const eur = x => num(x, UI.p.dec) + ' €';
const count = (n, one, many) => `${num(n)}\u00a0${n === 1 ? one : many}`;
const day = s => `${+s.slice(8, 10)}${s.slice(8, 10) === '01' ? '°' : ''} ${MONTHS[+s.slice(5, 7) - 1]} ${s.slice(0, 4)}`;
const upper = s => s[0].toUpperCase() + s.slice(1);
const iso = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const span = (from, to) => { // every month touched, as AAAA-MM
  const out = []; let [y, m] = from.split('-').map(Number);
  for (; ;) { const k = `${y}-${String(m).padStart(2, '0')}`; if (k > to.slice(0, 7)) return out; out.push(k); if (++m > 12) { m = 1; y++ } }
};

// ====================================================================== drawing
const sample = () => data?.pf.demo ? 'Portafoglio di esempio, non risultati reali. ' : ''; // on every picture: it must not pass for somebody's money
function pen(g, tone, grow) {
  const slab = getComputedStyle(document.documentElement).getPropertyValue('--slab').trim();
  const [bg, fg] = tone === 'ink' ? [INK, slab] : [slab, INK];
  g.globalAlpha = 1; g.fillStyle = bg; g.fillRect(0, 0, W, H); g.textBaseline = 'alphabetic';
  const font = (size, weight) => { g.font = `${weight} ${size}px Manrope, system-ui, sans-serif`; if ('letterSpacing' in g) g.letterSpacing = size > 60 ? `${-size * .03}px` : '0px' };
  const width = (s, size, weight = 800) => { font(size, weight); return g.measureText(s).width };
  function text(s, x, y, size, {weight = 800, align = 'left', on = false} = {}) {
    font(size, weight); g.fillStyle = on ? bg : fg; g.textAlign = align; g.fillText(s, x, y);
  }
  const fit = (s, size, max, weight = 800) => Math.min(size, size * max / width(s, size, weight));
  function cut(s, size, max, weight) { while (s.length > 1 && width(s + '…', size, weight) > max) s = s.slice(0, -1).trimEnd(); return s + '…' }
  function wrap(s, size, max, rows = 9, weight = 800) {
    const out = [];
    for (const w of s.split(/ +/)) {
      const last = out[out.length - 1], both = last && last + ' ' + w;
      if (both && width(both, size, weight) <= max) out[out.length - 1] = both; else out.push(w);
    }
    const kept = out.slice(0, rows).map(l => width(l, size, weight) > max ? cut(l, size, max, weight) : l);
    if (out.length > rows) kept[rows - 1] = cut(kept[rows - 1].replace(/…$/, ''), size, max, weight);
    return kept;
  }
  function para(s, y, size, {rows, weight = 800, max = W - 2 * M, lead = 1.08} = {}) { // y = top; gives back the bottom
    wrap(s, size, max, rows, weight).forEach((l, i) => text(l, M, y + size * .8 + i * size * lead, size, {weight}));
    return y + (wrap(s, size, max, rows, weight).length - 1) * size * lead + size;
  }
  function block(x, y, w, h, alpha = SOLID, radii = 8) {
    if (w <= 0 || h <= 0) return;
    g.globalAlpha = alpha; g.fillStyle = fg; g.beginPath(); g.roundRect(x, y, w, h, radii); g.fill(); g.globalAlpha = 1;
  }
  function note(s) { // small print, from the bottom up; gives back the space left above
    const l = wrap(sample() + s, 34, W - 2 * M, 9, 600);
    l.forEach((t, i) => text(t, M, H - M - (l.length - 1 - i) * 46, 34, {weight: 600}));
    return H - M - (l.length - 1) * 46 - 34 - 56;
  }
  // columns above and below a zero line, from edge to edge; gives back the end of each one
  function columns(values, top, bottom, {alpha = () => SOLID, x0 = 0, x1 = W, gap = 6} = {}) {
    values = values.map(v => Math.round(v * 1000) / 1000); // as precise as the numbers written
    const hi = Math.max(0, ...values), lo = Math.min(0, ...values), k = (bottom - top) / (hi - lo || 1), zero = top + hi * k, w = (x1 - x0 + gap) / values.length;
    g.fillStyle = fg; g.fillRect(x0, zero - 2, x1 - x0, 4);
    return values.map((v, i) => {
      const h = Math.abs(v) * k * grow, x = x0 + i * w, r = Math.min(14, (w - gap) / 3);
      v >= 0 ? block(x, zero - h, w - gap, h, alpha(i), [r, r, 0, 0]) : block(x, zero, w - gap, h, alpha(i), [0, 0, r, r]);
      return {x: x + (w - gap) / 2, w: w - gap, y: v >= 0 ? zero - Math.abs(v) * k : zero + Math.abs(v) * k, zero};
    });
  }
  return {text, width, fit, para, block, note, columns, grow};
}
const ends = (i, n, out = 40, inn = 8) => [i ? inn : out, i ? inn : out, i === n - 1 ? out : inn, i === n - 1 ? out : inn];

// ====================================================================== cards: {id, tone, say, draw}. `say` is what a screen reader hears
function build(d, period, {money, names}) {
  const {perf: r, pf, ex, companies, txs} = d, k = r.kpi, S = r.series, from = r.start, to = r.end, cards = [], skipped = [], sum = [];
  const when = `Dal ${day(from)} al ${day(to)}.`, open = pf.positions.filter(p => p.qty > 0);
  const started = r.first_date > d.asked; // the history is shorter than the chosen period
  const title = period === 'anno' ? `Il mio ${to.slice(0, 4)} in portafoglio` : period === 'inizio' || started ? `Il mio portafoglio dal ${day(from)}` : 'I miei ultimi 12 mesi in portafoglio';
  const add = (id, say, draw, tone) => cards.push({id, say, draw, tone});

  // ---- cover: the strip of "Riepilogo", standing
  const big = pf.allocation.region.filter(x => x.weight >= .07 && x.label !== 'n/d'), left = 1 - big.reduce((a, x) => a + x.weight, 0);
  const regions = open.length ? [...big.map(x => [x.label, x.weight]), ...(left > .0005 ? [[big.length ? 'Altro' : 'Senza regione', left]] : [])].map(([n, w]) => [n, coarse(w)]) : [], whole = regions.reduce((a, x) => a + x[1], 0);
  add('copertina', `${title}. ${when} ${regions.length ? `I pesi di oggi: ${regions.map(x => `${x[0]} ${share(x[1])}`).join(', ')}.` : ''}`, p => {
    const top = p.para(title, 130, 126, {lead: 1.02}) + 70, bottom = p.note(when + (regions.length ? ' I blocchi sono i pesi di oggi, per regione.' : '')), room = bottom - top - 10 * (regions.length - 1);
    let y = top;
    regions.forEach(([name, w], i) => {
      const h = room * w / whole, s = Math.min(100, Math.max(30, h * .42)); p.block(M, y, (W - 2 * M) * p.grow, h, SOLID, ends(i, regions.length));
      if (p.grow === 1) {
        const v = share(w), vw = p.width(v, s); p.text(v, W - M - 36, y + h / 2 + s * .35, s, {on: true, align: 'right'});
        const f = Math.max(30, p.fit(name, s, W - 2 * M - vw - 110)); p.text(name, M + 36, y + h / 2 + f * .35, f, {on: true});
      }
      y += h + 10;
    });
    if (!regions.length) p.block(M, top, W - 2 * M, bottom - top, SOLID, 40);
  });

  const old = (new Date(S.dates[S.dates.length - 1]) - new Date(S.dates[0])) / 864e5 >= SHORT;
  const unpriced = open.some(p => p.price_source === 'yahoo' ? !p.quote_time : p.price_source === 'manual' && !p.quote_time && p.manual_price == null); // valued at cost: the return would be false
  const solid = old && !unpriced && k.twr != null;
  if (!solid) skipped.push(unpriced ? 'rendimenti: manca il prezzo di almeno un titolo' : 'rendimenti: servono almeno 30 giorni di storico');

  if (solid) {
    // ---- return
    const lead = `Il mio portafoglio ${k.twr < 0 ? 'è in perdita' : 'ha reso'}`, twr = pct(k.twr);
    const more = [k.annualized != null ? `In media ${pct(k.annualized)} l'anno` : '', money ? `${k.gain < 0 ? 'Perdita' : 'Guadagno'}: ${eur(Math.abs(k.gain))}` : ''].filter(Boolean);
    const n = Math.min(45, S.twr.length), path = Array.from({length: n}, (_, i) => S.twr[Math.round((i + 1) * S.twr.length / n) - 1]);
    const how = 'Rendimento ponderato nel tempo (TWR): non dipende da quanto ho versato né da quando.';
    add('rendimento', `${lead}: ${twr}. ${more.map(x => x + '. ').join('')}${when} ${how}`, p => {
      p.text(lead, M, 190, p.fit(lead, 76, W - 2 * M, 700), {weight: 700});
      const s = p.fit(twr, 380, W - 2 * M); p.text(twr, M - s * .03, 240 + s * .76, s);
      let y = 240 + s * .76 + (more.length ? 84 : 40); // clear of the comma
      more.forEach(x => { y = p.para(x, y, 56, {weight: 700}) + 14 });
      p.columns(path, y + 70, p.note(`${when} Le colonne sono il rendimento accumulato fino a quel momento. ${how}`));
    });
    sum.push([k.twr < 0 ? 'Perdita' : 'Rendimento', twr]);

    // ---- against the index
    const b = r.benchmark?.values, ib = b && b[0] != null ? b[b.length - 1] : null;
    if (ib == null) skipped.push('confronto con l\'indice: prezzi dell\'indice non disponibili');
    else {
      const gap = Math.round(k.twr * 1000) - Math.round(ib * 1000), head = gap ? `Ho fatto ${gap > 0 ? 'meglio' : 'peggio'} delle azioni mondiali` : 'Ho fatto come le azioni mondiali';
      const diff = gap ? `${num(Math.abs(gap) / 10, 1)} punti percentuali in ${gap > 0 ? 'più' : 'meno'}` : 'Nessuna differenza', vals = [k.twr, ib], tags = ['Io', INDEX.name];
      const fine = `Indice ${INDEX.name}, misurato con l'ETF IWDA in euro. È solo azionario: un portafoglio con obbligazioni ha un rischio diverso.`;
      add('indice', `${head}. Io ${twr}, ${INDEX.name} ${pct(ib)}: ${diff.toLowerCase()}. ${when} ${fine}`, p => {
        const y = p.para(diff, p.para(head, 130, 112) + 36, 60, {weight: 600}), bottom = p.note(`${when} ${fine}`);
        const some = f => vals.some(f), top = y + 60 + (some(v => v >= 0) ? 130 : 0) + (vals.every(v => v < 0) ? 90 : 0);
        p.columns(vals, top, bottom - (some(v => v < 0) ? 130 : 0) - (vals.every(v => v >= 0) ? 80 : 0), {x0: M, x1: W - M, gap: 24, alpha: i => i ? SOFT : SOLID}).forEach((c, i) => {
          const up = vals[i] >= 0, x = c.x - c.w / 2; p.text(pct(vals[i]), x, up ? c.y - 34 : c.y + 104, 100); p.text(tags[i], x, up ? c.zero + 62 : c.zero - 28, 48, {weight: 700});
        });
      }, 'ink');
      sum.push([INDEX.name, pct(ib)]);
    }

    // ---- months: only the whole ones
    const months = r.monthly.filter(m => m.return != null && (m.month > from.slice(0, 7) || m.month === from.slice(0, 7) && +from.slice(8) <= 3) && m.month < to.slice(0, 7));
    if (months.length < 3) skipped.push('mese migliore e peggiore: servono almeno 3 mesi interi');
    else {
      const v = months.map(m => m.return), hi = v.indexOf(Math.max(...v)), lo = v.indexOf(Math.min(...v)), long = months[0].month.slice(0, 4) !== to.slice(0, 4);
      const name = i => MONTHS[+months[i].month.slice(5) - 1] + (long ? ' ' + months[i].month.slice(0, 4) : ''), head = `${upper(name(hi))} il mese migliore, ${name(lo)} il peggiore`;
      const drop = `Discesa massima: ${pct(k.max_drawdown)}`, fine = 'Solo mesi interi. Discesa massima: dal punto più alto al più basso raggiunto dopo, contando tutti i giorni.';
      add('mesi', `${head}: ${pct(v[hi])} e ${pct(v[lo])}. ${drop}. ${when} ${fine}`, p => {
        let y = p.para(head, 130, 112) + 100; const bottom = p.note(`${when} ${fine}`), few = months.length <= 13;
        [[upper(name(hi)), v[hi]], [upper(name(lo)), v[lo]], ['Discesa massima', k.max_drawdown]].forEach(([l, x]) => { p.text(l, M, y, 52, {weight: 600}); p.text(pct(x), W - M, y, 68, {align: 'right'}); y += 84 });
        const c = p.columns(v, y, bottom - (few ? 70 : 0), {alpha: i => i === hi || i === lo ? SOLID : SOFT, gap: few ? 8 : 3, x0: few ? 24 : 0, x1: few ? W - 24 : W});
        if (few) c.forEach((x, i) => p.text(MONTHS[+months[i].month.slice(5) - 1].slice(0, 3), x.x, bottom, 34, {weight: 700, align: 'center'}));
      });
      sum.push(['Mese migliore', pct(v[hi]), upper(name(hi))], ['Mese peggiore', pct(v[lo]), upper(name(lo))]);
    }
    if (k.max_drawdown != null) sum.push(['Discesa massima', pct(k.max_drawdown)]);

    // ---- holdings
    const held = r.per_asset.filter(a => a.return != null).sort((a, b) => b.return - a.return);
    if (held.length < 2) skipped.push('titolo migliore e peggiore: servono almeno due titoli');
    else {
      const won = held.filter(a => a.return > 0).length, head = `${won ? count(won, 'titolo', 'titoli') : 'Nessun titolo'} su ${num(held.length)} in guadagno`, best = held[0], worst = held[held.length - 1];
      const fine = 'Rendimento di ogni titolo nel tempo in cui l\'ho avuto nel periodo, rispetto al capitale che vi era investito. Compresi quelli venduti.';
      const label = (a, w) => names ? `Il ${w}: ${a.name}` : `Il ${w}`;
      add('titoli', `${head}. ${label(best, 'migliore')}, ${pct(best.return)}. ${label(worst, 'peggiore')}, ${pct(worst.return)}. ${when} ${fine}`, p => {
        const y = p.para(head, 130, 112) + 56, bottom = p.note(`${when} ${fine}`);
        const one = (a, w, y0) => { p.text(`Il ${w}`, M, y0 + 38, 46, {weight: 600}); p.text(pct(a.return), M - 4, y0 + 160, 132); return names ? p.para(a.name, y0 + 192, 54, {weight: 700, rows: 2}) : y0 + 180 };
        const a = one(best, 'migliore', y), size = names ? 192 + 54 * 2.08 : 180; one(worst, 'peggiore', bottom - size);
        p.columns(held.map(x => x.return), a + 60, bottom - size - 60, {alpha: i => i && i < held.length - 1 ? SOFT : SOLID, gap: held.length > 40 ? 3 : 8});
      });
      sum.push(['Titolo migliore', pct(best.return), names && best.name], ['Titolo peggiore', pct(worst.return), names && worst.name]);
    }
  }

  // ---- steadiness: opening balances and adjustments are not purchases made in the period
  if (txs) {
    const mine = txs.filter(t => t.date >= from && t.date <= to), buys = mine.filter(t => t.kind === 'BUY' && !t.source), paid = mine.filter(t => t.kind === 'DIV');
    const main = buys.length ? buys : paid, on = new Set(main.map(t => t.date.slice(0, 7)));
    if (!main.length) skipped.push('acquisti e incassi: nessuno nel periodo');
    else {
      const got = count(paid.length, 'incasso di dividendi o cedole', 'incassi di dividendi e cedole');
      const head = buys.length ? `Ho comprato in ${count(on.size, 'mese', 'mesi diversi')}` : `Ho ricevuto ${got}`;
      const more = [buys.length ? count(buys.length, 'acquisto', 'acquisti') + (paid.length ? ` e ${got}` : '') : 'Nessun acquisto nel periodo',
        ...(money ? [`Versato netto: ${eur(k.flows)}`, ...(paid.length ? [`Incassato: ${eur(paid.reduce((a, t) => a + t.price - t.fees, 0))}`] : [])] : [])];
      const fine = `Blocco pieno: mese con almeno un ${buys.length ? 'acquisto' : 'incasso'}.`;
      add('costanza', `${head}. ${more.join('. ')}. ${when}`, p => {
        let y = p.para(head, 130, 112) + 36; more.forEach(x => { y = p.para(x, y, 52, {weight: 600}) + 12 }); y += 60;
        const bottom = p.note(`${when} ${fine}`), all = span(from, to), years = [...new Set(all.map(m => m.slice(0, 4)))], few = all.length <= 13;
        const cols = few ? Math.min(3, all.length) : 12, rows = few ? Math.ceil(all.length / cols) : years.length, x0 = few ? M : M + 120, w = (W - M - x0 + 10) / cols, h = Math.min(few ? 320 : 150, (bottom - y + 10) / rows);
        all.forEach((m, i) => {
          const c = few ? i % cols : +m.slice(5) - 1, q = few ? Math.floor(i / cols) : years.indexOf(m.slice(0, 4)), hit = on.has(m), x = x0 + c * w, z = y + q * h;
          p.block(x, z, w - 10, h - 10, hit ? FAINT + (SOLID - FAINT) * p.grow : FAINT, few ? 16 : 8);
          if (few) p.text(MONTHS[+m.slice(5) - 1].slice(0, 3), x + 24, z + h - 36, 46, {weight: 700, on: hit && p.grow > .5});
        });
        if (!few) years.forEach((v, i) => p.text(v, M, y + i * h + (h - 10) / 2 + 14, 40, {weight: 700}));
      });
      if (buys.length) sum.push(['Mesi con acquisti', num(on.size)]);
      if (paid.length) sum.push(['Dividendi e cedole', num(paid.length)]);
    }
  } else skipped.push('acquisti e incassi: dati non disponibili adesso');

  // ---- countries and companies, as they are today
  const total = ex ? ex.assets.reduce((a, x) => a + x.value, 0) : 0, by = {};
  if (total) ex.assets.forEach(a => Object.entries(a.countries).forEach(([c, w]) => by[c] = (by[c] || 0) + w * a.value / total));
  const unknown = by.ND || 0, lands = Object.entries(by).filter(([c, w]) => c !== 'ND' && w > 0).sort((a, b) => b[1] - a[1]);
  if (!lands.length || unknown > .5) skipped.push(ex ? 'paesi e società: la composizione è nota per meno di metà del portafoglio' : 'paesi e società: dati non disponibili adesso');
  else {
    const blank = new Set(ex.assets.filter(a => a.method === 'missing').map(a => a.name)), firms = (companies || []).filter(c => !blank.has(c[0])), stock = (companies || []).reduce((a, c) => a + c[4], 0);
    const head = (firms.length ? `Dentro ci ${firms.length === 1 ? 'è' : 'sono'} ${count(firms.length, 'società', 'società')} e ` : 'Dentro ci ' + (lands.length === 1 ? 'è ' : 'sono ')) + count(lands.length, 'paese', 'paesi');
    const top = names && firms.length > 1 ? `La più grande: ${firms[0][0]}, ${share(firms[0][4] / stock)} delle azioni` : '';
    const first = lands.length > 8 ? lands.slice(0, 7) : lands, rest = lands.slice(first.length), rows = [...first.map(([c, w]) => [ex.countries[c].name, w]), ...(rest.length ? [[`altri ${rest.length} paesi`, rest.reduce((a, x) => a + x[1], 0)]] : [])].map(([n, w]) => [n, coarse(w)]);
    const fine = `Composizione di oggi, per sede legale; obbligazioni comprese nei paesi.${ex.assets.some(a => ['index', 'estimate'].includes(a.method)) ? ' Alcuni ETF sono stimati dall\'indice.' : ''}${unknown >= .005 ? ` Non classificato: ${share(unknown)}.` : ''}`;
    add('mondo', `${head}. ${rows.map(x => `${x[0]} ${share(x[1])}`).join(', ')}. ${top && top + '. '}${fine}`, p => {
      let y = p.para(head, 130, 112) + (top ? 36 : 0); if (top) y = p.para(top, y, 52, {weight: 600, rows: 3}); y += 64;
      const bottom = p.note(fine), h = Math.min(170, (bottom - y + 10) / rows.length), most = Math.max(...rows.map(x => x[1])), s = Math.min(56, h * .42);
      rows.forEach(([name, w], i) => {
        const z = y + i * h, l = (W - M) * w / most * p.grow, tag = `${name} ${share(w)}`, inside = p.width(tag, s) + M + 30 < l; p.block(0, z, l, h - 10, SOLID, [0, 14, 14, 0]);
        if (p.grow === 1) p.text(tag, inside ? M : Math.max(M, l + 24), z + (h - 10) / 2 + s * .35, s, {on: inside});
      });
    });
    sum.push(['Paesi', num(lands.length)]); if (firms.length) sum.push(['Società', num(firms.length)]);
  }

  // ---- everything in one card
  const content = cards.length - 1;
  add('riepilogo', `${title}, in breve. ${sum.map(([l, v, sub]) => `${l}${sub ? ` (${sub})` : ''}: ${v}`).join('. ')}. ${when}`, p => {
    let y = p.para(title, 130, 96) + 50, x = M;
    regions.forEach(([, w], i) => { const l = (W - 2 * M - 8 * (regions.length - 1)) * w / whole; p.block(x, y, l * p.grow, 110, SOLID, [i ? 8 : 28, i === regions.length - 1 ? 28 : 8, i === regions.length - 1 ? 28 : 8, i ? 8 : 28]); x += l + 8 });
    if (regions.length) y += 160;
    const h = Math.min(150, (p.note(`${when} Rendimento ponderato nel tempo (TWR).${regions.length ? ' La striscia sono i pesi di oggi per regione.' : ''}`) - y) / sum.length);
    sum.forEach(([l, v, sub], i) => {
      const mid = y + i * h + h / 2, s = Math.min(76, h * .62); p.text(v, W - M, mid + s * .35, s, {align: 'right'}); const room = W - 2 * M - p.width(v, s) - 40;
      p.text(l, M, mid + (sub ? -4 : 16), 46, {weight: 700}); if (sub) p.para(sub, mid + 10, 32, {weight: 500, rows: 1, max: room});
    });
  }, 'ink');
  return {cards: content ? cards : [], skipped};
}

// ====================================================================== window
let dlg, api, toast, data = null, cards = [], at = 0, period = 'anno', frame = 0, run = 0;
const q = s => dlg.querySelector(s), calm = matchMedia('(prefers-reduced-motion: reduce)');
function paint(canvas, card, grow = 1) { card.draw(pen(canvas.getContext('2d'), card.tone, grow)) }
function show(i, animate = true) {
  at = Math.max(0, Math.min(cards.length - 1, i)); const c = cards[at], canvas = q('canvas'), t0 = performance.now(); cancelAnimationFrame(frame);
  dlg.dataset.card = c.id;
  q('.wr-text').textContent = `Scheda ${at + 1} di ${cards.length}. ${sample()}${c.say}`;
  q('.wr-bars').innerHTML = cards.map((_, n) => `<i class="${n < at ? 'done' : n === at ? 'now' : ''}"><b></b></i>`).join('');
  q('.wr-prev').setAttribute('aria-disabled', !at); q('.wr-next').setAttribute('aria-disabled', at === cards.length - 1); // not `disabled`: the focus would be lost
  if (!animate || calm.matches) return paint(canvas, c);
  const step = now => { const t = Math.min(1, Math.max(0, (now - t0) / 700)); paint(canvas, c, 1 - (1 - t) ** 3); if (t < 1) frame = requestAnimationFrame(step) };
  step(t0);
}
const go = i => { if (cards[i]) show(i) };
function play(on) { dlg.classList.toggle('paused', !on); const b = q('.wr-play'); b.textContent = on ? 'Pausa' : 'Riprendi'; b.setAttribute('aria-label', on ? 'Ferma l\'avanzamento automatico' : 'Riprendi l\'avanzamento automatico') }
function message(html) { q('.wr-msg').innerHTML = html; q('.wr-msg').hidden = !html; dlg.classList.toggle('empty', !!html); if (html) dlg.dataset.card = '' }

async function redraw(keep) { // same data, other choices
  const mine = run, id = keep && cards[at]?.id, made = build(data, period, {money: !q('[name=money]').checked, names: !q('[name=names]').checked});
  await Promise.race([Promise.all([600, 700, 800].map(w => document.fonts.load(`${w} 80px Manrope`, JSON.stringify(made.cards.map(c => c.say)) + '€%+−…°')))
    .catch(() => {}), new Promise(ok => setTimeout(ok, 3000))]); // offline the system font is used
  if (mine !== run) return;
  cards = made.cards;
  q('.wr-skip').textContent = made.skipped.length ? `Schede saltate. ${made.skipped.map(upper).join('. ')}.` : '';
  if (!cards.length) return message('<h2>Troppo poco da raccontare</h2><p>In questo periodo non ci sono abbastanza dati. Scegli un altro periodo o aggiungi i movimenti che mancano.</p>');
  message(''); if (!dlg.contains(document.activeElement) || document.activeElement === dlg || document.activeElement === q('.wr-close')) q('.wr-next').focus(); // the keys work at once
  show(Math.max(0, cards.findIndex(c => c.id === id)), !keep);
}
async function load() {
  const mine = ++run, now = new Date(), asked = period === 'anno' ? `${now.getFullYear()}-01-01` : period === 'inizio' ? '' : iso(new Date(now.getFullYear() - 1, now.getMonth(), now.getDate()));
  message('<p role="status">Preparo le schede…</p>');
  try {
    const maybe = path => api(path).catch(() => null), old = data; // without these only their card is missing
    const [perf, pf, ex, companies, txs] = await Promise.all([api(`/api/performance?benchmark=${INDEX.symbol}${asked && '&start=' + asked}`),
      ...(old ? [old.pf, old.ex, old.companies, old.txs] : [api('/api/portfolio'), maybe('/api/exposure'), maybe('/api/exposure/holdings?bonds=false'), maybe('/api/transactions')])]);
    if (mine !== run) return;
    if (perf.empty) { cards = []; return message('<h2>Qui non c\'è ancora niente da raccontare</h2><p>Aggiungi titoli e movimenti, poi torna qui.</p><a class="btn" href="#movimenti">Vai a Titoli e movimenti</a>') }
    data = {perf, pf, ex, companies, txs, asked}; await redraw(false);
  } catch (e) { if (mine === run) { message('<h2>Schede non pronte</h2><p class="wr-err"></p><button class="wr-again">Riprova</button>'); q('.wr-err').textContent = e.message; q('.wr-again').onclick = load } }
}

async function picture() { // the card on screen, finished even if it is still moving
  play(false); cancelAnimationFrame(frame); paint(q('canvas'), cards[at]);
  const blob = await new Promise(ok => q('canvas').toBlob(ok, 'image/png'));
  if (!blob) throw new Error('immagine non creata, riprova');
  return new File([blob], `portafoglio-${period}-${at + 1}-${cards[at].id}.png`, {type: 'image/png'});
}
async function save() {
  try {
    const f = await picture(), a = document.createElement('a'); a.href = URL.createObjectURL(f); a.download = f.name; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 10000); toast('Immagine salvata');
  } catch (e) { toast('Errore: ' + e.message) }
}
async function send() {
  try { await navigator.share({files: [await picture()]}) }
  catch (e) { if (e.name !== 'AbortError') toast('Condivisione non riuscita: usa "Salva immagine"') }
}
const canSend = () => { try { return !!navigator.canShare?.({files: [new File([''], 'x.png', {type: 'image/png'})]}) } catch { return false } };

function make() {
  dlg = document.createElement('dialog'); dlg.className = 'wr'; dlg.setAttribute('aria-label', 'Il mio anno in portafoglio');
  dlg.innerHTML = `<div class="wr-bars" aria-hidden="true"></div>
    <div class="wr-top"><button class="wr-play"></button><button class="wr-open" aria-expanded="false" aria-controls="wr-panel">Periodo e privacy</button><button class="wr-close">Chiudi</button></div>
    <div class="wr-stage"><canvas width="${W}" height="${H}" aria-hidden="true"></canvas><button class="wr-prev" aria-label="Scheda precedente"></button><button class="wr-next" aria-label="Scheda successiva"></button></div>
    <div class="wr-msg" hidden></div>
    <p class="sr wr-text" aria-live="polite"></p>
    <div class="wr-panel" id="wr-panel">
      <label>Periodo<select name="period">${Object.entries(PERIODS).map(([k, l]) => `<option value="${k}">${l}</option>`).join('')}</select></label>
      <label class="tick"><input type="checkbox" name="money"> Nascondi importi</label>
      <label class="tick"><input type="checkbox" name="names"> Nascondi i nomi dei titoli</label>
      <p class="note wr-eye">Gli importi sono nascosti in tutta l'app. Per metterli nelle schede, riaccendili prima con l'occhio in alto.</p>
      <p class="note">L'immagine che esce è quella che vedi. Nasce su questo dispositivo e l'app non la carica da nessuna parte.</p>
      <p class="note wr-skip"></p>
      <button class="wr-last">Vai al riepilogo</button>
    </div>
    <div class="wr-out"><button class="wr-save">Salva immagine</button><button class="wr-send primary">Condividi</button></div>`;
  document.body.append(dlg);
  const panel = on => { dlg.classList.toggle('opts-on', on); q('.wr-open').setAttribute('aria-expanded', on); if (on) play(false) };
  q('.wr-play').onclick = () => { if (dlg.classList.contains('paused') && at === cards.length - 1) show(0); play(dlg.classList.contains('paused')) };
  q('.wr-open').onclick = () => panel(!dlg.classList.contains('opts-on'));
  q('.wr-close').onclick = () => dlg.close();
  q('.wr-last').onclick = () => { panel(false); play(false); show(cards.length - 1) };
  q('.wr-save').onclick = save; q('.wr-send').onclick = send; q('.wr-send').hidden = !canSend(); q('.wr-save').classList.toggle('primary', !canSend());
  q('[name=period]').onchange = e => { period = e.target.value; play(false); load() };
  dlg.querySelectorAll('[type=checkbox]').forEach(x => x.onchange = () => { play(false); if (data) redraw(true) });
  q('.wr-bars').addEventListener('animationend', () => at < cards.length - 1 ? show(at + 1) : play(false));
  q('.wr-msg').addEventListener('click', e => e.target.closest('a') && dlg.close());
  // tap on the two sides, or swipe
  let x0 = 0, y0 = 0, swiped = false; const stage = q('.wr-stage');
  stage.addEventListener('pointerdown', e => { x0 = e.clientX; y0 = e.clientY; swiped = false; if (dlg.classList.contains('opts-on')) { panel(false); swiped = true } });
  stage.addEventListener('pointerup', e => { const dx = e.clientX - x0; if (!swiped && Math.abs(dx) > 40 && Math.abs(dx) > Math.abs(e.clientY - y0)) { swiped = true; go(at + (dx < 0 ? 1 : -1)) } });
  q('.wr-prev').onclick = q('.wr-next').onclick = e => { if (swiped && e.detail) return; go(at + (e.currentTarget === q('.wr-next') ? 1 : -1)) };
  dlg.addEventListener('keydown', e => {
    if (!cards.length || e.target.matches('select') || e.ctrlKey || e.metaKey || e.altKey) return;
    const to = {ArrowRight: at + 1, ArrowLeft: at - 1, Home: 0, End: cards.length - 1}[e.key];
    if (to != null) { e.preventDefault(); go(to) }
  });
  dlg.addEventListener('close', () => { run++; cancelAnimationFrame(frame); data = null; cards = []; q('canvas').width = W; q('.wr-text').textContent = ''; q('.wr-bars').innerHTML = '' }); // nothing of the portfolio stays behind
}

export async function open(tools) {
  ({api, toast} = tools);
  if (!dlg) {
    await new Promise((ok, no) => { const l = document.createElement('link'); l.rel = 'stylesheet'; l.href = '/static/wrapped.css'; l.onload = ok; l.onerror = () => { l.remove(); no(new Error('pagina non scaricata, riprova')) }; document.head.append(l) });
    if (!dlg) make();
  }
  if (dlg.open) return;
  const money = q('[name=money]'); money.checked = true; money.disabled = UI.p.hide; q('.wr-eye').hidden = !UI.p.hide; // amounts always start hidden
  dlg.classList.remove('opts-on'); q('.wr-open').setAttribute('aria-expanded', false); play(!calm.matches);
  dlg.showModal(); q('.wr-close').focus(); await load();
}
