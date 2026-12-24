import {api} from './api';
import {$} from './dom';
import {num} from './format';
import {S} from './state';
export const loadComponents = async () => S.comps.length ? S.comps : S.comps = await api('/api/components');
/** The rate chosen in the analysis page, also used by the simulations. */
export const riskFree = () => (+$('b-rf').value || 0) / 100;
// regions -> today's assets of that region, each with its share of the region
export function strategyPortfolio(s, warn) {
  const region = {}; S.pf?.positions.forEach(p => region[p.id] = p.region || 'n/d');
  const comps = [];
  Object.entries(s.targets).filter(([, w]) => w > 0).forEach(([k, w]) => {
    const mine = S.comps.filter(c => region[c.asset_id] === k), tot = mine.reduce((a, c) => a + c.weight, 0);
    if (!mine.length) warn.push(`${s.name}: non hai titoli in "${k}" (${num(w)}%), quota ripartita sul resto`);
    mine.forEach(c => comps.push({chain: c.chain, label: c.label, weight: w * c.weight / tot}));
  });
  return {name: s.name, components: comps};
}
