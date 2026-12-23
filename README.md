# Portafoglio

App web per tracciare un portafoglio di ETF, azioni e obbligazioni, confrontarlo con i benchmark e fare simulazioni.

- **Riepilogo**: valore di mercato con prezzi Yahoo Finance (circa 15 minuti di ritardo, aggiornamento automatico ogni 60 s), guadagno o perdita, variazione del giorno, rateo, allocazione per area, regione e classe.
- **Strategia** (nel Riepilogo): pesi desiderati per regione, scarto da quelli attuali e correzione in € e quote. Se ne possono salvare più versioni, anche copiandole, e confrontarle nel backtest. Le obbligazioni tenute a scadenza possono avere un prezzo fisso.
- **Personalizza**: ogni pagina ha riquadri da mostrare, nascondere, allargare e riordinare; si scelgono colonne, indicatori, metriche, tema, colore, spaziatura e pagina iniziale. L'occhio in alto nasconde gli importi. Le scelte restano nel browser del dispositivo.
- **Riepilogo, strumenti**: striscia dei pesi attuali e desiderati, netto stimato dopo le imposte (26%, titoli di Stato 12,5%, modificabili per titolo; le perdite non compensano), costo annuo degli ETF, prossime cedole e dividendi stimati, piano di acquisto con nuova liquidità senza vendere.
- **Esposizione**: composizione reale del portafoglio per paese, regione, area, settore e singola società, con o senza obbligazioni. Xtrackers: file giornaliero dell'emittente; ETF sintetici: indice; altri: file caricato a mano o stima dall'indice.
- **Andamento**: andamento reale ricostruito dai movimenti; periodi 1M, 3M, 6M, YTD, 1 anno, 3 anni, tutto o date a scelta; TWR, guadagno in €, drawdown, contributo di ogni titolo, riepilogo mensile e annuale, confronto con un benchmark.
- **Analisi**: backtest dei pesi attuali con o senza ribilanciamento, contro benchmark predefiniti o un simbolo a scelta; CAGR, volatilità, Sharpe, Sortino, max drawdown, beta, tracking error, rendimenti annuali, finestre mobili da 1 a 20 anni con una partenza ogni mese, griglia anno di entrata per anno di uscita, scenari di stress storici, matrice di correlazione.
- **Simulazioni**: laboratorio per cambiare i pesi e confrontare con l'allocazione attuale; Monte Carlo (bootstrap dei mesi storici o parametrico) con versamenti mensili e inflazione.
- **Titoli e movimenti**: aggiungi, modifica o elimina titoli e movimenti (acquisti, vendite, dividendi e cedole), caricamento dei file del broker, prezzi manuali per le obbligazioni, backup e ripristino in JSON, esportazione CSV.

## Avvio in locale (Windows)

Doppio clic su `avvia.bat`, oppure:

```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8765
```

e apri http://127.0.0.1:8765. In locale non c'è login e l'app risponde solo a questo computer.

## Caricare i movimenti

In "Titoli e movimenti" trascina i file del broker (Excel, CSV o PDF con testo). L'app riconosce:

- **ordini eseguiti** ("Monitor"): colonne Titolo, Segno, Quantità eseguita, Prezzo medio, Data. Gli ordini già presenti vengono saltati, quindi puoi caricare più file da 30 giorni anche se si sovrappongono;
- **portafoglio** ("Portafoglio di sintesi"): da qui ricava il **saldo iniziale**, cioè le posizioni all'inizio dello storico (1° gennaio, modificabile), tolti gli ordini noti. Se poi aggiungi ordini più vecchi, il saldo si riduce da solo e il totale resta quello del broker.

Prima di salvare c'è sempre un'anteprima, dove puoi cambiare il contenuto di ogni colonna, il tipo di file e la riga delle intestazioni: così si caricano anche file di altri broker. Le date sono lette come giorno/mese/anno o AAAA-MM-GG. Ogni movimento si può anche inserire, modificare o eliminare a mano.

## Dati

In locale tutto sta in `data/`, che è **escluso da git**. Il repository contiene solo il codice: nessun portafoglio, nessun dato personale, nessuna chiave. `.env.example` è un modello con valori finti; i valori veri vanno in `.env.firebase`, anch'esso escluso.

## Versione online (gratuita)

- **Firebase**, piano Spark: login con Google e archivio Firestore. Ogni utente ha un documento privato, protetto da `firestore.rules`.
- **Render**, piano free: esegue il server Python. Dopo 15 minuti senza visite si spegne e al primo accesso impiega circa un minuto a ripartire.

Il server non ha chiavi segrete: verifica il token di chi accede e usa quello stesso token per leggere Firestore. Entrano solo le email in `ALLOWED_EMAILS`.

1. Nella console Firebase: attiva **Authentication → Google**, crea il database **Firestore** in modalità produzione e incolla `firestore.rules` nella scheda Regole.
2. Copia `.env.example` in `.env.firebase` e inserisci i tuoi valori. Prova in locale con `avvia-firebase.bat`.
3. Su Render: **New → Blueprint**, scegli il repository (legge `render.yaml`) e inserisci le variabili richieste.
4. In Firebase, **Authentication → Impostazioni → Domini autorizzati**: aggiungi l'indirizzo `....onrender.com` (e `localhost`, se manca).
5. Per portare online i dati locali: "Scarica backup" in locale, "Ripristina backup" online.

## Sviluppo

```
.venv\Scripts\python -m pip install pytest
.venv\Scripts\python -m pytest
```

I messaggi dei commit seguono la convenzione di semantic-release (Conventional Commits): `feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`…

## Note

- Le obbligazioni (es. BTP) non hanno quotazioni su Yahoo: hanno il prezzo manuale (in % del nominale) e un ETF proxy (predefinito `IITB.MI`) per il backtest.
- Per gli ETF nati da poco, lo storico del backtest si allunga con una catena di proxy (automatica per regione, oppure indicata a mano nel campo "Proxy storico extra", es. `EIMI.MI`). Prima del 2008 circa si usano fondi USA sugli stessi mercati convertiti in euro (fino al 1996 per un portafoglio con tutte le regioni), un MSCI World con dividendi stimati all'1,5% annuo e, per i titoli di Stato, un indice calcolato dai rendimenti a 10 anni (FRED). I salti di prezzo che il mercato di riferimento non conferma vengono corretti e contati nella pagina.
- I dati di Yahoo Finance sono gratuiti e non ufficiali: vanno bene per l'analisi personale, non per operare.
