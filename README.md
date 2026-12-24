# Portafoglio

App web per tracciare un portafoglio di ETF, azioni e obbligazioni, confrontarlo con i benchmark e fare simulazioni.

- **Riepilogo**: valore di mercato con prezzi Yahoo Finance (circa 15 minuti di ritardo, aggiornamento automatico ogni 60 s in locale, ogni 15 minuti online), guadagno o perdita, variazione del giorno, rateo, allocazione per area, regione e classe.
- **Strategia** (nel Riepilogo): pesi desiderati per regione, scarto da quelli attuali e correzione in € e quote. Se ne possono salvare più versioni, anche copiandole, e confrontarle nel backtest. Le obbligazioni tenute a scadenza possono avere un prezzo fisso.
- **Incassi**: cedole e dividendi degli ultimi 12 mesi da confermare con data e importo netto (registra solo il denaro ricevuto, nessun acquisto) e quelli previsti.
- **Copia automatica**: in modalità locale, a ogni avvio, una copia al giorno del database in `data/backup/` (le ultime 10).
- **Pagine personali**: testi, tabelle e grafici salvati tra i dati dell'utente (`settings`, chiave `pages`), mostrati come schede aggiuntive. Seguono il backup e non fanno parte del codice.
- **Personalizza**: ogni pagina ha riquadri da mostrare, nascondere, allargare e riordinare; si scelgono colonne, indicatori, metriche, tema, colore, spaziatura e pagina iniziale. L'occhio in alto nasconde gli importi. Le scelte restano nel browser del dispositivo.
- **Riepilogo, strumenti**: striscia dei pesi attuali e desiderati, netto stimato dopo le imposte (26%, titoli di Stato 12,5%, modificabili per titolo; le perdite non compensano), costo annuo degli ETF, prossime cedole e dividendi stimati, piano di acquisto con nuova liquidità senza vendere.
- **Esposizione**: composizione reale del portafoglio per paese, regione, area, settore e singola società, con o senza obbligazioni. Xtrackers: file giornaliero dell'emittente; ETF sintetici: indice; altri: file caricato a mano o stima dall'indice.
- **Andamento**: andamento reale ricostruito dai movimenti; periodi 1M, 3M, 6M, YTD, 1 anno, 3 anni, tutto o date a scelta; TWR, guadagno in €, drawdown, contributo di ogni titolo, riepilogo mensile e annuale, confronto con un benchmark.
- **Analisi**: backtest dei pesi attuali con o senza ribilanciamento, contro benchmark predefiniti o un simbolo a scelta; CAGR, volatilità, Sharpe, Sortino, max drawdown, beta, tracking error, rendimenti annuali, finestre mobili da 1 a 20 anni con una partenza ogni giorno di borsa, crescita media o tipica del capitale su tutte le partenze, griglia anno di entrata per anno di uscita, scenari di stress storici, matrice di correlazione.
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

- **Firebase**, piano Spark: login con Google e archivio Firestore. Ogni utente ha i propri documenti, cifrati e protetti da `firestore.rules`; a ogni modifica si riscrivono solo le tabelle cambiate.
- **Render**, piano free: esegue il server Python. Dopo 15 minuti senza visite si spegne e al primo accesso impiega circa un minuto a ripartire.

Il server verifica il token di chi accede e usa quello stesso token per leggere Firestore. Entra solo chi ha un documento attivo nella raccolta `allowed`. Ogni 5 minuti controlla che l'account non sia disattivato o revocato; dopo 30 giorni chiede di nuovo il login.

1. Nella console Firebase: attiva **Authentication → Google** (e nessun altro metodo), crea il database **Firestore** in modalità produzione e incolla `firestore.rules` nella scheda Regole.
2. Nella scheda Dati crea a mano il primo amministratore: raccolta `allowed`, ID documento = la tua email Google in minuscolo (es. `nome@example.com`), campi di tipo stringa `role` = `admin` e `status` = `active`. Gli altri utenti si aggiungono poi dall'app.
3. Crea la chiave dei dati: `python -c "import base64, os; print(base64.b64encode(os.urandom(32)).decode())"`. **Tienine una copia fuori da Render**, per esempio in un gestore di password: se la perdi o la cambi, i dati salvati non si possono più leggere.
4. Copia `.env.example` in `.env.firebase` e inserisci i tuoi valori. Prova in locale con `avvia-firebase.bat`.
5. Su Render: **New → Blueprint**, scegli il repository (legge `render.yaml`) e inserisci le variabili richieste.
6. In Firebase, **Authentication → Impostazioni → Domini autorizzati**: aggiungi l'indirizzo `....onrender.com` (e `localhost`, se manca).
7. Per portare online i dati locali: "Scarica backup" in locale, "Ripristina backup" online.

| Variabile | Contenuto |
|---|---|
| `FIREBASE_PROJECT_ID` | ID del progetto; se manca l'app parte in modalità locale |
| `FIREBASE_API_KEY` | identificativo web pubblico di Firebase, non è un segreto |
| `FIREBASE_AUTH_DOMAIN` | facoltativa, predefinita `<progetto>.firebaseapp.com` |
| `DATA_KEY` | **segreta**: chiave che cifra i dati; se manca il server non parte |

### Utenti e amministratori

Ogni documento `allowed/{email}` ha `role` (`user` o `admin`), `status` (`active` o `blocked`) e, se serve, `daily` (numero intero da 1 a 5.000: limite di chiamate al giorno di quell'account). Un amministratore può aggiungere, bloccare e rimuovere utenti, cambiarne il limite e azzerare il conteggio del giorno. Non può vedere i portafogli degli altri, né bloccare, declassare o rimuovere se stesso. Le modifiche fatte dall'app valgono subito, quelle fatte nella console Firebase entro 5 minuti. Rimuovere un utente toglie l'accesso ma non cancella i suoi dati.

### Titoli non ancora supportati

Se un utente inserisce un titolo con un ISIN di cui l'app non trova il prezzo, nella raccolta `tickets` nasce una segnalazione **anonima**: contiene solo ISIN, stato, numero di tentativi, date ed eventuale simbolo, mai chi l'ha chiesto né importi. Ogni utente può farne 20 al giorno.

Quando un amministratore apre l'app, le segnalazioni aperte vengono ritentate (al massimo 10 per volta, ognuna non più di una volta ogni 20 ore): se si trova un simbolo con una quotazione la segnalazione è chiusa e chi inserisce poi quell'ISIN riceve il simbolo; dopo tre tentativi falliti passa all'amministratore, che può indicare il simbolo a mano, riaprirla o eliminarla. Non c'è un processo automatico: se nessun amministratore apre l'app non si ritenta nulla. Un simbolo trovato da solo può essere sbagliato: conviene controllarlo nel pannello.

Dopo un aggiornamento dell'app **ripubblica `firestore.rules`** nella console Firebase, altrimenti le segnalazioni non funzionano.

### Cosa protegge la cifratura

Ogni utente ha una chiave diversa, ricavata da `DATA_KEY`. Chi legge solo Firestore (una regola sbagliata, una copia del database, la console Firebase) vede dati illeggibili; restano visibili email ammesse, ISIN segnalati (senza dire da chi), ID utente, nomi delle tabelle, dimensioni e date di modifica.

**Non** protegge da chi controlla il server o l'account Render: il server deve decifrare i dati per fare i calcoli e lì c'è anche la chiave. Non protegge nemmeno se qualcuno entra nell'account Google dell'utente. Usa la verifica in due passaggi su Google, Render e GitHub. Il backup in JSON scaricato dall'app non è cifrato.

### Limiti contro gli abusi

Solo online, il server limita le richieste per non consumare i piani gratuiti:

| Chi | Al minuto | Al giorno |
|---|---|---|
| Indirizzo IP, chiamate `/api` senza un accesso valido | 10 | 100 |
| Indirizzo IP, pagina e file | 60 | – |
| Account, da qualsiasi indirizzo | 60 | 1.000, oppure `daily` |
| Account, `/api/me` e pannello amministratore (conteggio separato) | 30 | 300 |

Oltre il limite risponde 429. Finite le chiamate del giorno, l'utente deve aspettare la mezzanotte UTC o chiedere a un amministratore di sbloccarlo; un amministratore può sempre sbloccare anche se stesso. Ogni risposta riporta `X-Quota-Used` e `X-Quota-Limit`.

Aprire la pagina costa 6 chiamate, visitare tutte le sezioni circa 20, una scheda aperta tutto il giorno con un aggiornamento ogni 15 minuti da 100 a 300. Il conteggio avviene prima di leggere Firestore. Di solito una chiamata costa 2 letture Firestore, qualcuna in più dopo un riavvio o un salvataggio: con 1.000 chiamate a testa le 50.000 letture gratuite al giorno bastano per circa 20 utenti che le usano tutte.

I contatori sono in memoria: ripartono da zero quando il server si riavvia. Il limite per indirizzo rallenta un abuso, ma non ferma chi usa molti indirizzi, e non vale per chi interroga Firestore direttamente: le regole negano i dati, ma con un account Google qualsiasi si possono consumare letture. Senza un metodo di pagamento registrato i servizi vengono sospesi fino al rinnovo del limite, senza addebiti. I valori si cambiano all'inizio di `app/cloud.py`.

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
