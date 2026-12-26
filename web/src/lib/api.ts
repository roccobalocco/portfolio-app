import {t} from './lang';
export class ApiError extends Error { constructor(message: string, readonly status: number) { super(message) } }
/** Filled by the login, the quota notice and the sample portfolio. */
export const auth: {token: (() => Promise<string>) | null; expired: ((m: string) => void) | null; quota: ((h: Headers) => void) | null; guest: ((path: string, method: string, body: BodyInit | null, type?: string) => Promise<Response>) | null; unlock: ((path: string, method?: string) => Promise<boolean> | false) | null} = {token: null, expired: null, quota: null, guest: null, unlock: null};
/** Any use of the online version, with or without an account. */
export const online = () => !!(auth.token || auth.guest);
const HEAVY = ['/api/backtest', '/api/montecarlo', '/api/frontier']; // for guests they have a limit of their own
// free hosting plans have a daily quota: a stuck page or a held key must not use it up
const callsMax = () => online() ? 50 : 90;
let calls: number[] = [], stop = 0;
export const resumeCalls = () => { stop = 0 };
function limitCalls() {
  const now = Date.now(); calls = calls.filter(at => now - at < 60000);
  const s = Math.ceil((now < stop ? stop - now : calls.length >= callsMax() ? calls[0]! + 60000 - now : 0) / 1000);
  if (s > 0) throw new ApiError(s === 1 ? t('troppe richieste, riprova tra 1 secondo') : t('troppe richieste, riprova tra {0} secondi', s), 429);
  calls.push(now);
}
const isControl = (path: string) => path === '/api/me' || path === '/api/account' || path.startsWith('/api/admin/'); // the server counts these apart: they must work when the rest is used up
export interface Options { method?: string; body?: FormData | string | object | undefined }
async function call(path: string, opt: Options = {}): Promise<Response> {
  if (!isControl(path) && !(auth.guest && path === '/api/export')) limitCalls(); // a guest's backup never leaves the browser
  const headers: Record<string, string> = {}, raw = opt.body instanceof FormData;
  if (opt.body && !raw) headers['Content-Type'] = 'application/json';
  if (auth.token) headers.Authorization = 'Bearer ' + await auth.token();
  const body = raw ? opt.body as FormData : typeof opt.body === 'object' ? JSON.stringify(opt.body) : opt.body as string | undefined;
  const r = auth.guest ? await auth.guest(path, opt.method ?? 'GET', body ?? null, headers['Content-Type']) : await fetch(path, {method: opt.method ?? 'GET', headers, body: body ?? null});
  auth.quota?.(r.headers);
  if (!r.ok) {
    if (r.headers.has('X-Demo') && await auth.unlock?.(path, opt.method)) return call(path, opt); // the sample was in the way
    let m: unknown = r.statusText; try { m = (await r.json()).detail || m } catch {}
    const text = Array.isArray(m) ? t('controlla i campi inseriti') : String(m);
    if (r.status === 401) auth.expired?.(text);
    if (r.status === 429 && !isControl(path) && path !== '/api/tickets' && !(auth.guest && HEAVY.includes(path))) stop = Date.now() + Math.min(Number(r.headers.get('Retry-After')) || 60, 60) * 1000;
    throw new ApiError(text, r.status);
  }
  return r;
}
export const api = async <T = unknown>(path: string, opt?: Options): Promise<T> => (await call(path, opt)).json();
export async function download(path: string, name: string) {
  const u = URL.createObjectURL(await (await call(path)).blob());
  const a = document.createElement('a'); a.href = u; a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(u), 10000);
}
