// Technical terms explained: a dotted word (or a "?") opens a short text with a link; "Glossario" lists them all.
// Loaded before app.js. The definitions follow the formulas of the app (analytics, insights, exposure, frontier): change them together.
const Glossary = (() => {
  const B = 'https://www.borsaitaliana.it/borsa/glossario/', F = 'https://www.borsaitaliana.it/etf/formazione/modalitadireplicaetf/', W = 'https://it.wikipedia.org/wiki/', E = 'https://en.wikipedia.org/wiki/';
  // key: [name, full name of the acronym, words that open it on the pages (a|b), text, example, link]
  const T = {
    // ---- instruments, costs and taxes
    etf: ['ETF', 'Exchange Traded Fund', 'etf', 'Fondo che si compra in Borsa come un\'azione e di solito copia un indice: con una quota possiedi un pezzetto di molti titoli. Costa poco, ma segue il mercato anche quando scende.', '', B + 'etf.html'],
    ucits: ['UCITS', 'Undertakings for Collective Investment in Transferable Securities, in italiano OICVM', '', 'Nel nome di un ETF dice che segue le regole europee per i fondi aperti a tutti, per esempio i limiti a quanto può investire in un solo emittente. Non è un giudizio sul rischio: il valore può comunque scendere.', '', B + 'fondo-armonizzato.html'],
    accdist: ['Accumulazione e distribuzione', 'Acc e Dist nel nome degli ETF', '', 'Un ETF ad accumulazione (Acc) reinveste dividendi e cedole nel fondo, uno a distribuzione (Dist) te li paga. A parità di indice rendono quasi uguale prima delle tasse: con Dist paghi l\'imposta a ogni incasso, con Acc quando vendi.', '', W + 'Exchange-traded_fund'],
    replica: ['Replica fisica e sintetica', '', 'replica|etf sintetici|etf fisico|etf fisici', 'Con la replica fisica l\'ETF compra davvero i titoli dell\'indice, tutti o una parte. Con quella sintetica ne riceve il rendimento da una banca, con uno swap. Per i sintetici l\'Esposizione mostra i titoli dell\'indice, non quelli posseduti.', '', F + 'modalitadireplicaetf.htm'],
    swap: ['Swap', '', 'swap', 'Contratto con cui due parti si scambiano pagamenti. Un ETF con "Swap" nel nome riceve così da una banca il rendimento dell\'indice. Il rischio è che la banca non paghi: le regole europee lo limitano.', '', F + 'replicasintetica/replicasintetica.htm'],
    collaterale: ['Collaterale', '', 'collaterale', 'Titoli tenuti come garanzia. In un ETF sintetico servono se la banca dello swap non paga, e possono essere molto diversi dall\'indice. L\'Esposizione non li conta.', '', F + 'replicasintetica/replicasintetica.htm'],
    derivati: ['Derivati', '', 'derivati', 'Contratti il cui valore dipende da altro: un indice, un\'azione, una valuta. I fondi ne usano spesso pochi, per piccoli aggiustamenti. L\'app li esclude dalla composizione degli ETF.', '', W + 'Strumento_derivato'],
    emittente: ['Emittente', '', 'emittente|emittenti', 'Chi crea il titolo: per un ETF la società che lo gestisce, per un\'obbligazione chi prende in prestito i soldi. L\'app legge la composizione degli ETF dai file dei loro emittenti.', '', ''],
    indice: ['Indice di mercato', '', 'indice|indici', 'Paniere di titoli con regole fisse, che misura l\'andamento di un mercato. Un ETF cerca di seguirlo. Due ETF sullo stesso indice sono quasi la stessa cosa.', '', B + 'indici.html'],
    msci: ['MSCI World, EM e ACWI', 'EM: Emerging Markets. ACWI: All Country World Index', 'msci world|msci emerging markets', 'World raccoglie oltre mille società grandi e medie dei Paesi sviluppati, soprattutto americane, senza i Paesi emergenti. EM contiene solo gli emergenti. ACWI li unisce: l\'app lo imita con 88% World e 12% emergenti.', '', W + 'MSCI_World'],
    sp500: ['S&P 500', 'Standard & Poor\'s 500', '', 'Indice di circa 500 tra le maggiori società quotate negli Stati Uniti. È un solo Paese, anche se molte vendono in tutto il mondo.', '', W + 'S%26P_500'],
    misto: ['60/40 e 80/20', '', '', 'Portafogli di confronto: la prima cifra è la quota in azioni mondiali, la seconda in titoli di Stato in euro. Più obbligazioni di solito significa meno oscillazioni e meno rendimento.', '', ''],
    btp: ['BTP', 'Buono del Tesoro Poliennale', 'btp', 'Titolo di Stato italiano che dura più di un anno: paga cedole, di solito ogni sei mesi, e alla scadenza rimborsa il valore nominale. Se vendi prima, il prezzo può essere più alto o più basso.', '', B + 'buoni-del-tesoro-poliennali.html'],
    mot: ['MOT', 'Mercato telematico delle obbligazioni e dei titoli di Stato', 'mot', 'Mercato di Borsa Italiana dove si scambiano titoli di Stato e obbligazioni. L\'app prende da qui i prezzi dei BTP, con circa 15 minuti di ritardo.', '', B + 'mercato-telematico-delle-obbligazioni-e-dei-titoli-di-stato.html'],
    nominale: ['Valore nominale', '', 'nominale', 'Importo che un\'obbligazione rimborsa alla scadenza e su cui si calcolano le cedole. Il prezzo di Borsa è una percentuale del nominale.', '10.000 € nominali a 98,50 costano 9.850 €, più il rateo.', B + 'valore-nominale.html'],
    mult: ['Moltiplicatore prezzo', '', 'moltiplicatore prezzo', 'Numero che trasforma il prezzo di Borsa in euro per ogni unità: 1 per azioni ed ETF, 0,01 per le obbligazioni, che sono quotate in percentuale del nominale.', '', ''],
    cedola: ['Cedola', '', 'cedola|cedole', 'Interesse che un\'obbligazione paga a date fisse, in percentuale del valore nominale. L\'app calcola date e importi dalle condizioni del titolo e toglie l\'imposta per stimare il netto.', '3% l\'anno su 10.000 € nominali, in due volte: 150 € lordi ogni sei mesi.', B + 'cedola.html'],
    dividendo: ['Dividendo', '', 'dividendo|dividendi', 'Parte degli utili che una società, o un ETF a distribuzione, paga a chi possiede il titolo. Quel giorno il prezzo scende di circa altrettanto. Per gli ETF l\'app prevede gli stessi pagamenti degli ultimi 12 mesi.', '', B + 'dividendo.html'],
    stacco: ['Data di stacco', '', 'stacco', 'Primo giorno in cui chi compra non ha più diritto al dividendo: spetta a chi aveva il titolo il giorno prima. I soldi arrivano di solito qualche giorno dopo.', '', B + 'data-ex-dividendo.html'],
    rateo: ['Rateo', '', 'rateo|rateo maturato|valore con rateo', 'Interesse maturato dall\'ultima cedola e non ancora pagato: chi vende lo riceve dal compratore. L\'app usa la cifra dell\'estratto conto o quella scritta da te, non la ricalcola ogni giorno, e la tiene fuori dal valore di mercato.', '', B + 'rateo.html'],
    pmc: ['Prezzo medio e valore di carico', '', 'valore di carico|p.zo medio|prezzo medio|carico', 'Quanto hai pagato in media ogni quota, commissioni di acquisto comprese. Moltiplicato per le quote dà il valore di carico. Vendere riduce le quote, ma non cambia la media.', '10 quote a 10 € e 10 a 12 €: prezzo medio 11 €.', 'https://www.omnicalculator.com/it/finanza/calcolatore-prezzo-medio-di-carico'],
    plus: ['Plusvalenza', '', 'plusvalenze realizzate', 'Guadagno di una vendita: incasso meno prezzo medio di carico e commissioni. "Realizzate" vuol dire che hai già venduto. Qui sono prima delle imposte. Se il numero è negativo si chiama minusvalenza.', '', B + 'plusvalenza.html'],
    imposte: ['Imposte stimate', '', 'imposte stimate', 'Quanto pagheresti vendendo tutto oggi: 26% del guadagno di ogni titolo, 12,5% per titoli di Stato e fondi governativi. L\'app non sottrae le perdite, che non compensano i guadagni degli ETF: con azioni o BTP potresti pagare meno.', '', B + 'plusvalenza.html'],
    bollo: ['Imposta di bollo', '', 'bollo annuo stimato', 'Imposta annua dello 0,2% sul valore dei titoli, di solito trattenuta dalla banca. Si paga anche se sei in perdita. L\'app la stima sul valore di oggi di tutto il portafoglio.', '10.000 € di titoli: 20 € l\'anno.', ''],
    ter: ['TER', 'Total Expense Ratio, indice di spesa complessiva', 'ter|costo annuo degli etf|costo annuo ter|costo annuo', 'Costo annuo di un fondo in percentuale, già tolto poco per volta dal prezzo: non lo paghi a parte. A parità di indice, più basso è meglio. Non comprende gli scambi fatti dal fondo né le tue commissioni.', 'TER 0,20% su 10.000 €: circa 20 € l\'anno.', W + 'Total_expense_ratio'],
    isin: ['ISIN', 'International Securities Identification Number', 'isin', 'Codice di 12 caratteri che identifica un titolo in tutto il mondo. Le prime due lettere sono il Paese dove è registrato. A differenza del ticker è uguale in ogni Borsa.', 'IE all\'inizio vuol dire Irlanda, IT Italia.', W + 'International_Securities_Identification_Number'],
    ticker: ['Ticker, o simbolo', '', 'ticker|simbolo', 'Sigla con cui un titolo è quotato in una Borsa: può cambiare da una Borsa all\'altra. L\'app usa quelle di Yahoo, dove la fine indica la Borsa (.MI Milano, .DE Germania), e "BIT:" più ISIN per Borsa Italiana.', '', E + 'Ticker_symbol'],
    // ---- what is inside, comparison
    sovra: ['Sovrapposizione', '', 'sovrapposizione', 'Quota investita allo stesso modo in due ETF: per ogni società l\'app prende il più piccolo dei due pesi e somma tutto. 0% vuol dire nessuna società in comune, 100% identici.', 'Una società pesa 5% in un ETF e 3% nell\'altro: in comune c\'è il 3%.', ''],
    diver: ['Diversificazione', '', 'diversificazione|diversificare', 'Dividere i soldi tra investimenti che non si muovono sempre insieme, per ridurre le oscillazioni. Contano mercati e società diversi, non il numero di ETF.', '', W + 'Diversificazione_(finanza)'],
    pil: ['PIL', 'Prodotto interno lordo', 'pil', 'Valore di tutto ciò che un Paese produce in un anno. L\'app lo usa per dividere tra i Paesi le vendite che una società indica solo per area, come "Europa".', '', W + 'Prodotto_interno_lordo'],
    bench: ['Benchmark', '', 'benchmark', 'Termine di paragone, di solito un indice o un ETF che lo segue: dice se una scelta semplice avrebbe fatto meglio. In Analisi beta, correlazione e tracking error usano il primo benchmark selezionato.', '', B + 'benchmark.html'],
    // ---- return
    twr: ['TWR', 'Time-Weighted Return, rendimento ponderato nel tempo', 'twr', 'Rendimento degli investimenti, senza l\'effetto di quando versi o prelevi: l\'app moltiplica tra loro i rendimenti di ogni giorno, con i versamenti contati a inizio giornata. Va bene per il confronto con un indice. "Annualizzato" vuol dire riportato a un anno.', '', B + 'time-weigthed-rate-of-return.html'],
    irr: ['IRR', 'Internal Rate of Return, tasso interno di rendimento', 'irr|irr annuo|irr nel periodo', 'Rendimento dei tuoi soldi, che conta date e importi dei versamenti. Più alto è meglio. In Andamento, sotto un anno, è quello del periodo e non annuo. In Analisi usa i versamenti simulati e toglie l\'inflazione, se la imposti.', '', B + 'tasso-interno-di-rendimento.html'],
    contrib: ['Contributo', '', 'contributo', 'Quanto un titolo ha aggiunto o tolto al rendimento di tutto il portafoglio: il suo guadagno diviso per i soldi investiti in media nel periodo. Un titolo piccolo contribuisce poco anche se rende molto.', '', ''],
    ytd: ['YTD', 'Year To Date', '', 'Da inizio anno a oggi. Nelle scelte del periodo 1M, 3M e 6M sono invece gli ultimi uno, tre e sei mesi.', '', ''],
    cagr: ['CAGR', 'Compound Annual Growth Rate, tasso annuo di crescita composto', 'cagr|rendimento medio annuo|rendimento medio annuo (cagr)', 'Rendimento annuo costante che porta dal valore iniziale a quello finale. Più alto è meglio, ma nasconde le oscillazioni lungo la strada. Qui comprende i dividendi e ignora versamenti, imposte, commissioni e inflazione.', 'Da 10.000 a 12.100 € in due anni: 10% l\'anno.', 'https://www.borsaitaliana.it/notizie/sotto-la-lente/cagr-259.htm'],
    extra: ['Extra rendimento', '', 'extra rendimento|extra rendimento annuo', 'CAGR del portafoglio meno CAGR del benchmark, nello stesso periodo. Sopra zero ha reso di più, ma forse rischiando di più.', '', ''],
    infl: ['Inflazione, valori nominali e reali', '', 'inflazione|inflazione annua|nominali', 'Aumento dei prezzi: con gli stessi euro compri meno. Se la imposti, crescita, prelievo e Monte Carlo diventano reali, cioè in euro del primo giorno; le metriche nominali non la tolgono. L\'app usa lo stesso tasso ogni anno.', '', W + 'Inflazione'],
    adj: ['Prezzi rettificati', '', 'prezzi rettificati', 'Prezzi passati corretti come se i dividendi fossero stati reinvestiti, così il rendimento li comprende. Andamento usa invece i prezzi di Borsa e conta i dividendi che hai registrato.', '', ''],
    // ---- risk
    vol: ['Volatilità', '', 'volatilità|volatilità annua', 'Quanto i rendimenti oscillano intorno alla loro media, su base annua. Più bassa vuol dire percorso più regolare. Analisi e Laboratorio usano rendimenti giornalieri, Monte Carlo e frontiera mensili: i numeri possono essere diversi.', '', W + 'Volatilit%C3%A0_(economia)'],
    dd: ['Drawdown', 'discesa dal massimo', 'drawdown|drawdown massimo|max drawdown|drawdown tipico|discesa massima|discesa dal massimo', 'Discesa dal punto più alto toccato fino a quel giorno. Il massimo drawdown è la più profonda del periodo: più vicino a zero è meglio. I versamenti non contano.', 'Da 12.000 a 9.000 €: −25%.', E + 'Drawdown_(economics)'],
    rf: ['Tasso privo di rischio', '', 'tasso privo di rischio', 'Rendimento annuo di un investimento quasi sicuro, come i titoli di Stato a breve. Sharpe e Sortino premiano solo ciò che lo supera. Lo scegli in Analisi e vale anche per Laboratorio e frontiera.', '', B + 'tasso-risk-free.html'],
    sharpe: ['Sharpe', '', 'sharpe', 'Rendimento oltre il tasso privo di rischio, diviso per la volatilità. Più alto è meglio. Di solito si parte dalla media dei rendimenti, qui dal CAGR: viene un po\' più basso che altrove. Solo la frontiera usa le medie mensili.', 'CAGR 7%, tasso 2%, volatilità 10%: 0,50.', B + 'indice-di-sharpe.html'],
    sortino: ['Sortino', '', 'sortino', 'Come lo Sharpe, ma il rischio sono solo i giorni che rendono meno del tasso privo di rischio. Più alto è meglio. L\'app parte dal CAGR e da dati giornalieri: altri siti usano spesso dati mensili e danno numeri diversi.', '', B + 'sortino-index.html'],
    calmar: ['Calmar', '', 'calmar', 'CAGR diviso per il drawdown massimo: quanto ha reso per ogni punto della discesa peggiore. Più alto è meglio. La definizione originale guarda gli ultimi 36 mesi, l\'app tutto il periodo scelto.', 'CAGR 6% e drawdown −30%: 0,20.', E + 'Calmar_ratio'],
    ulcer: ['Indice Ulcer', '', 'indice ulcer', 'Misura insieme quanto sono profonde e lunghe le discese dal massimo: è la radice della media dei loro quadrati, giorno per giorno, perciò le discese grandi pesano di più. Più basso è meglio.', '', W + 'Ulcer_index'],
    upi: ['Rendimento per unità di Ulcer', 'UPI, Ulcer Performance Index, o indice di Martin', 'rendimento per unità di ulcer', 'CAGR oltre il tasso privo di rischio, diviso per l\'indice Ulcer. È come lo Sharpe, ma il rischio sono le discese e non tutte le oscillazioni. Più alto è meglio.', '', W + 'Ulcer_index'],
    beta: ['Beta', '', 'beta', 'Quanto si muove il portafoglio quando si muove il benchmark: 1 altrettanto, 0,5 la metà, sopra 1 di più. Non dice se rende meglio. L\'app usa rendimenti settimanali.', 'Beta 0,8 e benchmark −10%: di solito circa −8%.', B + 'beta.html'],
    corr: ['Correlazione', '', 'correlazione', 'Va da −1 a 1: 1 vuol dire che due rendimenti si muovono sempre insieme, 0 nessun legame, −1 al contrario. Valori bassi aiutano a diversificare. È settimanale contro il benchmark, mensile tra i tuoi titoli.', '', B + 'correlazione.html'],
    te: ['Tracking error', '', 'tracking error', 'Quanto varia la differenza tra il portafoglio e il benchmark, su base annua, con rendimenti settimanali. Basso vuol dire che lo segue da vicino, non che è migliore. Alcune fonti chiamano così la differenza stessa.', '', B + 'tracking-error.html'],
    ir: ['Information ratio', '', 'information ratio', 'Extra rendimento annuo diviso per il tracking error: quanto ha reso in più per ogni punto di distanza dal benchmark. Più alto è meglio; sotto zero ha reso meno del benchmark.', '', B + 'information-ratio.html'],
    quota: ['Quota di rischio', '', 'quota di rischio', 'Parte delle oscillazioni del portafoglio che viene da un titolo: contano il suo peso, quanto oscilla e quanto si muove con gli altri. Le quote sommano a 100%. L\'app usa rendimenti mensili.', '', ''],
    stress: ['Scenari di stress', '', 'scenari storici di stress', 'Prova di resistenza: quanto avrebbe reso il portafoglio di oggi in periodi famosi, tra due date fisse. Non è la perdita peggiore possibile.', '', ''],
    // ---- methods
    backtest: ['Backtest', '', 'backtest', 'Calcolo di come sarebbero andati nel passato i pesi di oggi, senza imposte né commissioni. Non prevede il futuro, e tende all\'ottimismo: spesso si possiedono titoli che sono già saliti.', '', E + 'Backtesting'],
    reb: ['Ribilanciamento', '', 'ribilanciamento|ribilanciamenti', 'Riportare i pesi a quelli scelti, vendendo ciò che è cresciuto e comprando il resto. "A soglia" lo fa solo quando un peso esce dalla più stretta delle due soglie. "Compra e tieni" non lo fa mai.', 'Peso 10%, soglie 5 punti e 25% del peso: scatta sotto 7,5% o sopra 12,5%.', E + 'Rebalancing_investments'],
    proxy: ['Proxy', '', 'proxy|proxy storico', 'Strumento simile usato per gli anni in cui un titolo non esisteva ancora, per esempio un fondo più vecchio sullo stesso mercato. Allunga lo storico, ma lo rende approssimato.', '', ''],
    log: ['Scala logaritmica', '', 'scala logaritmica', 'Scala in cui distanze uguali sono percentuali uguali, non euro uguali. Utile sui periodi lunghi, dove la scala normale schiaccia i primi anni.', 'Da 1.000 a 2.000 € è alto come da 10.000 a 20.000 €.', W + 'Scala_logaritmica'],
    rolling: ['Rolling, o finestre mobili', '', 'rolling|finestre mobili|partenze', 'Invece di una sola data, l\'app prova come partenza ogni giorno di Borsa e tiene l\'investimento per la stessa durata: il risultato non dipende da un giorno fortunato. Partenze vicine si somigliano, quindi non sono prove indipendenti.', '', ''],
    mediana: ['Mediana', '', 'mediana|mediana finale', 'Valore a metà: metà dei casi è più alta e metà più bassa. A differenza della media, pochi casi estremi non la spostano.', 'Tra 1, 2 e 9 la mediana è 2, la media 4.', W + 'Mediana_(statistica)'],
    perc: ['Percentile', '', 'fascia di|fascia scura|la fascia|10% peggiori sotto|scenario sfavorevole (5%)', 'Valore sotto cui cade una certa parte dei casi: al 5° percentile solo 5 su 100 vanno peggio. Le fasce vanno dal 10° al 90° nella crescita rolling, dal 5° al 95° e dal 25° al 75° nel Monte Carlo.', '', W + 'Quantile'],
    swr: ['Prelievo sostenibile', '', 'prelievo sostenibile|prelievo annuo sicuro|prelievo', 'Quota del capitale iniziale spendibile ogni anno, finendo i soldi alla fine. Si preleva a inizio anno e la cifra cresce con l\'inflazione impostata. "Sicuro" vale per la partenza passata peggiore, "mediano" per quella centrale. Tasse escluse.', '4% su 100.000 €: 4.000 € l\'anno.', E + 'Trinity_study'],
    mc: ['Monte Carlo', '', 'monte carlo', 'Simula molti futuri con rendimenti a caso, simili a quelli passati: mostra quanto può variare il risultato, non cosa succederà. Qui sono 5.000 percorsi mensili, senza tasse né commissioni.', '', W + 'Metodo_Monte_Carlo'],
    boot: ['Bootstrap', '', 'bootstrap', 'Costruisce ogni futuro pescando a caso pezzi di storia vera. L\'app pesca blocchi di 6 mesi di fila, per conservare i periodi buoni e quelli cattivi. Non può inventare crisi mai viste.', '', W + 'Bootstrap_(statistica)'],
    param: ['Metodo parametrico, o lognormale', '', 'parametrico|lognormali', 'Simula rendimenti a caso con la media e la volatilità che scrivi, o con quelle storiche. "Lognormale" vuol dire che il valore non va mai sotto zero. Il risultato centrale rende meno della media scritta. Sottovaluta le crisi improvvise.', '', W + 'Distribuzione_lognormale'],
    front: ['Frontiera efficiente', '', 'frontiera efficiente', 'Combinazioni che, per ogni livello di rischio, avrebbero reso di più. Più sei sotto la linea, più c\'era di meglio a pari rischio. Qui il rendimento è la media aritmetica, un po\' più alta del CAGR di Analisi.', '', W + 'Frontiera_dei_portafogli'],
    ricamp: ['Frontiera ricampionata', '', 'frontiera ricampionata', 'Versione più prudente della frontiera: l\'app rimescola il passato molte volte, a blocchi di 6 mesi, trova ogni volta i pesi migliori e ne fa la media. I pesi sono meno estremi.', '', E + 'Resampled_efficient_frontier'],
    // ---- files
    csv: ['CSV', 'Comma-Separated Values', '', 'File di testo con una tabella, una riga per volta. Si apre con Excel e simili. L\'app lo usa per caricare ordini e composizioni e per scaricare i movimenti.', '', W + 'Comma-separated_values'],
    json: ['JSON', 'JavaScript Object Notation', '', 'File di testo per scambiare dati tra programmi. L\'app lo usa per il backup: non serve aprirlo, basta conservarlo e ricaricarlo.', '', W + 'JavaScript_Object_Notation'],
  };
  const $ = id => document.getElementById(id), esc = s => s.replace(/[&<>"]/g, c => `&#${c.charCodeAt(0)};`);
  const KEY = new Map(Object.entries(T).flatMap(([k, t]) => t[2].split('|').filter(Boolean).map(w => [w, k])));
  const RE = new RegExp(`(?<![\\p{L}\\d])(${[...KEY.keys()].sort((a, b) => b.length - a.length).map(w => w.replace(/[.()]/g, '\\$&')).join('|')})(?![\\p{L}\\d])`, 'iu');

  // ---- words that open the explanation. Call mark after drawing: it adds only what is missing, once for each box
  const IN = 'h2, h3, h4, p, li, dt, dd small, label, th, #b-metrics td:first-child, #lab-metrics td:first-child';
  const OUT = 'a, button, select, textarea, summary, .name, .tag, .tick, .checks, .drop, .plot, .due, .adm, #ribbon, #imp-out, #fr-notes li, #b-warn p, #dlg-gloss, #dlg-term, #dlg-custom', BOX = 'details, .card, .facts, dialog, .view';
  function link(k, text) { // a link and not a button: inside a label a button would take the place of the field
    const a = document.createElement('a'); a.href = '#'; a.dataset.g = k; a.className = text ? 'term' : 'term q'; a.textContent = text || '?';
    a.setAttribute('role', 'button'); a.setAttribute('aria-haspopup', 'dialog'); if (!text) a.setAttribute('aria-label', 'Che cos\'è: ' + T[k][0]);
    return a;
  }
  function mark(root) {
    // sort buttons and check boxes keep their own click: a "?" next to them
    root.querySelectorAll('button.th, .tick').forEach(b => { const m = RE.exec(b.textContent); if (m && !b.nextElementSibling?.matches('.q')) b.after(link(KEY.get(m[0].toLowerCase()))) });
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT), found = [];
    while (w.nextNode()) { const n = w.currentNode, p = n.parentElement; if (RE.test(n.data) && p.closest(IN) && !p.closest(OUT)) found.push(n) }
    found.forEach(n => {
      const box = n.parentElement.closest(BOX);
      if (n.parentElement.matches('label')) { const s = document.createElement('span'); n.replaceWith(s); s.append(n) } // labels are grids: keep the text on one line
      for (let m; (m = RE.exec(n.data));) {
        const k = KEY.get(m[0].toLowerCase()), word = n.splitText(m.index); n = word.splitText(m[0].length);
        if (![...(box || document).querySelectorAll(`[data-g="${k}"]`)].some(a => a.closest(BOX) === box)) word.replaceWith(link(k, word.data));
      }
    });
  }

  // ---- explanation next to the word (at the bottom on phones), and the whole list
  const site = u => u.startsWith(E) ? 'Wikipedia, in inglese' : u.startsWith(W) ? 'Wikipedia' : u.includes('borsaitaliana') ? 'Borsa Italiana' : 'Omni Calculator';
  const body = ([, full, , text, ex, url]) => `${full ? `<p class="muted small">${esc(full)}</p>` : ''}<p>${esc(text)}</p>${ex ? `<p><b>Esempio:</b> ${esc(ex)}</p>` : ''}${url ? `<p><a href="${esc(url)}" target="_blank" rel="noopener noreferrer">Approfondisci (${site(url)})<span class="sr">, si apre in una nuova scheda</span></a></p>` : ''}`;
  let from = null;
  function show(a) {
    const d = $('dlg-term'), r = a.getBoundingClientRect(), k = a.dataset.g; from = a;
    $('gl-name').textContent = T[k][0]; $('gl-text').innerHTML = body(T[k]); d.style.cssText = ''; d.showModal();
    if (innerWidth <= 760) return;
    const under = r.bottom + 6, fits = under + d.offsetHeight < innerHeight - 8;
    d.style.left = Math.max(8, Math.min(r.left, innerWidth - d.offsetWidth - 16)) + 'px'; d.style.top = (fits ? under : Math.max(8, r.top - d.offsetHeight - 6)) + 'px';
  }
  function filter() {
    const q = $('gl-find').value.trim().toLowerCase(), all = [...$('gl-list').children]; let n = 0;
    all.forEach(d => { d.hidden = !d.textContent.toLowerCase().includes(q); n += !d.hidden });
    all.forEach(d => d.open = !!q && !d.hidden && n <= 3);
    $('gl-count').textContent = n === 1 ? '1 termine' : n ? n + ' termini' : 'Nessun termine trovato';
  }
  function all() {
    if (!$('gl-list').children.length) $('gl-list').innerHTML = Object.values(T).sort((a, b) => a[0].localeCompare(b[0], 'it', {numeric: true})).map(t => `<details><summary>${esc(t[0])}</summary>${body(t)}</details>`).join('');
    $('gl-find').value = ''; filter(); $('dlg-gloss').showModal();
  }
  document.addEventListener('click', e => {
    const a = e.target.closest('[data-g]'), g = e.target.closest('[data-gloss]');
    if (a) { e.preventDefault(); show(a) }
    if (g) { g.closest('dialog')?.close(); all() }
  });
  document.addEventListener('keydown', e => { if (e.key === ' ' && e.target.matches?.('[data-g]')) { e.preventDefault(); show(e.target) } });
  $('gl-find').oninput = filter; $('gl-close').onclick = () => $('dlg-gloss').close(); $('gl-ok').onclick = () => $('dlg-term').close();
  // prices refresh every minute and draw the words again: the focus goes back to the new one
  $('dlg-term').addEventListener('close', () => { if (from && !from.isConnected) document.querySelector(`.view.on [data-g="${from.dataset.g}"]`)?.focus() });
  return {mark, terms: T};
})();
