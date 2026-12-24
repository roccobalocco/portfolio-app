// Settings of this device. Also bundled alone in head.js: colours and density are set before the first paint.
export interface Prefs {
  theme: string; accent: string; density: string; dec: number; hide: boolean; start: string; auto: boolean; name: string; sign: string; forms: Record<string, string>;
  lists: Record<string, {order: string[]; off: string[]}>; wide: Record<string, boolean>; ctl: Record<string, string | number | boolean | [string, number]>;
}
const KEY = 'portafoglio.prefs.v1';
export const LAB_KEY = 'portafoglio.lab.v1';
const DEF: Prefs = {theme: 'auto', accent: 'giallo', density: 'comoda', dec: 2, hide: false, start: 'dashboard', auto: true, name: '', sign: 'pesi', forms: {}, lists: {}, wide: {}, ctl: {}};
function read(): Prefs { try { return {...DEF, ...JSON.parse(localStorage.getItem(KEY) || '{}')} } catch { return structuredClone(DEF) } }
export const p = read();
export const save = () => { try { localStorage.setItem(KEY, JSON.stringify(p)) } catch {} };
/** Everything the app keeps in this browser. */
export const forgetAll = () => { try { localStorage.removeItem(KEY); localStorage.removeItem(LAB_KEY) } catch {} };
export function look() {
  const root = document.documentElement;
  if (p.theme === 'auto') delete root.dataset.theme; else root.dataset.theme = p.theme;
  root.dataset.accent = p.accent; root.dataset.density = p.density; root.classList.toggle('hide-amounts', p.hide);
}
