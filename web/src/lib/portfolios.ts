import {api} from './api';
import {input} from './dom';
import {num} from './format';
import {label, t} from './lang';
import {S} from './state';
import type {Component, Owned, Strategy} from './types';
export const loadComponents = async () => S.comps.length ? S.comps : S.comps = await api<Owned[]>('/api/components');
/** The rate chosen in the analysis page, also used by the simulations. */
export const riskFree = () => (+input('b-rf').value || 0) / 100;
// regions -> today's assets of that region, each with its share of the region
export function strategyPortfolio(s: Strategy, warn: string[]) {
  const region: Record<number, string> = {}; S.pf?.positions.forEach(p => region[p.id] = p.region || 'n/d');
  const comps: (Component & {label: string})[] = [];
  Object.entries(s.targets).filter(([, w]) => w > 0).forEach(([k, w]) => {
    const mine = S.comps.filter(c => region[c.asset_id] === k), tot = mine.reduce((a, c) => a + c.weight, 0);
    const proxy = s.proxies?.[k];
    if (!mine.length && proxy) comps.push({chain: proxy, label: `${label(k)} (${proxy[0]})`, weight: w}); // not owned: compared with the ETF chosen for that region
    else if (!mine.length) warn.push(t('{0}: non hai titoli in "{1}" ({2}%), quota ripartita sul resto', s.name, label(k), num(w)));
    mine.forEach(c => comps.push({chain: c.chain, label: c.label, weight: w * c.weight / tot}));
  });
  return {name: s.name, components: comps};
}
