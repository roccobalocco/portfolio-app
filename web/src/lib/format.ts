import {LANG, LOCALE} from './lang';
import {p} from './prefs';
export type Num = number | null | undefined;
export const MASK = '•••'; // shown instead of the amounts when the user hides them
const HTML: Record<string, string> = {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'};
export const esc = (s: unknown) => String(s ?? '').replace(/[&<>"']/g, c => HTML[c]!);
export const nf = (d = 2) => new Intl.NumberFormat(LOCALE, {minimumFractionDigits: d, maximumFractionDigits: d, useGrouping: 'always'});
export const eur = (x: Num, d = p.dec) => x == null ? '–' : p.hide ? MASK + ' €' : nf(d).format(x) + ' €';
export const amt = (x: Num, d = p.dec) => x == null ? '–' : p.hide ? MASK : nf(d).format(x);
export const num = (x: Num, d = 2) => x == null ? '–' : nf(d).format(x);
export const PERCENT = LANG === 'de' || LANG === 'es' ? '\u00a0%' : '%';
const SLASH = LANG === 'de' ? '.' : '/';
export const pct = (x: Num, d = 2, sign = true) => x == null ? '–' : (sign && x > 0 ? '+' : '') + nf(d).format(x * 100) + PERCENT;
export const sgn = (x: Num) => x == null ? '' : x > 0 ? 'pos' : x < 0 ? 'neg' : '';
export const eurS = (x: Num, d = p.dec) => x == null ? '–' : (x > 0 ? '+' : '') + eur(x, d);
export const localISO = (d = new Date()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
export const fmtDate = (s?: string | null) => s ? s.slice(8, 10) + SLASH + s.slice(5, 7) + SLASH + s.slice(0, 4) : '–';
export const fmtMonth = (s: string) => s.slice(5, 7) + SLASH + s.slice(0, 4);
