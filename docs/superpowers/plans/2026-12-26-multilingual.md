# Multilingual Site Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Serve the site in Italian, English, German and Spanish by browser language, and put the README in English.

**Architecture:** Italian text in the source is the key. `build.mjs` replaces it at build time and writes one complete site per language; the server picks one from `Accept-Language`. Web and server share the same translation files.

**Tech Stack:** FastAPI, TypeScript, esbuild, pytest, Playwright. No new dependencies.

**Spec:** docs/superpowers/specs/2026-12-26-multilingual-design.md

## Global Constraints

- Languages: `it`, `en`, `de`, `es`; English when the browser asks for none of these.
- No language switch, no cookie, no language in the URL.
- Tax rules stay Italian (26%, 12.5% on government bonds) and the site says so.
- Stored values, API values and backups stay in Italian; user-written names are never translated.
- Names of securities are the registered ones, as given by the broker or Yahoo: never translated. Only the "(esempio)" suffix of the sample is written in the language of whoever loads it.
- `web/versions.json` does not change.
- `static/dist` is committed and must match the build.
- Work in a worktree. Push README after Task 1; push the rest only from Task 7 on, when English is complete.
- Commits: `type(scope): descrizione` in Italian, one per scope, with the attribution line.

**Page names, the same everywhere:**

| it | en | de | es |
|---|---|---|---|
| Portafoglio | Portfolio | Portfolio | Cartera |
| Riepilogo | Overview | Übersicht | Resumen |
| Andamento | Performance | Entwicklung | Evolución |
| Analisi | Analysis | Analyse | Análisis |
| Esposizione | Exposure | Engagement | Exposición |
| Simulazioni | Simulations | Simulationen | Simulaciones |
| Movimenti | Transactions | Buchungen | Movimientos |

German uses "du", Spanish uses "tú".

## Review Focus

1. Two people with different languages at the same time: each gets their own, also in guest calculations that run in another thread (Task 5).
2. Amounts in the shared CSV opened in English Excel: `12,5` must not be read as 125 (Task 5).
3. A CSV shared in one language and loaded by someone using another: still refused as "not a broker file" (Task 5).
4. Editing an asset in English and saving it: class and area stay `Azionario` and `Sviluppati` in the data (Task 4).
5. `12,500` or `1.234` in a broker file: ambiguous, so never read silently (Task 6).
6. Coupon steps typed as "2 until 15/06/2029; 3": accepted in all four languages (Task 5).

---

### Task 1: README in English

**Files:** Modify: `README.md`

- [ ] **Step 1:** Translate the whole file, same sections and commands, with the page names above. Add a short section "Languages and Italian rules": language follows the browser; taxes, broker formats and price sources are Italian in every language.
- [ ] **Step 2:** Check that code blocks, paths, links and environment names match the old version (`git diff`), and that links to headings still work.
- [ ] **Step 3:** Commit `docs(readme): traduce il README in inglese` and push.

### Task 2: Language choice and one build per language

**Files:**
- Create: `app/lang.py`, `web/src/lib/lang.ts`, `tests/test_lang.py`
- Modify: `build.mjs`, `app/main.py` (middleware, `/`, `/informazioni`, `/condizioni`), `.gitattributes`, `tests/conftest.py`, `tests/test_page.py`, `tests/browser_guest.py`, `tests/browser_wrapped.py`
- Move: `static/{index,informazioni,condizioni}.html` to `static/it/`

**Interfaces, Python (`app/lang.py`):**
- `WORDS: dict[str, dict[str, str]]`, read from `app/words/*.json` (Italian text to translation)
- `LANGS: tuple[str, ...]` = `it` plus the files found: adding a language means adding a file
- `current: ContextVar[str]`, default `it`
- `pick(header: str | None) -> str`
- `T(text: str, *args) -> str`: translation in `current`, with `{0}`, `{1}` filled in; Italian if missing

**Interfaces, web (`lang.ts`):**
- `LANG`; `LOCALE` = `it-IT`, `en-GB`, `de-DE`, `es-ES`
- `t(text: string, ...args: (string | number)[]): string`: the first argument is always one single-quoted literal

**Build:**
- An esbuild `onLoad` plugin replaces the literal in every `t('...')`; in HTML, `{{t ...}}` does the same and may contain tags or span lines.
- `define` sets the language. Pages go to `static/<lang>/`, all scripts to `static/dist`.
- `<html lang>` and `{{date ...}}` follow the language.
- A missing translation, different placeholders, or `t(` without a literal stops the build and lists every case.

- [ ] **Step 1: Failing tests** in `tests/test_lang.py`, with `LANGS` patched to all four:

```python
@pytest.mark.parametrize("header, want", [
    ("de-AT,de;q=0.9,en;q=0.8", "de"), ("fr-FR,es;q=0.5,en;q=0.4", "es"), ("en;q=0.5,it;q=0.9", "it"),
    ("fr", "en"), ("", "en"), (None, "en"), ("*", "en"), ("de;q=0,es", "es"), ("ES-mx", "es"), ("de;q=x,;;", "en")])
def test_pick(header, want): assert lang.pick(header) == want

def test_page_follows_browser():  # for "/", "/informazioni" and "/condizioni"
    # header "it": <html lang="it">, "Accept-Language" in Vary, no Set-Cookie
    # the Italian ETag sent with another language gives 200, not 304
```

- [ ] **Step 2:** Run `.venv/Scripts/python -m pytest tests/test_lang.py -q`. Expected: FAIL, no module `lang`.
- [ ] **Step 3:** Implement. The middleware sets `current` before anything can raise. `T` never fails on a missing key.
- [ ] **Step 4:** Keep existing tests in Italian: `conftest.py` gives every `TestClient` a default `Accept-Language: it`; browser contexts use `locale="it-IT"`.
- [ ] **Step 5:** Run `npm run check`, `npm run build` and the whole pytest suite. Expected: PASS. Until Task 3 adds `en.json`, the fallback is Italian: compare fallback tests against patched `LANGS`.
- [ ] **Step 6:** Commit.

### Task 3: Web texts, dates and numbers in English

**Files:**
- Create: `app/words/en.json`
- Modify: `web/index.html`, every file in `web/src` with visible text, `web/src/lib/format.ts`, `web/src/lib/plot.ts`

- [ ] **Step 1: Failing test** in `tests/test_lang.py`: open every page in Chromium with `locale="en-GB"` on the sample portfolio and collect visible text, `aria-label`, `title` and `placeholder`. Assert that no Italian key of `en.json` longer than 12 characters whose translation differs appears.
- [ ] **Step 2:** Mark HTML with `{{t ...}}` and code with `t('...', ...)`. Whole sentences with placeholders, never joined pieces; singular and plural are two separate texts.
- [ ] **Step 3:** Leave unmarked: storage keys, ids, API values, and names used to compare (`Attuale`, `Laboratorio`, `Mediana`). Those are translated only where shown, in Task 4.
- [ ] **Step 4:** Use `LOCALE` for numbers, dates and sorting. `fmtDate` stays day/month/year with the separator of the language (`.` in German). Plotly day and month names come from `Intl`, and its number separators follow the language.
- [ ] **Step 5:** Glossary: translate the matching words too (third field), with common plurals. Use Wikipedia in the page's language where the article exists; label Borsa Italiana links "in Italian".
- [ ] **Step 6:** Write the English texts. Run check, build and tests. Expected: PASS, and the build lists nothing missing.
- [ ] **Step 7:** Commit, one per scope.

### Task 4: Labels stored in the data

**Files:**
- Create: `app/words/labels.json` (list of Italian labels)
- Modify: `web/src/lib/lang.ts`, `build.mjs`, `web/index.html` (`af-class`, `af-area`), pages that show area, region, class, instrument, country, sector, crisis or portfolio names, `web/src/story/cards.ts`

**Interfaces:** Produces `label(stored: string): string`, the translation or the same text. The build embeds only the labels of its language, and nothing for Italian.

- [ ] **Step 1: Failing tests:** every name in `countries.py`, `exposure.SECTORS`, the regions and classes in `prices.py`, the crisis names in `analytics.py`, and the stored notes (`importato dal broker`, `Esempio`) is in `labels.json` and in every language file. In the browser in English, edit and save an asset: the page shows "Equity" and "Developed", the API still returns `Azionario` and `Sviluppati`.
- [ ] **Step 2:** Give each `<option>` its Italian `value`. Call `label()` only when drawing: grouping, colours, filters and saved strategies keep the Italian value. Never call it on names of assets or strategies written by the user.
- [ ] **Step 3:** Run check, build and tests. Expected: PASS. Commit.

### Task 5: Server messages

**Files:**
- Modify: `app/{main,cloud,guest,vault,demo,frontier,analytics,exposure,importer,insights,ledger,prices,readers,share}.py`, `app/words/en.json`
- Test: `tests/test_lang.py`, `tests/test_share.py`

- [ ] **Step 1: Failing tests:**
  - An AST scan of `app/*.py`: every `T(` has a literal first argument, present in every language file with the same placeholders.
  - The same wrong request with `en` and `it`, at the same time and through `/api/guest`: each answer is in its own language.
  - Shared CSV in English: header "Name", separator `,`, decimals with `.`; in the other languages `;` and `,`. A file shared in any language is refused by the import in any other.
  - Coupon steps with `fino al`, `until`, `bis`, `hasta` give the same result.
- [ ] **Step 2:** Wrap everything a user can read in `T`, f-strings turned into placeholders. Leave logs, setup errors, and texts written to the database or to a shared cache in Italian. Where work moves to another thread, carry the context with `contextvars.copy_context()`.
- [ ] **Step 3:** `is_shared` checks the headers of every language. Check whether any web code compares the text of a server message, and compare the status instead.
- [ ] **Step 4:** Run the whole suite. Expected: PASS. Commit.

### Task 6: Both "." and "," in files, with clear errors

**Files:**
- Modify: `app/readers.py` (`num`, `extract`, `_order`, `_position`, `read_file`), `app/importer.py` and `web/src/pages/import.ts` if needed to show the messages, `app/exposure.py` if it reads numbers by itself, `app/words/en.json`
- Test: `tests/test_import.py`

**Rules:**
- Real Excel numbers are used as they are. For numbers written as text, both `1.234,56` and `1,234.56` work, also with spaces or apostrophes for thousands.
- A single separator followed by exactly three digits (`12,500`, `1.234`) is ambiguous. The other numbers of the same file decide which separator is the decimal one. If none does, keep today's reading (comma decimal, dot thousands) and warn, giving both readings.
- A file whose numbers contradict each other is not guessed: each doubtful row is reported.
- An unreadable number is never turned into 0 or dropped silently, including fees and accrued interest. An empty cell is still fine.
- Every message says file, row number as seen in Excel, column, the text found, and what to do. Example key: `{0}, riga {1}, colonna "{2}": "{3}" non è un numero. Scrivi per esempio 1234,56 oppure 1234.56`.

- [ ] **Step 1: Failing tests** for each rule: `12,500` beside `1,234.56` gives 12500; `12,500` beside `119,32` gives 12.5; `12,500` alone gives 12.5 plus a warning with both readings; `12,5x` as price, quantity, fees and accrued gives the full message with the right row and column, for CSV and xlsx. The existing cases of `num` stay valid.
- [ ] **Step 2:** Implement, with messages through `T`. The preview shows errors and warnings before anything is saved.
- [ ] **Step 3:** Run the whole suite and build. Expected: PASS. Commit.

### Task 7: Privacy, terms and the Italian-rules notice

**Files:**
- Modify: `web/informazioni.html`, `web/condizioni.html`, `web/index.html`, `app/main.py` (data controller paragraph), `app/words/en.json`
- Test: `tests/test_lang.py`, `tests/test_about.py`

Notice, as the Italian key: "Le regole restano quelle italiane in ogni lingua: imposte (26%, 12,5% sui titoli di Stato), formati dei file dei broker e fonti dei prezzi. Se paghi le tasse in un altro Paese, le stime al netto non valgono per te."

- [ ] **Step 1: Failing tests:** the notice is next to the net-of-tax figures, in `/informazioni` and in `/condizioni`. Outside Italian, both legal pages open with "This is a translation: the Italian text prevails." The controller paragraph is translated and still escaped.
- [ ] **Step 2:** Implement and translate. In the privacy page, add that the browser's language is read only to choose the page and is not saved. `versions.json` stays the same.
- [ ] **Step 3:** Run check, build and tests. Expected: PASS. Commit, merge to main, push.

### Task 8: German and Spanish

**Files:** Create: `app/words/de.json`, `app/words/es.json`. Test: `tests/test_page.py`, `tests/test_lang.py`

- [ ] **Step 1: Failing test:** `test_every_page_opens` runs for all four languages at 1366 and 390 px. On every page `document.documentElement.scrollWidth <= innerWidth`, and there are no errors.
- [ ] **Step 2:** Write `de.json`; build and test; look at screenshots of every page at 390 px, including dialogs, menus and picture story cards; shorten the words that do not fit. Commit.
- [ ] **Step 3:** The same for `es.json`. Commit.

### Task 9: Final check

- [ ] **Step 1:** Run what CI runs: `npm ci --ignore-scripts`, check, build, `git diff --exit-code static`, pytest. Also run `tests/browser_guest.py` and `tests/browser_wrapped.py` the way the README says.
- [ ] **Step 2:** Compare gzip size of the page and scripts per language with commit `b0dab48` (89.7 KB of scripts in total). Expected: Italian within 2%, others within 10%. Report the numbers.
- [ ] **Step 3:** Merge to main, push, check that CI passes, remove the worktree.
