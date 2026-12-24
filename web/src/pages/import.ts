// Files of the broker: always a preview first, then the same files are imported
import {$, busy, button, input, message} from '../lib/dom';
import {esc, fmtDate, localISO, num} from '../lib/format';
import {api, download} from '../lib/api';
import {S, app} from '../lib/state';
import {bindReport, reportBox, unquoted, useSymbol} from './report';
import type {FileTable, ImportResult} from '../lib/types';
interface Choice { kind: FileTable['kind']; head: number; cols: Record<string, number> | null }
let picked: File[] = [], tables: FileTable[] = [], manual: (Choice | null)[] = [];  // tables: columns of each file as read; manual: the user's choices, null = automatic
const stale = () => { button('imp-go').disabled = true };
const pick = (files: Iterable<File> | null | undefined) => {
  picked = [...files ?? []]; tables = []; manual = []; stale(); if (!picked.length) return;
  $('imp-names').textContent = picked.map(f => f.name).join(', ');
  // the download day is the best guess for the date of the statement
  input('imp-date').value = localISO(new Date(Math.min(...picked.map(f => f.lastModified))));
  doImport(true);
};
const STATE = {new: ['nuovo', 'pos'], dup: ['doppione', 'muted'], skip: ['saltato', 'muted'], unmatched: ['da abbinare', 'neg']};
const doImport = async (preview: boolean) => {
  const f = new FormData();
  picked.forEach(x => f.append('files', x, x.name));
  f.append('text', input('imp-text').value); f.append('date', input('imp-date').value); f.append('opening', input('imp-opening').value);
  f.append('preview', String(preview));
  const map: Record<string, string> = {}; $('imp-out').querySelectorAll<HTMLSelectElement>('[data-map]').forEach(x => { if (x.value) map[x.dataset.map!] = x.value });
  f.append('mapping', JSON.stringify(map)); f.append('columns', JSON.stringify(Array.from(manual, m => m ?? null)));
  const focus = document.activeElement?.id;
  busy($('imp-out'), true); stale();
  try { renderImport(await api<ImportResult>('/api/import', {method: 'POST', body: f}), map) }
  catch (e) { $('imp-out').innerHTML = `<p class="err">${esc(message(e))}</p>` + tables.map(columnsHtml).join(''); bindColumns() }
  finally { busy($('imp-out'), false); if (focus?.startsWith('col-')) $(focus)?.focus() }
  if (!preview && !$('imp-out').querySelector('.err')) {
    picked = []; tables = []; manual = []; input('imp-files').value = ''; input('imp-text').value = ''; $('imp-names').textContent = 'Importazione completata. Puoi caricare altri file.';
    app.changed();
  }
};
function columnsHtml(t: FileTable, i: number) {
  const pickField = (j: number) => `<select id="col-${i}-${j}" data-col="${j}" data-file="${i}" aria-label="Contenuto della colonna ${j + 1} ${esc(t.names[j]!)}"><option value="">ignora</option>` +
    Object.entries(t.fields).map(([f, l]) => `<option value="${f}" ${t.cols[f] === j ? 'selected' : ''}>${esc(l)}</option>`).join('') + '</select>';
  return `<details class="cols" ${t.error || manual[i] ? 'open' : ''}><summary><b>${esc(t.name)}</b>: ${t.error ? `<span class="neg">${esc(t.error)}</span>` : 'controlla o cambia le colonne'}</summary>
    <div class="controls"><label>Contenuto<select id="col-${i}-kind" data-kind="${i}"><option value="orders">ordini eseguiti</option><option value="positions" ${t.kind === 'positions' ? 'selected' : ''}>portafoglio</option></select></label>
      <label>Riga delle intestazioni (0 = nessuna)<input type="number" min="0" id="col-${i}-head" data-head="${i}" value="${t.head + 1}"></label></div>
    <div class="scroll"><table><thead><tr>${t.names.map((n, j) => `<th>${pickField(j)}<div>${esc(n) || '–'}</div></th>`).join('')}</tr></thead>
      <tbody>${t.sample.map(r => `<tr>${r.map(c => `<td class="small">${esc(c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
    ${t.kind === 'orders' && t.cols.side == null ? '<p class="note">Senza la colonna del segno, le quantità negative sono vendite e le altre acquisti.</p>' : ''}</details>`;
}
function bindColumns() {
  const change = (i: number, patch: Partial<Choice>) => {
    const t = tables[i]!, next: Choice = {kind: t.kind, head: t.head, cols: t.cols, ...patch};
    manual[i] = next; Object.assign(t, next, {cols: next.cols || {}});
    doImport(true);
  };
  const each = (sel: string, fn: (x: HTMLInputElement) => void) => $('imp-out').querySelectorAll<HTMLInputElement>(sel).forEach(x => x.onchange = () => fn(x));
  each('[data-kind]', x => change(+x.dataset.kind!, {kind: x.value as Choice['kind'], cols: null}));
  each('[data-head]', x => change(+x.dataset.head!, {head: Math.max(0, Math.trunc(+x.value)) - 1, cols: null}));
  each('[data-col]', x => {
    const j = +x.dataset.col!, cols = Object.fromEntries(Object.entries(tables[+x.dataset.file!]!.cols).filter(([, c]) => c !== j));
    if (x.value) cols[x.value] = j;
    change(+x.dataset.file!, {cols});
  });
}
function renderImport(r: ImportResult, map: Record<string, string>) {
  tables = r.files;
  const n = (k: string) => r.orders.filter(o => o.state === k).length;
  const opts = (v?: string) => `<option value="">scegli…</option><option value="new" ${v === 'new' ? 'selected' : ''}>crea un nuovo titolo</option>` +
    S.assets.map(a => `<option value="${a.id}" ${v === String(a.id) ? 'selected' : ''}>${esc(a.name)}</option>`).join('');
  const asked = new Set<string>();
  const chooser = (o: ImportResult['orders'][number]) => {
    if (asked.has(o.name) || !(o.state === 'unmatched' || map[o.name])) return ''; asked.add(o.name);
    return ` <select data-map="${esc(o.name)}" aria-label="Abbina ${esc(o.name)}">${opts(map[o.name])}</select>`;
  };
  let h = `<p><b>${r.preview ? 'Anteprima, non ho ancora salvato nulla' : 'Importazione completata'}</b>: ${n('new')} ordini nuovi, ${n('dup')} doppioni, ${n('skip')} saltati${n('unmatched') ? `, <span class="neg">${n('unmatched')} da abbinare</span>` : ''}${r.positions ? `, ${r.positions} posizioni lette` : ''}.</p>`;
  if (r.preview) h += tables.map(columnsHtml).join('');
  if (r.orders.length) h += `<div class="scroll"><table><thead><tr><th>Data</th><th>Titolo</th><th>Tipo</th><th class="num">Quantità</th><th class="num">Prezzo</th><th>Esito</th></tr></thead><tbody>` +
    r.orders.map(o => `<tr><td>${fmtDate(o.when)}</td><td class="name"><b>${esc(o.name)}</b></td><td>${o.kind === 'BUY' ? 'Acquisto' : o.kind === 'SELL' ? 'Vendita' : '–'}</td><td class="num">${num(o.qty, o.qty % 1 ? 3 : 0)}</td><td class="num">${num(o.price, 4)}</td>
      <td class="small"><span class="${STATE[o.state][1]}">${STATE[o.state][0]}</span>${o.why && o.state !== 'unmatched' ? ' · ' + esc(o.why) : ''}${r.preview ? chooser(o) : ''}</td></tr>`).join('') + '</tbody></table></div>';
  if (r.derived.length) h += `<h3 style="margin-top:14px">Saldi calcolati dall'estratto</h3><div class="scroll"><table><thead><tr><th>Data</th><th>Titolo</th><th>Riga</th><th class="num">Quantità</th><th class="num">Prezzo medio</th><th class="num">Quantità finale</th></tr></thead><tbody>` +
    r.derived.map(d => `<tr><td>${fmtDate(d.date)}</td><td class="name"><b>${esc(d.name)}</b></td><td class="small">${d.source === 'opening' ? 'saldo iniziale' : d.kind === 'BUY' ? 'rettifica +' : 'rettifica −'}</td><td class="num">${num(d.qty, d.qty % 1 ? 3 : 0)}</td><td class="num">${num(d.price, 4)}</td><td class="num">${num(d.final_qty, d.final_qty % 1 ? 3 : 0)}</td></tr>`).join('') + '</tbody></table></div>';
  if (r.actions.length) h += `<ul class="small">${r.actions.map(a => `<li><b>${esc(a.name)}</b>: ${esc(a.action)}${a.symbol ? ' (' + esc(a.symbol) + ')' : ''}</li>`).join('')}</ul>`;
  if (!r.preview) h += reportBox(r.actions.filter(a => a.symbol === 'prezzo manuale' && unquoted({isin: a.isin})), true);
  $('imp-out').innerHTML = h; bindColumns(); bindReport($('imp-out'), useSymbol);
  $('imp-out').querySelectorAll<HTMLSelectElement>('[data-map]').forEach(x => x.onchange = () => doImport(true));
  button('imp-go').disabled = !r.preview || !(n('new') || r.positions) || tables.some(t => t.error);
}

export function initImport() {
  input('imp-date').value = localISO(); input('imp-opening').value = S.opening || '';
  $('imp-files').onchange = () => pick(input('imp-files').files);
  const drop = $('imp-drop');
  ['dragenter', 'dragover'].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.add('over') }));
  ['dragleave', 'drop'].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.remove('over') }));
  drop.addEventListener('drop', e => pick(e.dataTransfer?.files));
  ['imp-date', 'imp-opening'].forEach(id => $(id).oninput = stale);
  $('imp-text').oninput = () => { manual.length = Math.min(manual.length, picked.length); stale() };
  $('imp-preview').onclick = () => doImport(true);
  $('imp-go').onclick = () => doImport(false);
}
