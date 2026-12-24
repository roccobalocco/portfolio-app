# Portafoglio

App web per tracciare un portafoglio di ETF, azioni e obbligazioni, confrontarlo con i benchmark e fare simulazioni.

- **Riepilogo**: valore di mercato con prezzi Yahoo Finance (circa 15 minuti di ritardo, aggiornamento automatico ogni 60 s in locale, ogni 15 minuti online), guadagno o perdita, variazione del giorno, rateo, allocazione per area, regione e classe.
- **Strategia** (nel Riepilogo): pesi desiderati per regione, scarto da quelli attuali e correzione in € e quote. Se ne possono salvare più versioni, anche copiandole, e confrontarle nel backtest. Le obbligazioni tenute a scadenza possono avere un prezzo fisso.
- **Incassi**: cedole e dividendi degli ultimi 12 mesi da confermare con data e importo netto (registra solo il denaro ricevuto, nessun acquisto) e quelli previsti.
- **Copia automatica**: in modalità locale, a ogni avvio, una copia al giorno del database in `data/backup/` (le ultime 10).
- **Pagine personali**: testi, tabelle e grafici salvati tra i dati dell'utente (`settings`, chiave `pages`), mostrati come schede aggiuntive. Seguono il backup e non fanno parte del codice.
- **Personalizza**: ogni pagina ha riquadri da mostrare, nascondere, allargare e riordinare; si scelgono colonne, indicatori, metriche, tema, colore, spaziatura e pagina iniziale. L'occhio in alto nasconde gli importi. Le scelte restano nel browser del dispositivo.
- **Menu**: Riepilogo, Andamento, Analisi ed Esposizione sono sempre a un clic; "Altre pagine" raccoglie Simulazioni, Movimenti, le pagine personali e Admin; "Menu" raccoglie condivisione, backup, Personalizza, glossario, informazioni e account.
- **Riepilogo, strumenti**: striscia dei pesi attuali e desiderati, netto stimato dopo le imposte (26%, titoli di Stato 12,5%, modificabili per titolo; le perdite non compensano), costo annuo degli ETF, prossime cedole e dividendi stimati, piano di acquisto con nuova liquidità senza vendere.
- **Esposizione**: composizione reale del portafoglio per paese, regione, area, settore e singola società, con o senza obbligazioni. Xtrackers: file giornaliero dell'emittente; ETF sintetici: indice; altri: file caricato a mano o stima dall'indice.
- **Andamento**: andamento reale ricostruito dai movimenti; periodi 1M, 3M, 6M, YTD, 1 anno, 3 anni, tutto o date a scelta; TWR, guadagno in €, drawdown, contributo di ogni titolo, riepilogo mensile e annuale, confronto con un benchmark.
- **Analisi**: backtest dei pesi attuali con o senza ribilanciamento, contro benchmark predefiniti o un simbolo a scelta; CAGR, volatilità, Sharpe, Sortino, max drawdown, beta, tracking error, rendimenti annuali, finestre mobili da 1 a 20 anni con una partenza ogni giorno di borsa, crescita media o tipica del capitale su tutte le partenze, griglia anno di entrata per anno di uscita, scenari di stress storici, matrice di correlazione.
- **Simulazioni**: laboratorio per cambiare i pesi e confrontare con l'allocazione attuale; Monte Carlo (bootstrap dei mesi storici o parametrico) con versamenti mensili e inflazione.
- **Titoli e movimenti**: aggiungi, modifica o elimina titoli e movimenti (acquisti, vendite, dividendi e cedole), caricamento dei file del broker, prezzi manuali per le obbligazioni, backup e ripristino in JSON, esportazione CSV.
- **Condividi**: crea un file CSV del proprio portafoglio da dare a un'altra persona (vedi "Condividere il portafoglio").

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

## Primo accesso e portafoglio di esempio

Un account senza titoli né movimenti vede una volta sola un breve benvenuto: può caricare un portafoglio di esempio oppure inserire i propri dati (file del broker, a mano, backup). La risposta è salvata tra i dati dell'utente, quindi vale su ogni dispositivo. Il benvenuto si rivede da "Personalizza".

L'esempio è un classico 60% paesi sviluppati, 20% paesi emergenti, 20% titoli di Stato in euro, con tre ETF noti e circa 1.000 € al mese di acquisti inventati dal 2024 al 2026, ai prezzi di chiusura reali di Yahoo Finance letti il 24/12/2026 (`app/demo.json`, ricreato da `python -m scripts.demo`). **Non è un consiglio.**

Finché è caricato una striscia lo ricorda in ogni pagina, i nomi dei titoli finiscono con "(esempio)" e il server rifiuta di aggiungere o cambiare titoli e movimenti: l'esempio e i dati veri non si mescolano mai. Per usare i propri dati si conferma una volta "Elimina l'esempio"; ciò che si stava inserendo non va perso.

## Condividere il portafoglio

"Condividi" (in "Titoli e movimenti", sul telefono anche in "Altro") prepara un file CSV che si apre con Excel. Prima di scaricarlo o inviarlo si vede tutto il contenuto; l'app non pubblica nulla e non crea link.

- **Solo composizione** (predefinito): nome, ISIN, simbolo, classe, area, regione, strumento e peso. I pesi sono in percentuale intera di proposito: gli ETF si comprano a pezzi interi e hanno prezzi pubblici, quindi con i decimali spesso si può risalire agli importi. Con portafogli di poche migliaia di euro anche la percentuale intera restringe le possibilità.
- **Con importi**: aggiunge quantità, valore e costo.

Non ci sono mai date, note, desiderate, pagine personali o dati dell'account. "Carica dal broker" rifiuta questo file, così i titoli di un altro non entrano tra i propri movimenti.

"Storia in immagini", nella stessa finestra, racconta l'anno in corso, gli ultimi 12 mesi o tutto lo storico in al massimo 8 schede verticali (1080x1920) da salvare o inviare una per una: rendimento, confronto con l'MSCI World, mesi e titoli migliori e peggiori, mesi con acquisti, paesi e società, riepilogo. I numeri sono quelli di "Andamento" ed "Esposizione"; se i dati mancano o lo storico è troppo corto la scheda non c'è.

- Gli importi partono **sempre nascosti** (percentuali e conteggi, pesi in percentuale intera anche nel disegno); si possono nascondere anche i nomi dei titoli. L'immagine è disegnata nel browser ed è identica a quella che si vede: niente viene caricato.
- Prova nel browser con dati inventati (serve Playwright): `python tests/browser_wrapped.py .venv/Scripts/python.exe cartella-immagini`.

## Dati

In locale tutto sta in `data/`, che è **escluso da git**. Il repository contiene solo il codice: nessun portafoglio, nessun dato personale, nessuna chiave. `.env.example` è un modello con valori finti; i valori veri vanno in `.env.firebase`, anch'esso escluso.

## Versione online (gratuita)

- **Firebase**, piano Spark: login con Google o con e-mail e password, archivio Firestore. Ogni utente ha i propri documenti, cifrati e protetti da `firestore.rules`; a ogni modifica si riscrivono solo le tabelle cambiate.
- **Render**, piano free: esegue il server Python. Dopo 15 minuti senza visite si spegne e al primo accesso impiega circa un minuto a ripartire.

Il server verifica il token di chi accede e usa quello stesso token per leggere Firestore. Entra solo chi ha un documento attivo nella raccolta `allowed`. Ogni 5 minuti controlla che l'account non sia disattivato o revocato; dopo 30 giorni chiede di nuovo il login.

1. Nella console Firebase: attiva **Authentication → Google** (il login con password è facoltativo: vedi "Account e password"), crea il database **Firestore** in modalità produzione e incolla `firestore.rules` nella scheda Regole.
2. Nella scheda Dati crea a mano il primo amministratore: raccolta `allowed`, ID documento = la tua email in minuscolo (es. `nome@example.com`), campi di tipo stringa `role` = `admin` e `status` = `active`. Gli altri utenti si aggiungono poi dall'app.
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
| `PASSWORD_LOGIN` | facoltativa: `1` mostra anche il login con e-mail e password; se manca si entra solo con Google |
| `DATA_KEY` | **segreta**: chiave che cifra i dati; se manca il server non parte |
| `PRIVACY_NAME`, `PRIVACY_EMAIL` | nome e contatto del titolare del trattamento, mostrati a tutti nell'informativa; se ne manca uno l'uso senza account è spento |

### Usare l'app senza account

Con `PRIVACY_NAME` e `PRIVACY_EMAIL` la pagina iniziale offre "Prova senza account". Il portafoglio sta solo nel browser (IndexedDB): a ogni chiamata il browser lo manda a `/api/guest`, il server lo controlla, calcola su un database in memoria e restituisce le tabelle cambiate. Non salva nulla, non usa Firebase e non scrive i dati nei log. Restano in cache solo prezzi e composizioni pubbliche, per simbolo.

Chi cancella i dati del browser perde il portafoglio: l'app invita a scaricare il backup, che serve anche per passare a un account. Prima di entrare, con o senza account, bisogna spuntare le due caselle (informativa e condizioni d'uso). Se cambi uno dei due testi in modo importante, aggiorna la sua data in `web/versions.json`: l'app li farà accettare di nuovo.

### Utenti e amministratori

Ogni documento `allowed/{email}` ha `role` (`user` o `admin`), `status` (`active` o `blocked`) e, se serve, `daily` (numero intero da 1 a 5.000: limite di chiamate al giorno di quell'account). Un amministratore può aggiungere, bloccare e rimuovere utenti, cambiarne il limite e azzerare il conteggio del giorno. Non può vedere i portafogli degli altri, né bloccare, declassare o rimuovere se stesso. Le modifiche fatte dall'app valgono subito, quelle fatte nella console Firebase entro 5 minuti. Rimuovere un utente toglie l'accesso ma non cancella i suoi dati.

### Account e password

Dal pulsante **Account** ognuno vede come entra, cambia o aggiunge la password, esce ed elimina il proprio account. Le password le gestisce Firebase: non passano mai dal server dell'app. Di base si entra **solo con Google** e la pagina non mostra le password.

Per attivare anche e-mail e password metti `PASSWORD_LOGIN=1` tra le variabili e, nella console Firebase:

1. **Authentication → Metodo di accesso**: attiva **Email/Password**. Lascia spento "Link email".
2. **Authentication → Impostazioni → Criteri per le password**: lunghezza minima 12, modalità "Richiedi", nessun altro requisito. La pagina chiede già 12 caratteri, ma è questa impostazione che li impone davvero, anche a chi sceglie la password dal link ricevuto.
3. **Authentication → Impostazioni → Azioni utente**: controlla che la **protezione dall'enumerazione delle email** sia attiva (lo è nei progetti creati dal 15 settembre 2023). Nella stessa scheda lascia "un solo account per indirizzo email".
4. **Authentication → Modelli**: lingua italiana e nome dell'app riconoscibile, per la verifica dell'indirizzo e per la reimpostazione della password.
5. **Firestore → Regole**: ripubblica `firestore.rules`, altrimenti "Elimina account" non funziona.

Cosa sapere:

- Entra solo chi ha un'e-mail **confermata** e un documento attivo in `allowed`: registrarsi non basta.
- La pagina risponde allo stesso modo se un indirizzo esiste oppure no. Chi interroga Firebase direttamente può però ancora scoprirlo provando a registrarlo: la protezione non copre la registrazione. Non scopre comunque chi è in `allowed`.
- **Non aprire un link di conferma che non hai chiesto tu**: chi ha registrato la tua e-mail con una sua password potrebbe entrare al posto tuo. Se è successo usa "Password dimenticata?": la nuova password sostituisce la sua e chiude le sue sessioni. Se invece entri con Google prima di confermare, Firebase elimina quella password.
- Google e password portano allo stesso account e agli stessi dati, perché l'ID utente non cambia.
- Cambiare la password chiude le altre sessioni: il server se ne accorge entro 5 minuti.
- Il piano gratuito manda al massimo 150 e-mail di reimpostazione e 1.000 di verifica al giorno.

**Elimina account** chiede di confermare e di accedere di nuovo (il server accetta solo un accesso degli ultimi 5 minuti). Prima elimina insieme i documenti cifrati e la voce in `allowed`, poi il login. Se la seconda parte non riesce, l'app lo dice e permette di riprovare, anche dopo aver ricaricato la pagina. La voce in `allowed` di un amministratore resta, così l'app non rimane senza; le segnalazioni di titoli restano perché sono anonime.

### Titoli non ancora supportati

Se un utente inserisce un titolo con un ISIN di cui l'app non trova il prezzo, nella raccolta `tickets` nasce una segnalazione **anonima**: contiene solo ISIN, stato, numero di tentativi, date ed eventuale simbolo, mai chi l'ha chiesto né importi. Nasce quando l'utente preme "Chiedi agli admin", anche dalla finestra "Nuovo titolo" se la ricerca non trova nulla: se ha cercato un ticker l'app chiede l'ISIN. L'ISIN è l'id del documento, quindi richieste uguali restano una sola. Ogni utente può farne 20 al giorno; gli ospiti e la modalità locale non possono.

Quando un amministratore apre l'app, le segnalazioni aperte vengono ritentate (al massimo 10 per volta, ognuna non più di una volta ogni 20 ore): se si trova un simbolo con una quotazione la segnalazione è chiusa e chi inserisce poi quell'ISIN riceve il simbolo; dopo tre tentativi falliti passa all'amministratore, che può indicare il simbolo a mano, riaprirla o eliminarla. Non c'è un processo automatico: se nessun amministratore apre l'app non si ritenta nulla. Un simbolo trovato da solo può essere sbagliato: conviene controllarlo nel pannello.

Dopo un aggiornamento dell'app **ripubblica `firestore.rules`** nella console Firebase, altrimenti le segnalazioni e "Elimina account" non funzionano.

### Cosa protegge la cifratura

Ogni utente ha una chiave diversa, ricavata da `DATA_KEY`. Chi legge solo Firestore (una regola sbagliata, una copia del database, la console Firebase) vede dati illeggibili; restano visibili email ammesse, ISIN segnalati (senza dire da chi), ID utente, nomi delle tabelle, dimensioni e date di modifica.

**Non** protegge da chi controlla il server o l'account Render: il server deve decifrare i dati per fare i calcoli e lì c'è anche la chiave. Non protegge nemmeno se qualcuno entra nell'account Google o nella casella e-mail dell'utente. Usa la verifica in due passaggi su Google, Render e GitHub. Il backup in JSON scaricato dall'app non è cifrato.

### Limiti contro gli abusi

Solo online, il server limita le richieste per non consumare i piani gratuiti:

| Chi | Al minuto | Al giorno |
|---|---|---|
| Indirizzo IP, chiamate `/api` senza un accesso valido | 10 | 100 |
| Indirizzo IP, pagina e file | 300 | – |
| Senza account, da un indirizzo IP | 90 | 600 |
| Senza account, da un indirizzo IP: backtest, Monte Carlo e frontiera | 10 | 80 |
| Senza account, tutti insieme | – | 4.000, di cui 400 calcoli pesanti; 3.000 prezzi da scaricare |
| Account, da qualsiasi indirizzo | 60 | 1.000, oppure `daily` |
| Account, `/api/me`, `/api/account` e pannello amministratore (conteggio separato) | 30 | 300 |

Senza account si calcolano al massimo 2 richieste alla volta e il portafoglio ha dimensioni massime (60 titoli, 3.000 movimenti, 2 MB; le altre in `app/guest.py`).

Oltre il limite risponde 429. Finite le chiamate del giorno, l'utente deve aspettare la mezzanotte UTC o chiedere a un amministratore di sbloccarlo; un amministratore può sempre sbloccare anche se stesso. Ogni risposta riporta `X-Quota-Used` e `X-Quota-Limit`.

Aprire la pagina costa 6 chiamate, visitare tutte le sezioni circa 20, una scheda aperta tutto il giorno con un aggiornamento ogni 15 minuti da 100 a 300. Il conteggio avviene prima di leggere Firestore. Di solito una chiamata costa 2 letture Firestore, qualcuna in più dopo un riavvio o un salvataggio: con 1.000 chiamate a testa le 50.000 letture gratuite al giorno bastano per circa 20 utenti che le usano tutte.

I contatori sono in memoria: ripartono da zero quando il server si riavvia. Il limite per indirizzo rallenta un abuso, ma non ferma chi usa molti indirizzi, e non vale per chi interroga Firestore direttamente: le regole negano i dati, ma con un account Google qualsiasi si possono consumare letture. Senza un metodo di pagamento registrato i servizi vengono sospesi fino al rinnovo del limite, senza addebiti. I valori si cambiano all'inizio di `app/cloud.py`.

## Informazioni e privacy

Le pagine `/informazioni` e `/condizioni` (in `web/`) si leggono anche senza login: la prima è l'informativa, la seconda contiene le condizioni d'uso. Descrivono questa versione dell'app su Render e Firebase: se la pubblichi tu, controllale. Se cambi cosa si salva o quali servizi esterni si usano, aggiornala.

L'app non crea cookie e non ha un banner: nel browser salva solo ciò che serve a quello che l'utente ha chiesto. Il login resta dopo la chiusura della scheda solo per chi spunta "Resta collegato". I caratteri arrivano da questo server; da altri siti arrivano solo la libreria dei grafici (`cdn.plot.ly`) e, online, il login di Google.

Prima di aprire l'app ad altre persone fai controllare i due testi da un legale. Va anche controllato nel browser quali cookie aggiunge Render (Cloudflare) all'indirizzo pubblico.

## Sviluppo

```
.venv\Scripts\python -m pip install pytest
.venv\Scripts\python -m pytest
```

### Modificare la pagina web

Il codice è in `web/` (TypeScript, CSS, `index.html`); la cartella `static/` contiene il risultato già pronto, quindi **per usare l'app Node non serve**. Serve solo per modificarla (Node 22 o più recente):

```
npm ci --ignore-scripts
npm run check
npm run build
```

`check` controlla i tipi, `build` riscrive `static/dist` e le pagine in `static/`: non modificarli a mano e aggiungili al commit insieme ai sorgenti, altrimenti la CI si ferma. In `web/src` c'è un file per pagina in `pages/`, il codice comune in `lib/`, l'avvio in `main.ts`; accesso e account sono in `login.ts` e `account.ts`, l'uso senza account in `guest.ts`. Le pagine si scaricano la prima volta che si aprono.

Con `pip install playwright` e `playwright install chromium`, pytest apre anche tutte le pagine in un browser con un titolo inventato; senza Playwright quella prova viene saltata.

I messaggi dei commit seguono la convenzione di semantic-release (Conventional Commits): `feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`…

## Note

- Le obbligazioni (es. BTP) non hanno quotazioni su Yahoo: hanno il prezzo manuale (in % del nominale) e un ETF proxy (predefinito `IITB.MI`) per il backtest. Senza prezzi veri la somiglianza del proxy non si può misurare, e la pagina lo segnala.
- Per gli ETF nati da poco, lo storico del backtest si allunga con una catena di proxy (automatica per regione, oppure indicata a mano nel campo "Proxy storico extra", es. `EIMI.MI`). Prima del 2008 circa si usano fondi USA sugli stessi mercati convertiti in euro e un MSCI World con dividendi stimati all'1,5% annuo. Per oro, argento, platino e palladio si usano i future (`GC=F`, `SI=F`, `PL=F`, `PA=F`, dal 1997-2000), per i prodotti su bitcoin ed ethereum `BTC-EUR` (dal 2014) ed `ETH-EUR` (dal 2017).
- Ogni proxy è confrontato con il titolo vero: coefficiente di concordanza di Lin sui rendimenti settimanali in euro, su almeno 52 settimane in comune. Come una correlazione, ma scende anche se le oscillazioni sono più ampie o più strette. Sotto il 75% il proxy non si usa, dal 75 all'85% la pagina avvisa che il risultato cambia, dall'85 al 95% è medio, dal 95% buono. L'indice dei titoli di Stato calcolato dai rendimenti a 10 anni (FRED) oggi non arriva al 75%. Senza storico e senza un proxy valido l'analisi non si fa, e la pagina dice per quale titolo. I salti di prezzo che il mercato di riferimento non conferma vengono corretti e contati nella pagina.
- In Analisi e Simulazioni «Anni senza dati» fa scegliere: allungare lo storico con titoli simili, oppure usare solo i prezzi veri dei propri titoli. Nel secondo caso il periodo parte dal titolo più giovane; i benchmark restano allungati.
- I dati di Yahoo Finance sono gratuiti e non ufficiali: vanno bene per l'analisi personale, non per operare.

## Licenza

Copyright (C) 2026 roccobalocco. Il codice è distribuito con licenza [GNU AGPL 3.0](LICENSE) (`AGPL-3.0-only`), senza alcuna garanzia: chi distribuisce una versione modificata, o la offre come servizio online, deve darne il codice sorgente con la stessa licenza.

Restano con le proprie licenze i dati in `app/revenue.json` (MetricsHour, MIT; Banca Mondiale, CC BY 4.0). I caratteri Manrope e Google Sans in `static/fonts/` hanno licenza SIL Open Font 1.1 (testi nella stessa cartella). Il logo Google è un marchio di Google e non è coperto da questa licenza.
