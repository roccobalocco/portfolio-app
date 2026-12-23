// Personal settings of this device (theme, cards, columns, remembered controls) and the "Personalizza" dialog.
// Loaded in <head>: colours and density are set before the first paint.
const UI = (() => {
  const KEY = 'portafoglio.prefs.v1';
  const DEF = {theme: 'auto', accent: 'giallo', density: 'comoda', dec: 2, hide: false, start: 'dashboard', auto: true, lists: {}, wide: {}, ctl: {}};
  let P; try { P = {...DEF, ...JSON.parse(localStorage.getItem(KEY) || '{}')} } catch { P = structuredClone(DEF) }
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify(P)) } catch {} };
  const root = document.documentElement, $ = id => document.getElementById(id);
  const esc = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
  function look() {
    P.theme === 'auto' ? delete root.dataset.theme : root.dataset.theme = P.theme;
    root.dataset.accent = P.accent; root.dataset.density = P.density; root.classList.toggle('hide-amounts', P.hide);
  }
  look();

  // ---- lists the user can reorder and switch on or off: cards of a page, columns, indicators
  const LISTS = {};
  const list = (id, view, title, items, change, opt = {}) => { LISTS[id] = {view, title, items, change, ...opt} };
  function state(id) { // every item with its position; items added by an update appear at the end
    const {items} = LISTS[id], s = P.lists[id] || {order: [], off: []}, by = Object.fromEntries(items.map(i => [i[0], i]));
    const order = [...s.order.filter(k => by[k]), ...items.map(i => i[0]).filter(k => !s.order.includes(k))];
    return order.map(k => ({key: k, label: by[k][1], on: s.order.includes(k) ? !s.off.includes(k) : by[k][2] !== false}));
  }
  const keys = id => state(id).filter(x => x.on).map(x => x.key);
  function put(id, st) { P.lists[id] = {order: st.map(x => x.key), off: st.filter(x => !x.on).map(x => x.key)}; save(); LISTS[id].change() }

  // ---- cards
  const box = view => document.querySelector(`#v-${view} .cards`);
  const isWide = (view, c) => P.wide[view + '/' + c.dataset.card] ?? c.hasAttribute('data-wide');
  function layout(view) {
    const b = box(view); if (!b) return;
    const cards = Object.fromEntries([...b.querySelectorAll(':scope > [data-card]')].map(c => [c.dataset.card, c]));
    state('cards-' + view).forEach(x => { const c = cards[x.key]; c.hidden = !x.on; c.classList.toggle('wide', isWide(view, c)); b.append(c) });
    b.querySelectorAll('.js-plotly-plot').forEach(p => p.offsetParent && window.Plotly.Plots.resize(p));
  }
  function initCards() {
    document.querySelectorAll('.cards').forEach(b => {
      const view = b.closest('.view').id.slice(2);
      list('cards-' + view, view, 'Riquadri', [...b.children].map(c => [c.dataset.card, c.dataset.title]), () => layout(view), {cards: true}); layout(view);
    });
  }

  // ---- controls that keep their value: any element with data-keep
  function initKeep() {
    document.querySelectorAll('[data-keep]').forEach(x => {
      const v = P.ctl[x.id], prop = x.type === 'checkbox' ? 'checked' : 'value';
      if (v !== undefined) x[prop] = v;
      x.addEventListener('change', () => { P.ctl[x.id] = x[prop]; save() });
    });
  }

  // ---- dialog
  let view = 'dashboard', onLook = () => {};
  const row = (id, x, i, n) => {
    const l = LISTS[id], locked = l.locked?.includes(x.key), c = l.cards && box(view).querySelector(`[data-card="${x.key}"]`);
    return `<li><label><input type="checkbox" data-on="${id}" data-i="${i}" ${x.on ? 'checked' : ''} ${locked ? 'disabled' : ''}>${esc(x.label)}</label>
      ${c ? `<button data-wide="${esc(x.key)}" aria-pressed="${isWide(view, c)}" title="Occupa tutta la larghezza su schermi grandi">Largo</button>` : ''}
      <button data-mv="${id}" data-i="${i}" data-d="-1" aria-label="Sposta su ${esc(x.label)}" ${i ? '' : 'disabled'}>↑</button><button data-mv="${id}" data-i="${i}" data-d="1" aria-label="Sposta giù ${esc(x.label)}" ${i < n - 1 ? '' : 'disabled'}>↓</button></li>`;
  };
  function render() {
    const mine = Object.entries(LISTS).filter(([, l]) => l.view === view);
    const open = new Set([...document.querySelectorAll('#cz-lists details[open]')].map(d => d.dataset.id));
    $('cz-lists').innerHTML = mine.length ? mine.map(([id, l], k) => { const st = state(id);
      return `<details data-id="${id}" ${open.size ? open.has(id) ? 'open' : '' : k ? '' : 'open'}><summary>${esc(l.title)} <span class="muted">${st.filter(x => x.on).length} di ${st.length}</span></summary>
        ${l.presets ? `<div class="chips">${Object.keys(l.presets).map(p => `<button data-preset="${esc(p)}" data-id="${id}">${esc(p)}</button>`).join('')}</div>` : ''}
        <ul class="editor">${st.map((x, i) => row(id, x, i, st.length)).join('')}</ul></details>` }).join('') : '<p class="muted">In questa pagina non ci sono riquadri da cambiare.</p>';
    $('cz-reset').hidden = !mine.length;
    document.querySelectorAll('#cz-look [data-pref]').forEach(x => x.type === 'checkbox' ? x.checked = P[x.dataset.pref] : x.value = P[x.dataset.pref]);
  }
  function openDialog(v, title) { view = v; $('cz-page').textContent = title; $('cz-lists').innerHTML = ''; render(); $('dlg-custom').showModal() }
  function initDialog(changed) {
    onLook = changed;
    $('cz-lists').addEventListener('change', e => {
      const id = e.target.dataset.on; if (!id) return;
      const st = state(id); st[+e.target.dataset.i].on = e.target.checked; put(id, st); redraw(e.target);
    });
    $('cz-lists').addEventListener('click', e => {
      const b = e.target.closest('button'); if (!b) return;
      const d = b.dataset;
      if (d.mv) {
        const st = state(d.mv), i = +d.i, j = i + +d.d; [st[i], st[j]] = [st[j], st[i]]; put(d.mv, st); render();
        const at = [...$('cz-lists').querySelectorAll(`[data-mv="${d.mv}"][data-i="${j}"]`)]; (at.find(x => x.dataset.d === d.d && !x.disabled) || at.find(x => !x.disabled)).focus();
        $('cz-live').textContent = `${st[j].label}: posizione ${j + 1} di ${st.length}`;
      } else if (d.wide) {
        P.wide[view + '/' + d.wide] = b.getAttribute('aria-pressed') !== 'true'; save(); layout(view); redraw(b);
      } else if (d.preset) {
        const on = LISTS[d.id].presets[d.preset], st = state(d.id); st.forEach(x => x.on = on.includes(x.key)); put(d.id, st); redraw(b);
      }
    });
    const redraw = el => { const q = Object.entries(el.dataset).map(([k, v]) => `[data-${k}="${CSS.escape(v)}"]`).join(''); render(); $('cz-lists').querySelector(q)?.focus() };
    $('cz-look').addEventListener('change', e => {
      const k = e.target.dataset.pref; if (!k) return;
      P[k] = e.target.type === 'checkbox' ? e.target.checked : k === 'dec' ? +e.target.value : e.target.value; save(); look(); onLook();
    });
    $('cz-reset').onclick = () => {
      Object.keys(LISTS).filter(id => LISTS[id].view === view).forEach(id => { delete P.lists[id] });
      Object.keys(P.wide).filter(k => k.startsWith(view + '/')).forEach(k => delete P.wide[k]);
      save(); Object.values(LISTS).filter(l => l.view === view).forEach(l => l.change()); render();
    };
    $('cz-close').onclick = () => $('dlg-custom').close();
  }
  const toggleHide = () => { P.hide = !P.hide; save(); look(); onLook() };
  return {get p() { return P }, save, list, keys, layout, initCards, initKeep, initDialog, openDialog, toggleHide};
})();
