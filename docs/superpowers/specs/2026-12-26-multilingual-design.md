# Multilingual site and English README

Approved on 2026-12-26.

## Why
People who try the online version may not read Italian. The site must speak their language without getting heavier.

## Goals
- README.md in English.
- Site in Italian, English, German and Spanish, in the language the browser asks for; English when it asks for none of these.
- **The rules stay Italian, and the site says so.** Taxes (26%, 12.5% on government bonds), broker file formats and Borsa Italiana sources do not change with the language. A clear notice goes next to the tax figures, in the "Informazioni" page, in the terms and in the README.

## Non-goals
- No manual language switch: it would need a cookie (the privacy page promises none) or separate addresses.
- No tax rules of other countries.
- No native-speaker review: the owner accepts the translations as written.

## Approaches
- **A. One translated build per language (chosen).** Visitors download only their own language; no dictionary, no flash of the wrong language. Cost: static/dist grows from about 280 KB to about 1.1 MB on the server.
- B. Dictionary loaded in the browser: one more download, and the page may first appear in the wrong language.
- C. i18next or similar: a dependency plus the dictionary, for nothing A lacks.

## Design
- **Texts.** Italian stays in the source and is the key. One translation file per language, shared by the web build and the server. The build fails and names any missing translation.
- **Choice.** The server reads Accept-Language, with its q weights, and serves the matching page at the same address, with `Vary: Accept-Language`. ETag and 304 keep working for each language. `<html lang>` is right in every page.
- **Scope.** Pages, charts, glossary, help, picture story, dates and numbers, and server error messages, including those with values inside.
- **Data.** Countries, areas, regions and classes are translated only when shown. Stored values, API values and backups stay in Italian, so existing data keeps working. Names written by users are never translated.
- **Privacy and terms.** Translated, stating that the Italian text prevails. The versions in web/versions.json do not change, so nobody has to accept again.
- **Security names.** They are the registered ones and are never translated.
- **Numbers in files.** Broker files may use "." or "," for decimals. Doubtful or unreadable numbers are reported with file, row, column and text, never guessed silently.

## Checks
- Language choice: weights, regional codes such as de-AT, unknown languages, missing header.
- No missing translation, and the same placeholders in every language.
- Every page opens in all four languages, also at phone width without overflow (German is longer).
- Existing tests keep running in Italian; the committed build is up to date in CI.

## Order
README, then structure and English, then German and Spanish.

## Left to the builder
How texts are marked in the source, the format of the translation files, and names of the built files.
