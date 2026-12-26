// The brush of the story: one 1080x1920 canvas, two colours, text that always fits
export const W = 1080, H = 1920, M = 84, INK = '#101418';
export const SOLID = 1, SOFT = .62, FAINT = .28; // the three strengths of the strip in "Riepilogo"
export type Tone = 'ink' | undefined;
interface TextStyle { weight?: number; align?: CanvasTextAlign; on?: boolean }
interface ParaStyle { rows?: number; weight?: number; max?: number; lead?: number }
interface ColumnStyle { alpha?: (i: number) => number; x0?: number; x1?: number; gap?: number }
export type Pen = ReturnType<typeof pen>;
/** first: words put before every small print. */
export function pen(g: CanvasRenderingContext2D, tone: Tone, grow: number, first: string) {
  const slab = getComputedStyle(document.documentElement).getPropertyValue('--slab').trim();
  const [bg, fg] = tone === 'ink' ? [INK, slab] as const : [slab, INK] as const;
  g.globalAlpha = 1; g.fillStyle = bg; g.fillRect(0, 0, W, H); g.textBaseline = 'alphabetic';
  const font = (size: number, weight: number) => { g.font = `${weight} ${size}px Manrope, system-ui, sans-serif`; if ('letterSpacing' in g) g.letterSpacing = size > 60 ? `${-size * .03}px` : '0px' };
  const width = (s: string, size: number, weight = 800) => { font(size, weight); return g.measureText(s).width };
  function text(s: string, x: number, y: number, size: number, {weight = 800, align = 'left', on = false}: TextStyle = {}) {
    font(size, weight); g.fillStyle = on ? bg : fg; g.textAlign = align; g.fillText(s, x, y);
  }
  function fit(s: string, size: number, max: number, weight = 800) {
    const f = Math.min(size, size * max / width(s, size, weight));
    return Math.min(f, f * max / width(s, f, weight)); // again: letters are closer only over 60 px
  }
  function cut(s: string, size: number, max: number, weight: number) { while (s.length > 1 && width(s + '…', size, weight) > max) s = s.slice(0, -1).trimEnd(); return s + '…' }
  function wrap(s: string, size: number, max: number, rows = 9, weight = 800) {
    const out: string[] = [];
    for (const w of s.split(/ +/)) {
      const last = out[out.length - 1], both = last && last + ' ' + w;
      if (both && width(both, size, weight) <= max) out[out.length - 1] = both; else out.push(w);
    }
    const kept = out.slice(0, rows).map(l => width(l, size, weight) > max ? cut(l, size, max, weight) : l);
    if (out.length > rows) kept[rows - 1] = cut(kept[rows - 1]!.replace(/…$/, ''), size, max, weight);
    return kept;
  }
  function para(s: string, y: number, size: number, {rows, weight = 800, max = W - 2 * M, lead = 1.08}: ParaStyle = {}) { // y = top; gives back the bottom
    wrap(s, size, max, rows, weight).forEach((l, i) => text(l, M, y + size * .8 + i * size * lead, size, {weight}));
    return y + (wrap(s, size, max, rows, weight).length - 1) * size * lead + size;
  }
  function block(x: number, y: number, w: number, h: number, alpha = SOLID, radii: number | number[] = 8) {
    if (w <= 0 || h <= 0) return;
    g.globalAlpha = alpha; g.fillStyle = fg; g.beginPath(); g.roundRect(x, y, w, h, radii); g.fill(); g.globalAlpha = 1;
  }
  function note(s: string) { // small print, from the bottom up; gives back the space left above
    const l = wrap(first + s, 34, W - 2 * M, 9, 600);
    l.forEach((t, i) => text(t, M, H - M - (l.length - 1 - i) * 46, 34, {weight: 600}));
    return H - M - (l.length - 1) * 46 - 34 - 56;
  }
  // columns above and below a zero line, from edge to edge; gives back the end of each one
  function columns(values: number[], top: number, bottom: number, {alpha = () => SOLID, x0 = 0, x1 = W, gap = 6}: ColumnStyle = {}) {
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
export const ends = (i: number, n: number, out = 40, inn = 8) => [i ? inn : out, i ? inn : out, i === n - 1 ? out : inn, i === n - 1 ? out : inn];
