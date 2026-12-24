// "Condividi": one's own portfolio as a file for another person. The file is made and kept on this device: nothing is published.
// Another way to share = one more <section> in the dialog, or another button that opens its own window.
const Share = (() => {
  const $ = id => document.getElementById(id);
  const WARN = {
    '': 'Chi riceve il file vede quali titoli hai e quanto pesa ognuno, in percentuale intera. Non vede quantità, importi, prezzi, date o guadagni.',
    1: 'Attenzione: chi riceve il file vede quanti pezzi hai, quanto valgono in euro e quanto li hai pagati. Può quindi sapere quanto hai investito e quanto guadagni o perdi.'};
  const MASK = '•••';
  let api, esc, toast, hidden, asked = 0, file = null;

  function init(ctx) {
    ({api, esc, toast, hidden} = ctx);
    document.body.insertAdjacentHTML('beforeend', `<dialog id="dlg-share" class="sheet" aria-labelledby="sh-title">
      <div class="head"><h2 id="sh-title">Condividi il portafoglio</h2><button type="button" id="sh-close">Chiudi</button></div>
      <section aria-labelledby="sh-csv"><h3 id="sh-csv">Tabella per Excel (CSV)</h3>
        <fieldset id="sh-mode"><legend class="sr">Cosa mettere nel file</legend>
          <label class="tick"><input type="radio" name="sh-mode" value=""> Solo composizione</label>
          <label class="tick"><input type="radio" name="sh-mode" value="1"> Con importi</label></fieldset>
        <p id="sh-warn" role="status"></p>
        <div id="sh-out" aria-live="polite"></div>
        <div class="actions"><button type="button" id="sh-send" hidden>Invia…</button><button type="button" class="primary" id="sh-save" disabled>Scarica CSV</button></div>
      </section>
      <section aria-labelledby="sh-img"><h3 id="sh-img">Storia in immagini</h3>
        <p class="note">Il tuo periodo raccontato in poche schede, da salvare o inviare come immagini. Gli importi partono nascosti.</p>
        <div class="actions"><button type="button" id="sh-story">Apri la storia</button></div>
      </section></dialog>`);
    document.querySelectorAll('[data-share]').forEach(b => b.onclick = open);
    $('sh-close').onclick = () => $('dlg-share').close();
    $('sh-story').onclick = () => { $('dlg-share').close(); import('/static/wrapped.js').then(m => m.open({api, toast})).catch(e => toast('Errore: ' + e.message)) };
    $('sh-mode').onchange = load; $('sh-save').onclick = save; $('sh-send').onclick = send;
    $('dlg-share').addEventListener('close', () => { asked++; file = null; $('sh-out').innerHTML = '' }); // a late answer must not appear in the next window
  }
  function open() {
    document.querySelector('[name=sh-mode][value=""]').checked = true; // amounts are a new choice every time
    $('dlg-share').showModal(); load();
  }
  const ready = f => { file = f; $('sh-save').disabled = !f; $('sh-send').hidden = !(f && navigator.canShare?.({files: [f]})) };
  async function load() {
    const mode = document.querySelector('[name=sh-mode]:checked').value, mine = ++asked;
    ready(null); $('sh-warn').textContent = WARN[mode]; $('sh-warn').className = mode ? 'warn' : 'note';
    $('sh-out').innerHTML = '<p class="muted">Preparo l\'anteprima…</p>';
    try {
      const r = await api('/api/share?amounts=' + !!mode); if (mine !== asked) return;
      const [head, ...rows] = r.rows;
      if (!rows.length) { $('sh-out').innerHTML = '<p>Non hai posizioni aperte: non c\'è niente da condividere.</p>'; return }
      const last = head.indexOf('ISIN') - 1, isNum = i => i > 0 && i <= last, secret = i => mode && hidden() && i > 1 && i <= last, bad = rows.filter(x => x.at(-1)); // columns: name, weight, amounts, codes, warning
      $('sh-out').innerHTML = `<h4>Anteprima: tutto quello che c'è nel file</h4>
        <div class="scroll" tabindex="0" role="region" aria-label="Anteprima del file"><table><thead><tr>${head.map((h, i) => `<th class="${isNum(i) ? 'num' : ''}">${esc(h)}</th>`).join('')}</tr></thead>
        <tbody>${rows.map(x => `<tr>${x.map((c, i) => `<td class="${isNum(i) ? 'num' : ''}">${secret(i) ? MASK : esc(c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
        ${bad.length ? `<div class="warn">${bad.map(x => `<b>${esc(x[0])}</b>: ${esc(x.at(-1))}`).join('<br>')}</div>` : ''}
        ${mode && hidden() ? '<p class="warn">Qui gli importi sono nascosti, ma nel file ci sono.</p>' : ''}
        <p class="note">I nomi sono quelli che hai scritto tu: controllali. Le posizioni vendute non ci sono.</p>`;
      ready(new File([r.csv], r.name, {type: 'text/csv'}));
    } catch (e) { if (mine === asked) $('sh-out').innerHTML = `<p class="err">${esc(e.message)}</p>` }
  }
  function save() {
    const u = URL.createObjectURL(file), a = document.createElement('a'); a.href = u; a.download = file.name; a.click();
    setTimeout(() => URL.revokeObjectURL(u), 10000);
  }
  async function send() {
    try { await navigator.share({files: [file]}) } catch (e) { if (e.name !== 'AbortError') toast('Invio non riuscito: usa "Scarica CSV"') } // AbortError = closed by the user
  }
  return {init};
})();
