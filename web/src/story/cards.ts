// The cards of the story: what each one says and how it is drawn
import {nf} from '../lib/format';
import {LANG, LOCALE, label, t} from '../lib/lang';
import {p} from '../lib/prefs';
import type {Exposure, Holding, Performance, Portfolio, Transaction} from '../lib/types';
import {FAINT, M, SOFT, SOLID, W, ends, type Pen, type Tone} from './pen';
export const INDEX = {symbol: 'IWDA.AS', name: 'MSCI World'};
export type Period = 'anno' | '12-mesi' | 'inizio';
/** Without the optional answers only their card is missing. */
export interface Data { perf: Performance; pf: Portfolio; ex: Exposure | null; companies: Holding[] | null; txs: Transaction[] | null; asked: string }
type Slice = [name: string, weight: number];
/** say: what a screen reader hears. */
export interface Card { id: string; say: string; draw: (pen: Pen) => void; tone: Tone }
const SHORT = 30; // days: under this the app calls the history "ancora corto"
const date = (s: string, o: Intl.DateTimeFormatOptions) => new Date(s).toLocaleDateString(LOCALE, {...o, timeZone: 'UTC'});
const MONTHS = Array.from({length: 12}, (_, i) => date(`2026-${String(i + 1).padStart(2, '0')}-01`, {month: 'long'}));

const PERCENT = LANG === 'de' || LANG === 'es' ? '\u00a0%' : '%'; // as in lib/format
const num = (x: number, d = 0) => { const s = nf(d).format(Math.abs(x)); return (x < 0 && /[1-9]/.test(s) ? '−' : '') + s };
const pct = (x: number, d = 1) => { const s = num(x * 100, d); return (x > 0 && /[1-9]/.test(s) ? '+' : '') + s + PERCENT };
// ETFs are bought in whole pieces at public prices: exact weights, or blocks drawn in exact proportion, could give the amounts away
const coarse = (x: number) => x < .005 ? .004 : Math.round(x * 100) / 100;
const share = (x: number) => x < .005 ? '<1' + PERCENT : num(x * 100) + PERCENT;
const eur = (x: number) => num(x, p.dec) + ' €';
const day = (s: string) => date(s, {dateStyle: 'long'}).replace(/^1 /, LANG === 'it' ? '1° ' : '1 ');
export const upper = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const span = (from: string, to: string) => { // every month touched, as AAAA-MM
  const out: string[] = []; let y = +from.slice(0, 4), m = +from.slice(5, 7);
  for (; ;) { const k = `${y}-${String(m).padStart(2, '0')}`; if (k > to.slice(0, 7)) return out; out.push(k); if (++m > 12) { m = 1; y++ } }
};

export function build(d: Data, period: Period, {money, names}: {money: boolean; names: boolean}): {cards: Card[]; skipped: string[]} {
  const {perf: r, pf, ex, companies, txs} = d, k = r.kpi, S = r.series, from = r.start, to = r.end, cards: Card[] = [], skipped: string[] = [], sum: [label: string, value: string, sub?: string | false][] = [];
  const when = t('Dal {0} al {1}.', day(from), day(to)), open = pf.positions.filter(p => p.qty > 0);
  const started = r.first_date > d.asked; // the history is shorter than the chosen period
  const title = period === 'anno' ? t('Il mio {0} in portafoglio', to.slice(0, 4)) : period === 'inizio' || started ? t('Il mio portafoglio dal {0}', day(from)) : t('I miei ultimi 12 mesi in portafoglio');
  const add = (id: string, say: string, draw: Card['draw'], tone?: Tone) => cards.push({id, say, draw, tone});

  // ---- cover: the strip of "Riepilogo", standing
  const big = pf.allocation.region.filter(x => x.weight >= .07 && x.label !== 'n/d'), left = 1 - big.reduce((a, x) => a + x.weight, 0);
  const regions = open.length ? [...big.map((x): Slice => [label(x.label), x.weight]), ...(left > .0005 ? [[big.length ? t('Altro') : t('Senza regione'), left] as Slice] : [])].map(([n, w]): Slice => [n, coarse(w)]) : [], whole = regions.reduce((a, x) => a + x[1], 0);
  add('copertina', `${title}. ${when} ${regions.length ? t('I pesi di oggi: {0}.', regions.map(x => `${x[0]} ${share(x[1])}`).join(', ')) : ''}`, p => {
    const top = p.para(title, 130, 126, {lead: 1.02}) + 70, bottom = p.note(when + (regions.length ? ' ' + t('I blocchi sono i pesi di oggi, per regione.') : '')), room = bottom - top - 10 * (regions.length - 1);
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

  const old = (Date.parse(S.dates[S.dates.length - 1] ?? '') - Date.parse(S.dates[0] ?? '')) / 864e5 >= SHORT;
  const unpriced = open.some(p => p.price_source === 'yahoo' ? !p.quote_time : p.price_source === 'manual' && !p.quote_time && p.manual_price == null); // valued at cost: the return would be false
  const gained = k.twr;
  if (!old || unpriced || gained == null) skipped.push(unpriced ? t('rendimenti: manca il prezzo di almeno un titolo') : t('rendimenti: servono almeno 30 giorni di storico'));

  else {
    // ---- return
    const gain = k.gain ?? 0, lead = gained < 0 ? t('Il mio portafoglio è in perdita') : t('Il mio portafoglio ha reso'), twr = pct(gained);
    const more = [k.annualized != null ? t('In media {0} l\'anno', pct(k.annualized)) : '', money ? gain < 0 ? t('Perdita: {0}', eur(-gain)) : t('Guadagno: {0}', eur(gain)) : ''].filter(Boolean);
    const n = Math.min(45, S.twr.length), path = Array.from({length: n}, (_, i) => S.twr[Math.round((i + 1) * S.twr.length / n) - 1] ?? 0);
    const how = t('Rendimento ponderato nel tempo (TWR): non dipende da quanto ho versato né da quando.');
    add('rendimento', `${lead}: ${twr}. ${more.map(x => x + '. ').join('')}${when} ${how}`, p => {
      p.text(lead, M, 190, p.fit(lead, 76, W - 2 * M, 700), {weight: 700});
      const s = p.fit(twr, 380, W - 2 * M); p.text(twr, M - s * .03, 240 + s * .76, s);
      let y = 240 + s * .76 + (more.length ? 84 : 40); // clear of the comma
      more.forEach(x => { y = p.para(x, y, 56, {weight: 700}) + 14 });
      p.columns(path, y + 70, p.note(`${when} ${t('Le colonne sono il rendimento accumulato fino a quel momento.')} ${how}`));
    });
    sum.push([gained < 0 ? t('Perdita') : t('Rendimento'), twr]);

    // ---- against the index
    const b = r.benchmark?.values, ib = b && b[0] != null ? b[b.length - 1] ?? null : null;
    if (ib == null) skipped.push(t('confronto con l\'indice: prezzi dell\'indice non disponibili'));
    else {
      const gap = Math.round(gained * 1000) - Math.round(ib * 1000), head = gap > 0 ? t('Ho fatto meglio delle azioni mondiali') : gap < 0 ? t('Ho fatto peggio delle azioni mondiali') : t('Ho fatto come le azioni mondiali');
      const points = num(Math.abs(gap) / 10, 1), diff = gap > 0 ? t('{0} punti percentuali in più', points) : gap < 0 ? t('{0} punti percentuali in meno', points) : t('Nessuna differenza'), vals: [number, number] = [gained, ib], tags = [t('Io'), INDEX.name];
      const fine = t('Indice {0}, misurato con l\'ETF IWDA in euro. È solo azionario: un portafoglio con obbligazioni ha un rischio diverso.', INDEX.name);
      add('indice', `${head}. ${t('Io {0}, {1} {2}: {3}.', twr, INDEX.name, pct(ib), diff.charAt(0).toLowerCase() + diff.slice(1))} ${when} ${fine}`, p => {
        const y = p.para(diff, p.para(head, 130, 112) + 36, 60, {weight: 600}), bottom = p.note(`${when} ${fine}`);
        const some = (f: (v: number) => boolean) => vals.some(f), top = y + 60 + (some(v => v >= 0) ? 130 : 0) + (vals.every(v => v < 0) ? 90 : 0);
        p.columns(vals, top, bottom - (some(v => v < 0) ? 130 : 0) - (vals.every(v => v >= 0) ? 80 : 0), {x0: M, x1: W - M, gap: 24, alpha: i => i ? SOFT : SOLID}).forEach((c, i) => {
          const v = vals[i]!, up = v >= 0, x = c.x - c.w / 2; p.text(pct(v), x, up ? c.y - 34 : c.y + 104, 100); p.text(tags[i]!, x, up ? c.zero + 62 : c.zero - 28, 48, {weight: 700});
        });
      }, 'ink');
      sum.push([INDEX.name, pct(ib)]);
    }

    // ---- months: only the whole ones
    const months = r.monthly.filter(m => m.return != null && (m.month > from.slice(0, 7) || m.month === from.slice(0, 7) && +from.slice(8) <= 3) && m.month < to.slice(0, 7));
    if (months.length < 3) skipped.push(t('mese migliore e peggiore: servono almeno 3 mesi interi'));
    else {
      const v = months.map(m => m.return ?? 0), best = Math.max(...v), worst = Math.min(...v), hi = v.indexOf(best), lo = v.indexOf(worst), fall = k.max_drawdown ?? 0, long = months[0]!.month.slice(0, 4) !== to.slice(0, 4);
      const name = (i: number) => MONTHS[+months[i]!.month.slice(5) - 1]! + (long ? ' ' + months[i]!.month.slice(0, 4) : ''), head = t('{0} il mese migliore, {1} il peggiore', upper(name(hi)), name(lo));
      const drop = t('Discesa massima: {0}', pct(fall)), fine = t('Solo mesi interi. Discesa massima: dal punto più alto al più basso raggiunto dopo, contando tutti i giorni.');
      add('mesi', `${t('{0}: {1} e {2}.', head, pct(best), pct(worst))} ${drop}. ${when} ${fine}`, p => {
        let y = p.para(head, 130, 112) + 100; const bottom = p.note(`${when} ${fine}`), few = months.length <= 13;
        ([[upper(name(hi)), best], [upper(name(lo)), worst], [t('Discesa massima'), fall]] as Slice[]).forEach(([l, x]) => { p.text(l, M, y, 52, {weight: 600}); p.text(pct(x), W - M, y, 68, {align: 'right'}); y += 84 });
        const c = p.columns(v, y, bottom - (few ? 70 : 0), {alpha: i => i === hi || i === lo ? SOLID : SOFT, gap: few ? 8 : 3, x0: few ? 24 : 0, x1: few ? W - 24 : W});
        if (few) c.forEach((x, i) => p.text(MONTHS[+months[i]!.month.slice(5) - 1]!.slice(0, 3), x.x, bottom, 34, {weight: 700, align: 'center'}));
      });
      sum.push([t('Mese migliore'), pct(best), upper(name(hi))], [t('Mese peggiore'), pct(worst), upper(name(lo))]);
    }
    if (k.max_drawdown != null) sum.push([t('Discesa massima'), pct(k.max_drawdown)]);

    // ---- holdings
    const held = r.per_asset.flatMap(a => a.return == null ? [] : [{name: a.name, return: a.return}]).sort((a, b) => b.return - a.return);
    if (held.length < 2) skipped.push(t('titolo migliore e peggiore: servono almeno due titoli'));
    else {
      const won = held.filter(a => a.return > 0).length, all = num(held.length), head = !won ? t('Nessun titolo su {0} in guadagno', all) : won === 1 ? t('{0}\u00a0titolo su {1} in guadagno', num(won), all) : t('{0}\u00a0titoli su {1} in guadagno', num(won), all), best = held[0]!, worst = held[held.length - 1]!;
      const fine = t('Rendimento di ogni titolo nel tempo in cui l\'ho avuto nel periodo, rispetto al capitale che vi era investito. Compresi quelli venduti.');
      const told = (a: typeof best, w: string) => names ? `${w}: ${a.name}` : w, top = t('Il migliore'), low = t('Il peggiore');
      add('titoli', `${head}. ${told(best, top)}, ${pct(best.return)}. ${told(worst, low)}, ${pct(worst.return)}. ${when} ${fine}`, p => {
        const y = p.para(head, 130, 112) + 56, bottom = p.note(`${when} ${fine}`);
        const one = (a: typeof best, w: string, y0: number) => { p.text(w, M, y0 + 38, 46, {weight: 600}); p.text(pct(a.return), M - 4, y0 + 160, 132); return names ? p.para(a.name, y0 + 192, 54, {weight: 700, rows: 2}) : y0 + 180 };
        const a = one(best, top, y), size = names ? 192 + 54 * 2.08 : 180; one(worst, low, bottom - size);
        p.columns(held.map(x => x.return), a + 60, bottom - size - 60, {alpha: i => i && i < held.length - 1 ? SOFT : SOLID, gap: held.length > 40 ? 3 : 8});
      });
      sum.push([t('Titolo migliore'), pct(best.return), names && best.name], [t('Titolo peggiore'), pct(worst.return), names && worst.name]);
    }
  }

  // ---- steadiness: opening balances and adjustments are not purchases made in the period
  if (txs) {
    const mine = txs.filter(t => t.date >= from && t.date <= to), buys = mine.filter(t => t.kind === 'BUY' && !t.source), paid = mine.filter(t => t.kind === 'DIV');
    const main = buys.length ? buys : paid, on = new Set(main.map(t => t.date.slice(0, 7)));
    if (!main.length) skipped.push(t('acquisti e incassi: nessuno nel periodo'));
    else {
      const b = num(buys.length), got = num(paid.length), one = paid.length === 1;
      const head = buys.length ? on.size === 1 ? t('Ho comprato in {0}\u00a0mese', num(on.size)) : t('Ho comprato in {0}\u00a0mesi diversi', num(on.size))
        : one ? t('Ho ricevuto {0}\u00a0incasso di dividendi o cedole', got) : t('Ho ricevuto {0}\u00a0incassi di dividendi e cedole', got);
      const done = !buys.length ? t('Nessun acquisto nel periodo')
        : buys.length === 1 ? !paid.length ? t('{0}\u00a0acquisto', b) : one ? t('{0}\u00a0acquisto e {1}\u00a0incasso di dividendi o cedole', b, got) : t('{0}\u00a0acquisto e {1}\u00a0incassi di dividendi e cedole', b, got)
        : !paid.length ? t('{0}\u00a0acquisti', b) : one ? t('{0}\u00a0acquisti e {1}\u00a0incasso di dividendi o cedole', b, got) : t('{0}\u00a0acquisti e {1}\u00a0incassi di dividendi e cedole', b, got);
      const more = [done, ...(money ? [t('Versato netto: {0}', eur(k.flows ?? 0)), ...(paid.length ? [t('Incassato: {0}', eur(paid.reduce((a, x) => a + x.price - x.fees, 0)))] : [])] : [])];
      const fine = buys.length ? t('Blocco pieno: mese con almeno un acquisto.') : t('Blocco pieno: mese con almeno un incasso.');
      add('costanza', `${head}. ${more.join('. ')}. ${when}`, p => {
        let y = p.para(head, 130, 112) + 36; more.forEach(x => { y = p.para(x, y, 52, {weight: 600}) + 12 }); y += 60;
        const bottom = p.note(`${when} ${fine}`), all = span(from, to), years = [...new Set(all.map(m => m.slice(0, 4)))], few = all.length <= 13;
        const cols = few ? Math.min(3, all.length) : 12, rows = few ? Math.ceil(all.length / cols) : years.length, x0 = few ? M : M + 120, w = (W - M - x0 + 10) / cols, h = Math.min(few ? 320 : 150, (bottom - y + 10) / rows);
        all.forEach((m, i) => {
          const c = few ? i % cols : +m.slice(5) - 1, q = few ? Math.floor(i / cols) : years.indexOf(m.slice(0, 4)), hit = on.has(m), x = x0 + c * w, z = y + q * h;
          p.block(x, z, w - 10, h - 10, hit ? FAINT + (SOLID - FAINT) * p.grow : FAINT, few ? 16 : 8);
          if (few) p.text(MONTHS[+m.slice(5) - 1]!.slice(0, 3), x + 24, z + h - 36, 46, {weight: 700, on: hit && p.grow > .5});
        });
        if (!few) years.forEach((v, i) => p.text(v, M, y + i * h + (h - 10) / 2 + 14, 40, {weight: 700}));
      });
      if (buys.length) sum.push([t('Mesi con acquisti'), num(on.size)]);
      if (paid.length) sum.push([t('Dividendi e cedole'), num(paid.length)]);
    }
  } else skipped.push(t('acquisti e incassi: dati non disponibili adesso'));

  // ---- countries and companies, as they are today
  const total = ex ? ex.assets.reduce((a, x) => a + x.value, 0) : 0, by: Record<string, number> = {};
  if (ex && total) ex.assets.forEach(a => Object.entries(a.countries).forEach(([c, w]) => by[c] = (by[c] || 0) + w * a.value / total));
  const unknown = by.ND || 0, nowhere = by.XX || 0, lands = Object.entries(by).filter(([c, w]) => c !== 'ND' && c !== 'XX' && w > 0).sort((a, b) => b[1] - a[1]);
  if (!ex || !lands.length || unknown + nowhere > .5) skipped.push(ex ? t('paesi e società: meno di metà del portafoglio ha un Paese conosciuto') : t('paesi e società: dati non disponibili adesso'));
  else {
    const blank = new Set(ex.assets.filter(a => ['missing', 'none'].includes(a.method)).map(a => a.name)), firms = (companies || []).filter(c => !blank.has(c[0])), stock = (companies || []).reduce((a, c) => a + c[4], 0);
    const n = num(firms.length), m = num(lands.length), single = lands.length === 1;
    const head = !firms.length ? single ? t('Dentro ci è {0}\u00a0paese', m) : t('Dentro ci sono {0}\u00a0paesi', m)
      : firms.length === 1 ? single ? t('Dentro ci è {0}\u00a0società e {1}\u00a0paese', n, m) : t('Dentro ci è {0}\u00a0società e {1}\u00a0paesi', n, m)
      : single ? t('Dentro ci sono {0}\u00a0società e {1}\u00a0paese', n, m) : t('Dentro ci sono {0}\u00a0società e {1}\u00a0paesi', n, m);
    const top = names && firms.length > 1 ? t('La più grande: {0}, {1} delle azioni', firms[0]![0], share(firms[0]![4] / stock)) : '';
    const first = lands.length > 8 ? lands.slice(0, 7) : lands, rest = lands.slice(first.length), rows = [...first.map(([c, w]): Slice => [label(ex.countries[c]!.name), w]), ...(rest.length ? [[t('altri {0} paesi', rest.length), rest.reduce((a, x) => a + x[1], 0)] as Slice] : [])].map(([n, w]): Slice => [n, coarse(w)]);
    const fine = `${t('Composizione di oggi, per sede legale; obbligazioni comprese nei paesi.')}${ex.assets.some(a => ['index', 'estimate'].includes(a.method)) ? ' ' + t('Alcuni ETF sono stimati dall\'indice.') : ''}${unknown >= .005 ? ' ' + t('Non classificato: {0}.', share(unknown)) : ''}${nowhere >= .005 ? ' ' + t('Senza Paese (materie prime, cripto, liquidità): {0}.', share(nowhere)) : ''}`;
    add('mondo', `${head}. ${rows.map(x => `${x[0]} ${share(x[1])}`).join(', ')}. ${top && top + '. '}${fine}`, p => {
      let y = p.para(head, 130, 112) + (top ? 36 : 0); if (top) y = p.para(top, y, 52, {weight: 600, rows: 3}); y += 64;
      const bottom = p.note(fine), h = Math.min(170, (bottom - y + 10) / rows.length), most = Math.max(...rows.map(x => x[1])), s = Math.min(56, h * .42);
      rows.forEach(([name, w], i) => {
        const z = y + i * h, l = (W - M) * w / most * p.grow, tag = `${name} ${share(w)}`, inside = p.width(tag, s) + M + 30 < l; p.block(0, z, l, h - 10, SOLID, [0, 14, 14, 0]);
        if (p.grow === 1) p.text(tag, inside ? M : Math.max(M, l + 24), z + (h - 10) / 2 + s * .35, s, {on: inside});
      });
    });
    sum.push([t('Paesi'), num(lands.length)]); if (firms.length) sum.push([t('Società'), num(firms.length)]);
  }

  // ---- everything in one card
  const content = cards.length - 1;
  add('riepilogo', `${t('{0}, in breve.', title)} ${sum.map(([l, v, sub]) => `${l}${sub ? ` (${sub})` : ''}: ${v}`).join('. ')}. ${when}`, p => {
    let y = p.para(title, 130, 96) + 50, x = M;
    regions.forEach(([, w], i) => { const l = (W - 2 * M - 8 * (regions.length - 1)) * w / whole; p.block(x, y, l * p.grow, 110, SOLID, [i ? 8 : 28, i === regions.length - 1 ? 28 : 8, i === regions.length - 1 ? 28 : 8, i ? 8 : 28]); x += l + 8 });
    if (regions.length) y += 160;
    const h = Math.min(150, (p.note(`${when} ${t('Rendimento ponderato nel tempo (TWR).')}${regions.length ? ' ' + t('La striscia sono i pesi di oggi per regione.') : ''}`) - y) / sum.length);
    sum.forEach(([l, v, sub], i) => {
      const mid = y + i * h + h / 2, s = Math.min(76, h * .62); p.text(v, W - M, mid + s * .35, s, {align: 'right'}); const room = W - 2 * M - p.width(v, s) - 40;
      p.text(l, M, mid + (sub ? -4 : 16), 46, {weight: 700}); if (sub) p.para(sub, mid + 10, 32, {weight: 500, rows: 1, max: room});
    });
  }, 'ink');
  return {cards: content ? cards : [], skipped};
}
