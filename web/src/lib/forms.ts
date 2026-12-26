// The small buttons that change the form of a chart: same data, another drawing. The choice stays in this browser.
import {$} from './dom';
import {LANG, t} from './lang';
import {p, save} from './prefs';
// In Italian "Area" is also the geographic one: only German needs two words
const FORMS = {
  linee: [t('Linee'), 'M3 17 9 10l4 4 8-9'],
  area: [LANG === 'de' ? 'Fläche' : t('Area'), 'M3 17 9 10l4 4 8-9v15H3z'],
  colonne: [t('Colonne'), 'M5 20v-8M12 20V5M19 20v-11'],
  striscia: [t('Striscia'), 'M3 8h18v8H3zM10 8v8M15 8v8'],
  barre: [t('Barre'), 'M4 6h15M4 12h9M4 18h12'],
  torta: [t('Torta'), 'M12 3v9h9A9 9 0 1 1 12 3z'],
  mappa: [t('Riquadri'), 'M4 4h9v16H4zM13 4h7v9h-7M13 13h7v7h-7'],
  punti: [t('Punti'), 'M6 17h.01M10 9h.01M14 14h.01M18 6h.01'],
  tabella: [t('Tabella'), 'M4 5h16v14H4zM4 10h16M4 15h16M10 5v14'],
} as const;
export type Form = keyof typeof FORMS;
/** Draws the element `id` in the chosen form and puts the buttons above it. The first form is the usual one. Call it at every drawing. */
export function forms(id: string, list: Form[], draw: (f: Form) => void) {
  const now = list.find(f => f === p.forms[id]) ?? list[0]!;
  let box = document.querySelector<HTMLElement>(`[data-forms="${id}"]`);
  if (!box) { box = document.createElement('div'); box.className = 'forms'; box.dataset.forms = id; box.setAttribute('role', 'group'); box.setAttribute('aria-label', t('Tipo di grafico')); $(id).before(box) }
  const old = [...box.children] as HTMLElement[];
  if (old.map(b => b.dataset.f).join() !== list.join()) box.innerHTML = list.map(f => `<button type="button" data-f="${f}" aria-label="${FORMS[f][0]}" title="${FORMS[f][0]}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="${FORMS[f][1]}"/></svg></button>`).join('');
  box.querySelectorAll('button').forEach(b => {
    b.setAttribute('aria-pressed', String(b.dataset.f === now));
    b.onclick = () => { if (b.dataset.f === list[0]) delete p.forms[id]; else p.forms[id] = b.dataset.f!; save(); forms(id, list, draw) };
  });
  draw(now);
}
