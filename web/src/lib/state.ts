// The few values that more than one page reads.
import type {Asset, Benchmark, Due, Me, Owned, Page, Portfolio, Strategy} from './types';
export {LAB_KEY} from './prefs';
export const S = {
  pf: null as Portfolio | null, comps: [] as Owned[], bench: [] as Benchmark[], assets: [] as Asset[], due: {items: [], skipped: 0} as Due,
  strats: [] as Strategy[], picked: 0, // picked: the strategy on screen
  pages: {} as Record<string, Page>, opening: null as string | null,
  me: {email: null, role: 'user', quota: null} as Me,
  view: 'dashboard', loaded: {} as Record<string, boolean>, // loaded: pages whose data is up to date
  started: false,
};
export const VIEWS = ['dashboard', 'esposizione', 'andamento', 'analisi', 'simulazioni', 'movimenti'];
export const atLimit = () => !!S.me.quota && S.me.quota.used >= S.me.quota.limit;
/** Filled by main.ts: a page that imported main back would make a circle. */
export const app = {
  changed: async () => {}, // the user's data changed: read it again
  ready: async (_view: string) => false, // fetches the code of a page; false: it did not arrive
  resume: () => {},        // the daily limit was raised: go on from where the app stopped
};
