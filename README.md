# Portafoglio

App web locale per tracciare un portafoglio di ETF, azioni e obbligazioni, confrontarlo con i benchmark e fare simulazioni.

- **Riepilogo**: valore di mercato con prezzi Yahoo Finance (circa 15 minuti di ritardo, aggiornamento automatico ogni 60 s), guadagno o perdita, variazione del giorno, rateo, allocazione per area, regione e classe.
- **Andamento**: andamento reale ricostruito dai movimenti; periodi 1M, 3M, 6M, YTD, 1 anno, 3 anni, tutto o date a scelta; TWR, guadagno in €, drawdown, contributo di ogni titolo, riepilogo mensile e annuale, confronto con un benchmark.
- **Analisi e benchmark**: backtest dei pesi attuali con o senza ribilanciamento, contro benchmark predefiniti o un simbolo a scelta; CAGR, volatilità, Sharpe, Sortino, max drawdown, beta, tracking error, rendimenti annuali, finestra mobile a 1 anno, scenari di stress storici, matrice di correlazione.
- **Simulazioni**: laboratorio per cambiare i pesi e confrontare con l'allocazione attuale; Monte Carlo (bootstrap dei mesi storici o parametrico) con versamenti mensili e inflazione.
- **Titoli e movimenti**: aggiungi, modifica o elimina titoli e movimenti (acquisti, vendite, dividendi e cedole), prezzi manuali per le obbligazioni, import dall'estratto conto del broker ("Portafoglio di sintesi"), backup e ripristino in JSON, esportazione CSV.

## Avvio (Windows)

Doppio clic su `avvia.bat`, oppure:

```
pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8765
```

e apri http://127.0.0.1:8765

## Dati

Tutti i dati (database SQLite, correzioni dei simboli in `data/symbols.json`, backup) stanno in `data/`, che è **escluso da git**. Il repository contiene solo il codice: nessun portafoglio, nessun dato personale, nessuna chiave.

Per riprendere i titoli: "Titoli e movimenti" → incolla l'estratto conto → Importa. I simboli Yahoo vengono riconosciuti dal ticker del broker o dall'ISIN; se serve, correggili nella scheda del titolo.

## Note

- Le obbligazioni (es. BTP) non hanno quotazioni su Yahoo: hanno il prezzo manuale (in % del nominale) e un ETF proxy (predefinito `IITB.MI`) per il backtest.
- Per gli ETF nati da poco, lo storico del backtest si allunga con una catena di proxy (automatica per regione, oppure indicata a mano nel campo "Proxy storico extra", es. `EIMI.MI`).
- I dati di Yahoo Finance sono gratuiti e non ufficiali: vanno bene per l'analisi personale, non per operare.
