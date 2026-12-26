// "Condividi": one's own portfolio as a file for another person. The file is made and kept on this device: nothing is published.
// Another way to share = one more <section> in the dialog, or another button that opens its own window.
import {api} from './lib/api';
import {$, button, dialog, message, toast} from './lib/dom';
import {MASK, esc} from './lib/format';
import {t} from './lib/lang';
import {p} from './lib/prefs';
const WARN: Record<string, string> = {
  '': t('Chi riceve il file vede quali titoli hai e quanto pesa ognuno, in percentuale intera. Non vede quantità, importi, prezzi, date o guadagni.'),
  1: t('Attenzione: chi riceve il file vede quanti pezzi hai, quanto valgono in euro e quanto li hai pagati. Può quindi sapere quanto hai investito e quanto guadagni o perdi.')};
let asked = 0, file: File | null = null;

export function init() {
  document.body.insertAdjacentHTML('beforeend', `<dialog id="dlg-share" class="sheet" aria-labelledby="sh-title">
    <div class="head"><h2 id="sh-title">${t('Condividi il portafoglio')}</h2><button type="button" id="sh-close">${t('Chiudi')}</button></div>
    <section aria-labelledby="sh-csv"><h3 id="sh-csv">${t('Tabella per Excel (CSV)')}</h3>
      <fieldset id="sh-mode"><legend class="sr">${t('Cosa mettere nel file')}</legend>
        <label class="tick"><input type="radio" name="sh-mode" value=""> ${t('Solo composizione')}</label>
        <label class="tick"><input type="radio" name="sh-mode" value="1"> ${t('Con importi')}</label></fieldset>
      <p id="sh-warn" role="status"></p>
      <div id="sh-out" aria-live="polite"></div>
      <div class="actions"><button type="button" id="sh-send" hidden>${t('Invia…')}</button><button type="button" class="primary" id="sh-save" disabled>${t('Scarica CSV')}</button></div>
    </section>
    <section aria-labelledby="sh-img"><h3 id="sh-img">${t('Storia in immagini')}</h3>
      <p class="note">${t('Il tuo periodo raccontato in poche schede, da salvare o inviare come immagini. Gli importi partono nascosti.')}</p>
      <div class="actions"><button type="button" id="sh-story">${t('Apri la storia')}</button></div>
    </section></dialog>`);
  document.querySelectorAll<HTMLElement>('[data-share]').forEach(b => b.onclick = open);
  $('sh-close').onclick = () => dialog('dlg-share').close();
  $('sh-story').onclick = () => { dialog('dlg-share').close(); import('./story/window').then(m => m.open()).catch(e => toast(t('Errore: {0}', message(e)))) };
  $('sh-mode').onchange = load; $('sh-save').onclick = save; $('sh-send').onclick = send;
  $('dlg-share').addEventListener('close', () => { asked++; file = null; $('sh-out').innerHTML = '' }); // a late answer must not appear in the next window
}
function open() {
  document.querySelector<HTMLInputElement>('[name=sh-mode][value=""]')!.checked = true; // amounts are a new choice every time
  dialog('dlg-share').showModal(); load();
}
const ready = (f: File | null) => { file = f; button('sh-save').disabled = !f; $('sh-send').hidden = !(f && navigator.canShare?.({files: [f]})) };
async function load() {
  const mode = document.querySelector<HTMLInputElement>('[name=sh-mode]:checked')!.value, mine = ++asked;
  ready(null); $('sh-warn').textContent = WARN[mode]!; $('sh-warn').className = mode ? 'warn' : 'note';
  $('sh-out').innerHTML = `<p class="muted">${t('Preparo l\'anteprima…')}</p>`;
  try {
    const r = await api<{rows: string[][]; csv: string; name: string}>('/api/share?amounts=' + !!mode); if (mine !== asked) return;
    const [head = [], ...rows] = r.rows;
    if (!rows.length) { $('sh-out').innerHTML = `<p>${t('Non hai posizioni aperte: non c\'è niente da condividere.')}</p>`; return }
    const last = head.indexOf('ISIN') - 1, isNum = (i: number) => i > 0 && i <= last, secret = (i: number) => mode && p.hide && i > 1 && i <= last, bad = rows.filter(x => x.at(-1)); // columns: name, weight, amounts, codes, warning
    $('sh-out').innerHTML = `<h4>${t('Anteprima: tutto quello che c\'è nel file')}</h4>
      <div class="scroll" tabindex="0" role="region" aria-label="${t('Anteprima del file')}"><table><thead><tr>${head.map((h, i) => `<th class="${isNum(i) ? 'num' : ''}">${esc(h)}</th>`).join('')}</tr></thead>
      <tbody>${rows.map(x => `<tr>${x.map((c, i) => `<td class="${isNum(i) ? 'num' : ''}">${secret(i) ? MASK : esc(c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
      ${bad.length ? `<div class="warn">${bad.map(x => `<b>${esc(x[0])}</b>: ${esc(x.at(-1))}`).join('<br>')}</div>` : ''}
      ${mode && p.hide ? `<p class="warn">${t('Qui gli importi sono nascosti, ma nel file ci sono.')}</p>` : ''}
      <p class="note">${t('I nomi sono quelli che hai scritto tu: controllali. Le posizioni vendute non ci sono.')}</p>`;
    ready(new File([r.csv], r.name, {type: 'text/csv'}));
  } catch (e) { if (mine === asked) $('sh-out').innerHTML = `<p class="err">${esc(message(e))}</p>` }
}
function save() {
  if (!file) return;
  const u = URL.createObjectURL(file), a = document.createElement('a'); a.href = u; a.download = file.name; a.click();
  setTimeout(() => URL.revokeObjectURL(u), 10000);
}
async function send() {
  try { await navigator.share({files: [file!]}) } catch (e) { if ((e as Error).name !== 'AbortError') toast(t('Invio non riuscito: usa "Scarica CSV"')) } // AbortError = closed by the user
}
