# Portfolio

A web app to track a portfolio of ETFs, shares and bonds, compare it with benchmarks and run simulations.

- **Overview**: market value at Yahoo Finance prices (about 15 minutes delayed, refreshed automatically every 60 s locally, every 15 minutes online), gain or loss, change on the day, accrued interest, allocation by area, region and class.
- **Strategy** (in Overview): target weights by region, the gap from the current ones and the correction in € and units. You can save several versions, also by copying them, and compare them in the backtest. Bonds held to maturity can have a fixed price.
- **Income**: coupons and dividends of the last 12 months, to confirm with date and net amount (it records only the money received, no purchase), and the expected ones.
- **Automatic copy**: in local mode, at every start, one copy of the database per day in `data/backup/` (the last 10).
- **Personal pages**: texts, tables and charts saved with the user's data (`settings`, key `pages`), shown as additional tabs. They are part of the backup and not of the code.
- **Customize**: every page has panels that you can show, hide, widen and reorder; you choose columns, indicators, metrics, theme, colour, spacing and start page. The eye at the top hides the amounts. The choices stay in the device's browser.
- **Menu**: Overview, Performance, Analysis and Exposure are always one click away; "More pages" holds Simulations, Transactions, the personal pages and Admin; "Menu" holds sharing, backup, Customize, the glossary, the about page and the account.
- **Overview, tools**: a strip of current and target weights, estimated net value after taxes (26%, government bonds 12.5%, editable per security; losses do not offset), yearly cost of the ETFs, estimated upcoming coupons and dividends, a plan to invest new cash without selling.
- **Exposure**: the real composition of the portfolio by country, region, area, sector and single company, with or without bonds. Xtrackers: the issuer's daily file; synthetic ETFs: the index; others: a file uploaded by hand or an estimate from the index.
- **Performance**: actual performance rebuilt from the transactions; periods 1M, 3M, 6M, YTD, 1 year, 3 years, all or dates of your choice; TWR, gain in €, drawdown, contribution of each security, monthly and yearly summary, comparison with a benchmark.
- **Analysis**: backtest of the current weights with or without rebalancing, against preset benchmarks or a symbol of your choice; CAGR, volatility, Sharpe, Sortino, max drawdown, beta, tracking error, yearly returns, rolling windows from 1 to 20 years with a start on every trading day, mean or typical capital growth over all the starts, a grid of entry year by exit year, historical stress scenarios, correlation matrix.
- **Simulations**: a lab to change the weights and compare with the current allocation; Monte Carlo (bootstrap of historical months or parametric) with monthly contributions and inflation.
- **Securities and transactions**: add, edit or delete securities and transactions (purchases, sales, dividends and coupons), upload the broker's files, set bond prices by hand, back up and restore in JSON, export to CSV.
- **Share**: creates a CSV file of your portfolio to give to another person (see "Sharing the portfolio").

## Languages and Italian rules

The site is available in Italian, English, German and Spanish. It follows the language of the browser and uses English when the browser asks for none of these; there is no language switch and no cookie. Security names are the registered ones and are not translated; names written by users are not translated either. Stored data and backups keep the Italian labels. The privacy notice and the terms are translated too, but the Italian text prevails.

**The rules are Italian in every language**: the taxes (26%, 12.5% on government bonds), the broker file formats and the price sources. The net-of-tax estimates do not hold for somebody who is taxed in another country.

To add a language, add one more file in `app/words/` and run `npm run build`.

## Running locally (Windows)

Double-click `avvia.bat`, or:

```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8765
```

and open http://127.0.0.1:8765. Locally there is no login and the app answers only to this computer.

## Uploading the transactions

In "Securities and transactions" drag in the broker's files (Excel, CSV or PDF with text). The app recognises:

- **executed orders** ("Monitor"): columns Titolo (security), Segno (buy or sell), Quantità eseguita (executed quantity), Prezzo medio (average price), Data (date). Orders already present are skipped, so you can upload several 30-day files even if they overlap;
- **portfolio** ("Portafoglio di sintesi", the portfolio summary): from this it derives the **opening balance**, that is the positions at the start of the history (1 January, editable), with the known orders taken out. If you later add older orders, the balance shrinks by itself and the total stays the broker's.

Before saving there is always a preview, where you can change the content of each column, the type of file and the header row: this way files from other brokers can be uploaded too. Dates are read as day/month/year or YYYY-MM-DD. Every transaction can also be added, edited or deleted by hand.

## First use and sample portfolio

An account with no securities and no transactions sees a short welcome, only once: it can load a sample portfolio or enter its own data (broker files, by hand, backup). The answer is saved with the user's data, so it applies on every device. The welcome can be seen again from "Customize".

The sample is a classic 60% developed countries, 20% emerging countries, 20% euro government bonds, with three well-known ETFs and about €1,000 a month of made-up purchases from 2024 to 2026, at the real Yahoo Finance closing prices read on 24 December 2026 (`app/demo.json`, recreated by `python -m scripts.demo`). **It is not advice.**

While it is loaded, a strip says so on every page, the security names end with "(sample)", in the language of whoever loads it, and the server refuses to add or change securities and transactions: the sample and real data never mix. To use your own data you confirm "Delete the sample" once; what you were entering is not lost.

## Sharing the portfolio

"Share" (in "Securities and transactions", on the phone also in "More") prepares a CSV file that opens with Excel. Before downloading or sending it you see its whole content; the app publishes nothing and creates no link.

- **Composition only** (default): name, ISIN, symbol, class, area, region, instrument and weight. The weights are whole percentages on purpose: ETFs are bought in whole units and have public prices, so with decimals the amounts can often be worked out. With portfolios of a few thousand euros even the whole percentage narrows down the possibilities.
- **With amounts**: adds quantity, value and cost.

There are never dates, notes, targets, personal pages or account data. "Upload from your broker" refuses this file, so another person's securities do not end up among your own transactions.

"Story in pictures", in the same window, tells the story of the current year, the last 12 months or the whole history in at most 8 vertical cards (1080x1920) to save or send one by one: return, comparison with the MSCI World, best and worst months and securities, months with purchases, countries and companies, summary. The numbers are those of "Performance" and "Exposure"; if the data is missing or the history is too short, the card is not there.

- The amounts are **always hidden** at first (percentages and counts, weights in whole percentages also in the drawing); the security names can be hidden too. The image is drawn in the browser and is identical to the one you see: nothing is uploaded.
- Browser test with made-up data (needs Playwright): `python tests/browser_wrapped.py .venv/Scripts/python.exe images-folder`.

## How it is built, and why

```
Browser     pages ready in each language, charts, preferences
   |        without an account: the portfolio too (IndexedDB)
   v
Server      Python (FastAPI): login, limits, broker files, all the main calculations
   |
   +-- personal data   on your PC: a SQLite file in data/
   |                   with an account: Firestore, encrypted for each user
   |                   without an account: nothing is saved
   |
   +-- public data     Yahoo Finance, Borsa Italiana, Xtrackers, FRED,
                       with a cache shared by everybody
```

The calculations are the same in all three modes: only the place where the portfolio is kept changes.

| Mode | Where the portfolio is | Why |
|---|---|---|
| On your PC | SQLite file | One person, one computer: no login and no service to set up, and the backup is a copy of one file. |
| With an account | Firestore, one encrypted document per table | The same data on every device. The disk of the free Render plan does not last, so the data must live elsewhere. Only the tables that changed are rewritten, to stay within the free limits. |
| Without an account | IndexedDB, in the browser | People can try the app without handing over their data to keep. IndexedDB is made for structured data and holds much more than `localStorage`, which keeps only the preferences. |

- **Why the server calculates, also for guests**: there is one version of the calculations to write and test, and the browser stays light. The price is that a guest's portfolio travels to the server at every call: it is used in memory for that answer and then dropped.
- **Why the server encrypts, and not the browser**: the server needs the readable data to do the calculations. So the encryption protects from whoever reads only Firestore, not from whoever controls the server (see "What the encryption protects").
- **Why personal and public data are separate**: prices are the same for everybody, so they are downloaded once and shared; portfolios are never shared.
- **Why one site per language**: the translation is done once, when the site is built, and never again while somebody uses it.
  - *Small pages*: each visitor downloads only their own language, with no dictionary and no translation library. A new language adds nothing to what the others download.
  - *Low latency*: the server only reads the language that the browser already sends with the request and picks a ready file. There is no second request for the texts, and the page never appears in one language and then changes to another. The browser keeps scripts for a year, because their name changes when the content does.
  - *Nothing to store*: no cookie, no language setting, no field in the user's data.
  - *No cost on Firestore*: the language is not in the database, so choosing or changing it takes no reads, no writes and no recalculation of saved data. Stored values are the same in every language and only their labels change.
  - *Safer*: a missing translation stops the build, so it is found before publishing and not by a visitor.
  - *The price*: the built files take about four times the space on the server, every change of text needs a new build, and to change language you change the browser's preference.

## Data

Locally everything is in `data/`, which is **excluded from git**. The repository contains only the code: no portfolio, no personal data, no key. `.env.example` is a template with fake values; the real values go in `.env.firebase`, which is excluded too.

## Online version (free)

- **Firebase**, Spark plan: login with Google or with email and password, Firestore storage. Each user has their own documents, encrypted and protected by `firestore.rules`; at every change only the tables that changed are rewritten.
- **Render**, free plan: runs the Python server. After 15 minutes without visits it shuts down, and at the first visit it takes about a minute to start again.

The server verifies the token of whoever signs in and uses that same token to read Firestore. Only those with an active document in the `allowed` collection get in. Every 5 minutes it checks that the account has not been disabled or revoked; after 30 days it asks for the login again.

1. In the Firebase console: enable **Authentication → Google** (password login is optional: see "Account and password"), create the **Firestore** database in production mode and paste `firestore.rules` into the Rules tab.
2. In the Data tab create the first administrator by hand: collection `allowed`, document ID = your email in lower case (e.g. `name@example.com`), string fields `role` = `admin` and `status` = `active`. The other users are then added from the app.
3. Create the data key: `python -c "import base64, os; print(base64.b64encode(os.urandom(32)).decode())"`. **Keep a copy of it outside Render**, for example in a password manager: if you lose it or change it, the saved data can no longer be read.
4. Copy `.env.example` to `.env.firebase` and enter your values. Try it locally with `avvia-firebase.bat`.
5. On Render: **New → Blueprint**, choose the repository (it reads `render.yaml`) and enter the requested variables.
6. In Firebase, **Authentication → Settings → Authorized domains**: add the `....onrender.com` address (and `localhost`, if it is missing).
7. To move the local data online: "Download backup" locally, "Restore backup" online.

| Variable | Content |
|---|---|
| `FIREBASE_PROJECT_ID` | project ID; if missing, the app starts in local mode |
| `FIREBASE_API_KEY` | Firebase's public web identifier, it is not a secret |
| `FIREBASE_AUTH_DOMAIN` | optional, default `<project>.firebaseapp.com` |
| `PASSWORD_LOGIN` | optional: `1` also shows the login with email and password; if missing, you can sign in only with Google |
| `DATA_KEY` | **secret**: the key that encrypts the data; if missing, the server does not start |
| `PRIVACY_NAME`, `PRIVACY_EMAIL` | name and contact of the data controller, shown to everybody in the privacy notice; if either is missing, use without an account is off |

### Using the app without an account

With `PRIVACY_NAME` and `PRIVACY_EMAIL` the start page offers "Try without an account". The portfolio stays only in the browser (IndexedDB): at every call the browser sends it to `/api/guest`, the server checks it, computes on an in-memory database and returns the tables that changed. It saves nothing, does not use Firebase and does not write the data to the logs. Only public prices and compositions stay cached, by symbol.

Whoever clears the browser data loses the portfolio: the app invites you to download the backup, which also serves to move to an account. Before getting in, with or without an account, you have to tick the two boxes (privacy notice and terms of use). If you change one of the two texts in an important way, update its date in `web/versions.json`: the app will ask for them to be accepted again.

### Users and administrators

Every `allowed/{email}` document has `role` (`user` or `admin`), `status` (`active` or `blocked`) and, if needed, `daily` (a whole number from 1 to 5,000: that account's limit of calls per day). An administrator can add, block and remove users, change their limit and reset the day's count. They cannot see other people's portfolios, nor block, demote or remove themselves. Changes made from the app apply at once, those made in the Firebase console within 5 minutes. Removing a user takes away their access but does not delete their data.

### Account and password

From the **Account** button everybody sees how they sign in, changes or adds the password, signs out and deletes their own account. Passwords are handled by Firebase: they never pass through the app's server. By default you sign in **only with Google** and the page shows no password.

To enable email and password too, set `PASSWORD_LOGIN=1` among the variables and, in the Firebase console:

1. **Authentication → Sign-in method**: enable **Email/Password**. Leave "Email link" off.
2. **Authentication → Settings → Password policy**: minimum length 12, "Require" mode, no other requirement. The page already asks for 12 characters, but it is this setting that really enforces them, also on those who choose the password from the link they received.
3. **Authentication → Settings → User actions**: check that **email enumeration protection** is on (it is in projects created from 15 September 2023). In the same tab keep "one account per email address".
4. **Authentication → Templates**: a recognisable app name (the e-mails follow the language of the page), for address verification and password reset.
5. **Firestore → Rules**: republish `firestore.rules`, otherwise "Delete account" does not work.

Things to know:

- Only those with a **verified** email and an active document in `allowed` get in: signing up is not enough.
- The page answers in the same way whether an address exists or not. However, somebody who queries Firebase directly can still find out by trying to register it: the protection does not cover registration. They still do not learn who is in `allowed`.
- **Do not open a confirmation link that you did not ask for**: whoever registered your email with a password of their own could get in as you. If it happened, use "Forgot your password?": the new password replaces theirs and closes their sessions. If instead you sign in with Google before confirming, Firebase deletes that password.
- Google and password lead to the same account and the same data, because the user ID does not change.
- Changing the password closes the other sessions: the server notices within 5 minutes.
- The free plan sends at most 150 password reset emails and 1,000 verification emails per day.

**Delete account** asks you to confirm and to sign in again (the server accepts only a sign-in from the last 5 minutes). First it deletes the encrypted documents and the `allowed` entry together, then the login. If the second part fails, the app says so and lets you try again, also after reloading the page. An administrator's entry in `allowed` stays, so that the app is not left without one; the tickets about securities stay because they are anonymous.

### Securities not yet supported

If a user enters a security with an ISIN for which the app finds no price, an **anonymous** ticket is created in the `tickets` collection: it contains only ISIN, state, number of attempts, dates and possibly a symbol, never who asked for it nor amounts. It is created when the user presses "Ask the admins", also from the "New security" window if the search finds nothing: if they searched for a ticker, the app asks for the ISIN. The ISIN is the document id, so identical requests remain a single one. Each user can make 20 per day; guests and local mode cannot.

When an administrator opens the app, the open tickets are retried (at most 10 at a time, each no more than once every 20 hours): if a symbol with a quote is found, the ticket is closed and whoever enters that ISIN later receives the symbol; after three failed attempts it goes to the administrator, who can set the symbol by hand, reopen it or delete it. There is no automatic process: if no administrator opens the app, nothing is retried. A symbol found automatically can be wrong: it is worth checking it in the panel.

After an update of the app **republish `firestore.rules`** in the Firebase console, otherwise the tickets and "Delete account" do not work.

### What the encryption protects

Each user has a different key, derived from `DATA_KEY`. Whoever reads only Firestore (a wrong rule, a copy of the database, the Firebase console) sees unreadable data; these stay visible: the allowed emails, the reported ISINs (without saying by whom), user IDs, table names, sizes and modification dates.

It does **not** protect against whoever controls the server or the Render account: the server has to decrypt the data to do the calculations, and the key is there too. Nor does it protect if somebody gets into the user's Google account or mailbox. Use two-step verification on Google, Render and GitHub. The JSON backup downloaded from the app is not encrypted.

### Limits against abuse

Online only, the server limits requests so as not to use up the free plans:

| Who | Per minute | Per day |
|---|---|---|
| IP address, `/api` calls without a valid login | 10 | 100 |
| IP address, page and files | 300 | – |
| Without an account, from one IP address | 90 | 600 |
| Without an account, from one IP address: backtest, Monte Carlo and frontier | 10 | 80 |
| Without an account, all together | – | 4,000, of which 400 heavy calculations; 3,000 prices to download |
| Account, from any address | 60 | 1,000, or `daily` |
| Account, `/api/me`, `/api/account` and administrator panel (separate count) | 30 | 300 |

Without an account at most 2 requests are computed at a time and the portfolio has a maximum size (60 securities, 3,000 transactions, 2 MB; the other limits are in `app/guest.py`).

Over the limit the server answers 429. Once the day's calls are used up, the user has to wait for midnight UTC or ask an administrator to unblock them; an administrator can always unblock themselves too. Every response carries `X-Quota-Used` and `X-Quota-Limit`.

Opening the page costs 6 calls, visiting all the sections about 20, a tab left open all day with a refresh every 15 minutes from 100 to 300. The count happens before reading Firestore. A call usually costs 2 Firestore reads, a few more after a restart or a save: with 1,000 calls each, the 50,000 free reads per day are enough for about 20 users who use them all.

The counters are in memory: they start again from zero when the server restarts. The limit per address slows down abuse, but does not stop somebody who uses many addresses, and does not apply to somebody who queries Firestore directly: the rules deny the data, but with any Google account it is possible to consume reads. Without a registered payment method the services are suspended until the limit renews, with no charges. The values are changed at the top of `app/cloud.py`.

## About and privacy

The pages `/informazioni` (about) and `/condizioni` (terms) (in `web/`) can be read without logging in too: the first is the privacy notice, the second contains the terms of use. They describe this version of the app on Render and Firebase: if you publish it yourself, check them. If you change what is saved or which external services are used, update them.

The app creates no cookies and has no banner: in the browser it saves only what is needed for what the user asked. The login remains after closing the tab only for those who tick "Stay signed in". The fonts come from this server; from other sites come only the chart library (`cdn.plot.ly`) and, online, the Google login.

Before opening the app to other people, have the two texts checked by a lawyer. You should also check in the browser which cookies Render (Cloudflare) adds at the public address.

## Development

```
.venv\Scripts\python -m pip install pytest
.venv\Scripts\python -m pytest
```

### Changing the web page

The code is in `web/` (TypeScript, CSS, `index.html`); the `static/` folder contains the ready-built result, so **Node is not needed to use the app**. It is needed only to change it (Node 22 or newer):

```
npm ci --ignore-scripts
npm run check
npm run build
```

`check` checks the types, `build` rewrites `static/dist` and the pages in `static/<lang>/`: do not edit them by hand, and add them to the commit together with the sources, otherwise CI fails. In `web/src` there is one file per page in `pages/`, the shared code in `lib/`, the startup in `main.ts`; login and account are in `login.ts` and `account.ts`, use without an account in `guest.ts`. The pages are downloaded the first time they are opened.

### Changing the texts

There is one site to maintain, in Italian, in `web/`. The build makes a copy of it for each language, with the texts of `app/words/`: never edit those copies by hand.

- Layout, charts, calculations: nothing to do for the languages.
- A new text: write it in Italian, as `t('Testo')` in TypeScript, `{{t Testo}}` in HTML or `T("Testo")` in Python, and add a line to each file in `app/words/`.
- An Italian text that changes: the Italian text is the key, so change it in those files too.

If a translation of the page is missing, the build stops and says which one and where.

With `pip install playwright` and `playwright install chromium`, pytest also opens all the pages in a browser with a made-up security; without Playwright that test is skipped.

Commit messages follow the semantic-release convention (Conventional Commits): `feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`…

## Notes

- Bonds (e.g. BTPs, Italian government bonds) have no quotes on Yahoo: they have a manual price (in % of the nominal value) and a proxy ETF (default `IITB.MI`) for the backtest. Without real prices the likeness of the proxy cannot be measured, and the page says so.
- For recently launched ETFs, the backtest history is extended with a chain of proxies (automatic by region, or set by hand in the "Extra history substitutes" field, e.g. `EIMI.MI`). Before about 2008, US funds on the same markets converted to euros are used, and an MSCI World with dividends estimated at 1.5% a year. For gold, silver, platinum and palladium the futures are used (`GC=F`, `SI=F`, `PL=F`, `PA=F`, from 1997-2000), for bitcoin and ethereum products `BTC-EUR` (from 2014) and `ETH-EUR` (from 2017).
- Each proxy is compared with the real security: Lin's concordance coefficient on weekly returns in euros, over at least 52 weeks in common. It is like a correlation, but it also drops if the swings are wider or narrower. Below 75% the proxy is not used, from 75 to 85% the page warns that the result changes, from 85 to 95% it is fair, from 95% good. The government bond index computed from 10-year yields (FRED) does not reach 75% today. Without history and without a valid proxy the analysis is not done, and the page says for which security. Price jumps that the reference market does not confirm are corrected and counted on the page.
- In Analysis and Simulations, "Years without data" lets you choose: extend the history with similar securities, or use only the real prices of your own securities. In the second case the period starts from the youngest security; the benchmarks stay extended.
- Yahoo Finance data is free and unofficial: it is fine for personal analysis, not for trading.

## License

Copyright (C) 2026 roccobalocco. The code is distributed under the [GNU AGPL 3.0](LICENSE) license (`AGPL-3.0-only`), without any warranty: whoever distributes a modified version, or offers it as an online service, must provide its source code under the same license.

The data in `app/revenue.json` (MetricsHour, MIT; World Bank, CC BY 4.0) keeps its own licenses. The Manrope and Google Sans fonts in `static/fonts/` are under the SIL Open Font 1.1 license (texts in the same folder). The Google logo is a trademark of Google and is not covered by this license.
