// The "Personalizza" dialog.
import {$} from './lib/dom';
import {esc} from './lib/format';
import {t} from './lib/lang';
import {look, p, save} from './lib/prefs';
import {box, isWide, layout, LISTS, put, state, type ItemState} from './ui';
let view = 'dashboard', onLook = () => {};
const row = (id: string, x: ItemState, i: number, n: number) => {
  const l = LISTS[id]!, locked = l.locked?.includes(x.key), c = l.cards && box(view)?.querySelector<HTMLElement>(`[data-card="${x.key}"]`);
  return `<li><label><input type="checkbox" data-on="${id}" data-i="${i}" ${x.on ? 'checked' : ''} ${locked ? 'disabled' : ''}>${esc(x.label)}</label>
      ${c ? `<button data-wide="${esc(x.key)}" aria-pressed="${isWide(view, c)}" title="${esc(t('Occupa tutta la larghezza su schermi grandi'))}">${t('Largo')}</button>` : ''}
      <button data-mv="${id}" data-i="${i}" data-d="-1" aria-label="${esc(t('Sposta su {0}', x.label))}" ${i ? '' : 'disabled'}>↑</button><button data-mv="${id}" data-i="${i}" data-d="1" aria-label="${esc(t('Sposta giù {0}', x.label))}" ${i < n - 1 ? '' : 'disabled'}>↓</button></li>`;
};
function render() {
  const mine = Object.entries(LISTS).filter(([, l]) => l.view === view);
  const open = new Set([...document.querySelectorAll<HTMLElement>('#cz-lists details[open]')].map(d => d.dataset.id));
  $('cz-lists').innerHTML = mine.length ? mine.map(([id, l], k) => { const st = state(id);
    return `<details data-id="${id}" ${open.size ? open.has(id) ? 'open' : '' : k ? '' : 'open'}><summary>${esc(l.title)} <span class="muted">${t('{0} di {1}', st.filter(x => x.on).length, st.length)}</span></summary>
        ${l.presets ? `<div class="chips">${Object.keys(l.presets).map(x => `<button data-preset="${esc(x)}" data-id="${id}">${esc(x)}</button>`).join('')}</div>` : ''}
        <ul class="editor">${st.map((x, i) => row(id, x, i, st.length)).join('')}</ul></details>` }).join('') : `<p class="muted">${t('In questa pagina non ci sono riquadri da cambiare.')}</p>`;
  $('cz-reset').hidden = !mine.length;
  document.querySelectorAll<HTMLInputElement>('#dlg-custom [data-pref]').forEach(x => { const v = p[x.dataset.pref as 'theme']; if (x.type === 'checkbox') x.checked = !!v; else x.value = v });
}
const redraw = (el: HTMLElement) => { const q = Object.entries(el.dataset).map(([k, v]) => `[data-${k}="${CSS.escape(v!)}"]`).join(''); render(); $('cz-lists').querySelector<HTMLElement>(q)?.focus() };
const dlg = () => $<HTMLDialogElement>('dlg-custom');
export function openDialog(v: string, title: string) { view = v; $('cz-page').textContent = title; $('cz-lists').innerHTML = ''; render(); dlg().showModal() }
export function initDialog(changed: () => void) {
  onLook = changed;
  $('cz-lists').addEventListener('change', e => {
    const x = e.target as HTMLInputElement, id = x.dataset.on; if (!id) return;
    const st = state(id); st[Number(x.dataset.i)]!.on = x.checked; put(id, st); redraw(x);
  });
  $('cz-lists').addEventListener('click', e => {
    const b = (e.target as Element).closest('button'); if (!b) return;
    const d = b.dataset;
    if (d.mv) {
      const st = state(d.mv), i = Number(d.i), j = i + Number(d.d); [st[i], st[j]] = [st[j]!, st[i]!]; put(d.mv, st); render();
      const at = [...$('cz-lists').querySelectorAll<HTMLButtonElement>(`[data-mv="${d.mv}"][data-i="${j}"]`)]; (at.find(x => x.dataset.d === d.d && !x.disabled) || at.find(x => !x.disabled))?.focus();
      $('cz-live').textContent = t('{0}: posizione {1} di {2}', st[j]!.label, j + 1, st.length);
    } else if (d.wide) {
      p.wide[view + '/' + d.wide] = b.getAttribute('aria-pressed') !== 'true'; save(); layout(view); redraw(b);
    } else if (d.preset && d.id) {
      const on = LISTS[d.id]!.presets![d.preset]!, st = state(d.id); st.forEach(x => x.on = on.includes(x.key)); put(d.id, st); redraw(b);
    }
  });
  dlg().addEventListener('change', e => {
    const x = e.target as HTMLInputElement, k = x.dataset.pref; if (!k) return;
    Object.assign(p, {[k]: x.type === 'checkbox' ? x.checked : k === 'dec' ? Number(x.value) : x.value}); save(); look(); onLook();
  });
  $('cz-reset').onclick = () => {
    Object.keys(LISTS).filter(id => LISTS[id]!.view === view).forEach(id => { delete p.lists[id] });
    Object.keys(p.wide).filter(k => k.startsWith(view + '/')).forEach(k => delete p.wide[k]);
    Object.keys(p.ctl).filter(k => k.startsWith(`more:${view}/`)).forEach(k => delete p.ctl[k]);
    save(); Object.values(LISTS).filter(l => l.view === view).forEach(l => l.change()); render();
  };
  $('cz-close').onclick = () => dlg().close();
}
export const toggleHide = () => { p.hide = !p.hide; save(); look(); onLook() };
