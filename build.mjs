// npm run build: web/src -> static/dist (hashed names) and the pages, from web/*.html to static/<language>.
// One site per language: Italian is in the source, the others are in app/words/<language>.json; labels.json lists the values stored in Italian.
import {build} from 'esbuild';
import {mkdir, readdir, readFile, rm, writeFile} from 'node:fs/promises';
import {relative} from 'node:path';
const out = 'static/dist', problems = new Set();
const words = {it: null}; // null: the text stays as it is
const labels = JSON.parse(await readFile('app/words/labels.json', 'utf8').catch(e => { if (e.code !== 'ENOENT') throw e; return '[]' }));
for (const f of (await readdir('app/words').catch(e => { if (e.code !== 'ENOENT') throw e; return [] })).sort()) if (/^(?!it)[a-z]{2}\.json$/.test(f)) words[f.slice(0, 2)] = JSON.parse(await readFile('app/words/' + f, 'utf8'));
await rm(out, {recursive: true, force: true});
await mkdir('static', {recursive: true});
for (const d of await readdir('static', {withFileTypes: true})) if (d.isDirectory() && /^[a-z]{2}$/.test(d.name) && !(d.name in words)) await rm('static/' + d.name, {recursive: true}); // a language that is gone

const holes = s => [...new Set(s.match(/\{\{[^{}]*\}\}|\{\d+\}/g))].sort().join();
const at = (file, source, i) => `${file}:${source.slice(0, i).split('\n').length}`;
function translation(lang, text, where) {
  const s = Object.hasOwn(words[lang], text) ? words[lang][text] : '';
  if (!s) problems.add(`${lang}: ${where}: ${text}`);
  else if (holes(s) !== holes(text)) problems.add(`${lang}: ${where}: ${text} (different placeholders: ${s})`);
  return s;
}
const CALL = String.raw`(?<![\w$]|[^.]\.)t\(\s*`; // t( but not .t( or part of a longer name
function script(source, file, lang) {
  const names = source.match(/import\s*([^'"]*?)\s*from\s*['"][^'"]*\/lang['"]/)?.[1] ?? '';
  if (/\bt\s+as\b|\*/.test(names)) problems.add(`${file}: import t from lib/lang with its own name, or its texts are not translated`);
  if (!/\bt\b/.test(names)) { // any other t is a local name
    for (const m of source.matchAll(new RegExp(CALL + '[\'"`]', 'g'))) problems.add(`${at(file, source, m.index)}: t() is not imported from lib/lang`);
    return source;
  }
  return source.replace(new RegExp(`(${CALL})(?:'((?:[^'\\\\\\n]|\\\\.)*)'(?=\\s*[,)]))?`, 'g'), (all, call, raw, i) => {
    const where = at(file, source, i); let text;
    try { text = JSON.parse(`"${raw.replace(/\\.|"/g, c => c === "\\'" ? "'" : c === '"' ? '\\"' : c)}"`) } catch { problems.add(`${where}: t() needs one single-quoted text, with only \\' \\\\ \\n \\u as escapes`); return all }
    return words[lang] ? call + JSON.stringify(translation(lang, text, where)) : all;
  });
}
const ATTR = {'&': '&amp;', '"': '&quot;', "'": '&#39;', '<': '&lt;', '>': '&gt;'};
const TEXT = /\{\{t\s((?:\{\{[^{}]*\}\}|(?!\}\}).)*)\}\}/gs;
const IN_TAG = /<[a-z][^<>"']*(?:(?:"[^"]*"|'[^']*')[^<>"']*)*(?:"[^"]*|'[^']*)?$/i; // a tag still open at the end, also with > inside quotes
const markup = (source, file, lang) => source.replace(TEXT, (_, raw, i) => {
  const s = words[lang] ? translation(lang, raw.trim().replace(/[ \r\n\t]+/g, ' '), at(file, source, i)) : raw;
  return IN_TAG.test(source.slice(0, i).replace(TEXT, '')) ? s.replace(/&(?!#?\w+;)|["'<>]/g, c => ATTR[c]) : s; // inside a tag it is the value of an attribute
});

const versions = JSON.parse(await readFile('web/versions.json', 'utf8'));
for (const lang of Object.keys(words)) {
  const locale = lang === 'en' ? 'en-GB' : `${lang}-${lang.toUpperCase()}`;
  const shown = words[lang] ? Object.fromEntries(labels.map(x => [x, translation(lang, x, 'app/words/labels.json')])) : {};
  const translate = {name: 'translate', setup: b => b.onLoad({filter: /\.ts$/}, async ({path}) => ({loader: 'ts', contents: script(await readFile(path, 'utf8'), relative('.', path).replaceAll('\\', '/'), lang)}))};
  const common = {bundle: true, minify: true, target: 'es2022', outdir: out, metafile: true, entryNames: '[name]-[hash]', chunkNames: '[name]-[hash]', charset: 'utf8', legalComments: 'none',
    define: {__LANG__: JSON.stringify(lang), __LOCALE__: JSON.stringify(locale), __LABELS__: JSON.stringify(shown)}, plugins: [translate]};
  const runs = await Promise.all([
    build({...common, entryPoints: ['web/src/main.ts'], format: 'esm', splitting: true, loader: {'.css': 'file'}, assetNames: '[name]-[hash]', publicPath: '/static/dist'}),
    build({...common, entryPoints: ['web/src/head.ts', 'web/style.css'], format: 'iife', external: ['/static/*']}), // classic script: it must run before the first paint
  ]);
  const files = {};
  const day = d => `<time datetime="${d}">${new Date(d).toLocaleDateString(locale, {dateStyle: 'long', timeZone: 'UTC'})}</time>`; // {{date privacy}}: the version people accept is the date they read
  for (const {metafile} of runs) for (const [path, o] of Object.entries(metafile.outputs)) if (o.entryPoint) files[o.entryPoint.replace(/^web\/(src\/)?/, '')] = {path: '/' + path, imports: o.imports.filter(i => i.kind === 'import-statement').map(i => '/' + i.path)};
  await mkdir('static/' + lang, {recursive: true});
  for (const page of ['index.html', 'informazioni.html', 'condizioni.html']) {
    const html = markup(await readFile('web/' + page, 'utf8'), 'web/' + page, lang);
    await writeFile(`static/${lang}/${page}`, html.replace(/\{\{(.+?)\}\}/g, (_, name) => { if (name.startsWith('date ')) return day(versions[name.slice(5)]); if (!files[name]) throw new Error('unknown file ' + name); return files[name].path })
      .replace('<html lang="it">', `<html lang="${lang}">`)
      .replace('<!-- preload -->', files['main.ts'].imports.map(p => `<link rel="modulepreload" href="${p}">`).join('\n')));
  }
}
if (problems.size) { console.error([...problems].join('\n')); process.exit(1) }
