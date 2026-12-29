// Files of the broker: always a preview first, then the same files are imported
import {$, busy, button, input, message} from '../lib/dom';
import {esc, fmtDate, localISO, num} from '../lib/format';
import {api, download} from '../lib/api';
import {t} from '../lib/lang';
import {S, app} from '../lib/state';
import {bindReport, reportBox, unquoted, useSymbol} from './report';
import type {FileTable, ImportResult} from '../lib/types';
interface Choice { kind: FileTable['kind']; head: number; cols: Record<string, number> | null }
let picked: File[] = [], tables: FileTable[] = [], manual: (Choice | null)[] = [];  // tables: columns of each file as read; manual: the user's choices, null = automatic
let asked = 0; // grows at every change: an answer to an older question must not be shown as the preview of this one
const stale = () => { asked++; button('imp-go').disabled = true };
const pick = (files: Iterable<File> | null | undefined) => {
  picked = [...files ?? []]; tables = []; manual = []; stale(); if (!picked.length) return;
  $('imp-names').textContent = picked.map(f => f.name).join(', ');
  // the download day is the best guess for the date of the statement
  input('imp-date').value = localISO(new Date(Math.min(...picked.map(f => f.lastModified))));
  doImport(true);
};
const STATE = {new: [t('nuovo'), 'pos'], dup: [t('doppione'), 'muted'], skip: [t('saltato'), 'muted'], unmatched: [t('da abbinare'), 'neg']};
const doImport = async (preview: boolean) => {
  const f = new FormData();
  picked.forEach(x => f.append('files', x, x.name));
  f.append('text', input('imp-text').value); f.append('date', input('imp-date').value); f.append('opening', input('imp-opening').value);
  f.append('preview', String(preview));
  const map: Record<string, string> = {}; $('imp-out').querySelectorAll<HTMLSelectElement>('[data-map]').forEach(x => { if (x.value) map[x.dataset.map!] = x.value });
  f.append('mapping', JSON.stringify(map)); f.append('columns', JSON.stringify(Array.from(manual, m => m ?? null)));
  const focus = document.activeElement?.id;
  busy($('imp-out'), true); stale(); const mine = asked, late = () => preview && mine !== asked;
  try { const r = await api<ImportResult>('/api/import', {method: 'POST', body: f}); if (late()) return; renderImport(r, map) }
  catch (e) { if (late()) return; $('imp-out').innerHTML = `<p class="err">${esc(message(e))}</p>` + tables.map(columnsHtml).join(''); bindColumns() }
  finally { busy($('imp-out'), false); if (focus?.startsWith('col-')) $(focus)?.focus() }
  if (!preview && !$('imp-out').querySelector('.err')) {
    picked = []; tables = []; manual = []; input('imp-files').value = ''; input('imp-text').value = ''; $('imp-names').textContent = t('Importazione completata. Puoi caricare altri file.');
    app.changed();
  }
};
function columnsHtml(file: FileTable, i: number) {
  const pickField = (j: number) => `<select id="col-${i}-${j}" data-col="${j}" data-file="${i}" aria-label="${esc(t('Contenuto della colonna {0} {1}', j + 1, file.names[j]!))}"><option value="">${t('ignora')}</option>` +
    Object.entries(file.fields).map(([f, l]) => `<option value="${f}" ${file.cols[f] === j ? 'selected' : ''}>${esc(l)}</option>`).join('') + '</select>';
  return `<details class="cols" ${file.error || manual[i] ? 'open' : ''}><summary><b>${esc(file.name)}</b>: ${file.error ? `<span class="neg">${esc(file.error)}</span>` : t('controlla o cambia le colonne')}</summary>
    <div class="controls"><label>${t('Contenuto')}<select id="col-${i}-kind" data-kind="${i}"><option value="orders">${t('ordini eseguiti')}</option><option value="positions" ${file.kind === 'positions' ? 'selected' : ''}>${t('portafoglio')}</option></select></label>
      <label>${t('Riga delle intestazioni (0 = nessuna)')}<input type="number" min="0" id="col-${i}-head" data-head="${i}" value="${file.head + 1}"></label></div>
    <div class="scroll"><table><thead><tr>${file.names.map((n, j) => `<th>${pickField(j)}<div>${esc(n) || '–'}</div></th>`).join('')}</tr></thead>
      <tbody>${file.sample.map(r => `<tr>${r.map(c => `<td class="small">${esc(c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
    ${file.kind === 'orders' && file.cols.side == null ? `<p class="note">${t('Senza la colonna del segno, le quantità negative sono vendite e le altre acquisti.')}</p>` : ''}</details>`;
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
  const opts = (v?: string) => `<option value="">${t('scegli…')}</option><option value="new" ${v === 'new' ? 'selected' : ''}>${t('crea un nuovo titolo')}</option>` +
    S.assets.map(a => `<option value="${a.id}" ${v === String(a.id) ? 'selected' : ''}>${esc(a.name)}</option>`).join('');
  const asked = new Set<string>();
  const chooser = (o: ImportResult['orders'][number]) => {
    if (asked.has(o.name) || !(o.state === 'unmatched' || map[o.name])) return ''; asked.add(o.name);
    return ` <select data-map="${esc(o.name)}" aria-label="${esc(t('Abbina {0}', o.name))}">${opts(map[o.name])}</select>`;
  };
  const counts = [t('{0} ordini nuovi', n('new')), t('{0} doppioni', n('dup')), t('{0} saltati', n('skip')), n('unmatched') ? `<span class="neg">${t('{0} da abbinare', n('unmatched'))}</span>` : '', r.positions ? t('{0} posizioni lette', r.positions) : ''].filter(Boolean).join(', ');
  let h = `<p><b>${r.preview ? t('Anteprima, non ho ancora salvato nulla') : t('Importazione completata')}</b>: ${counts}.</p>`;
  if (r.preview) h += tables.map(columnsHtml).join('');
  if (r.orders.length) h += `<div class="scroll"><table><thead><tr><th>${t('Data')}</th><th>${t('Titolo')}</th><th>${t('Tipo')}</th><th class="num">${t('Quantità')}</th><th class="num">${t('Prezzo')}</th><th class="num">${t('Commissioni')}</th><th>${t('Esito')}</th></tr></thead><tbody>` +
    r.orders.map(o => `<tr><td>${fmtDate(o.when)}</td><td class="name"><b>${esc(o.name)}</b></td><td>${o.kind === 'BUY' ? t('Acquisto') : o.kind === 'SELL' ? t('Vendita') : '–'}</td><td class="num">${num(o.qty, o.qty % 1 ? 3 : 0)}</td><td class="num">${num(o.price, 4)}</td><td class="num">${num(o.fees)}</td>
      <td class="small"><span class="${STATE[o.state][1]}">${STATE[o.state][0]}</span>${o.why && o.state !== 'unmatched' ? ' · ' + esc(o.why) : ''}${r.preview ? chooser(o) : ''}</td></tr>`).join('') + '</tbody></table></div>';
  if (r.derived.length) h += `<h3 style="margin-top:14px">${t('Saldi calcolati dall\'estratto')}</h3><div class="scroll"><table><thead><tr><th>${t('Data')}</th><th>${t('Titolo')}</th><th>${t('Riga')}</th><th class="num">${t('Quantità')}</th><th class="num">${t('Prezzo medio')}</th><th class="num">${t('Quantità finale')}</th></tr></thead><tbody>` +
    r.derived.map(d => `<tr><td>${fmtDate(d.date)}</td><td class="name"><b>${esc(d.name)}</b></td><td class="small">${d.source === 'opening' ? t('saldo iniziale') : d.kind === 'BUY' ? t('rettifica +') : t('rettifica −')}</td><td class="num">${num(d.qty, d.qty % 1 ? 3 : 0)}</td><td class="num">${num(d.price, 4)}</td><td class="num">${num(d.final_qty, d.final_qty % 1 ? 3 : 0)}</td></tr>`).join('') + '</tbody></table></div>';
  const manualPrice = 'prezzo manuale'; // as the server sends it, in every language
  if (r.actions.length) h += `<ul class="small">${r.actions.map(a => `<li><b>${esc(a.name)}</b>: ${esc(a.action)}${a.symbol ? ` (${a.symbol === manualPrice ? t('prezzo manuale') : esc(a.symbol)})` : ''}</li>`).join('')}</ul>`;
  if (!r.preview) h += reportBox(r.actions.filter(a => a.symbol === manualPrice && unquoted({isin: a.isin})), true);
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
