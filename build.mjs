// npm run build: web/src -> static/dist (hashed names) and the pages, from web/*.html
import {build} from 'esbuild';
import {readFile, rm, writeFile} from 'node:fs/promises';
const out = 'static/dist';
await rm(out, {recursive: true, force: true});
const common = {bundle: true, minify: true, target: 'es2022', outdir: out, metafile: true, entryNames: '[name]-[hash]', chunkNames: '[name]-[hash]', charset: 'utf8', legalComments: 'none'};
const runs = await Promise.all([
  build({...common, entryPoints: ['web/src/main.ts'], format: 'esm', splitting: true, loader: {'.css': 'file'}, assetNames: '[name]-[hash]', publicPath: '/static/dist'}),
  build({...common, entryPoints: ['web/src/head.ts', 'web/style.css'], format: 'iife', external: ['/static/*']}), // classic script: it must run before the first paint
]);
const files = {}, versions = JSON.parse(await readFile('web/versions.json', 'utf8'));
const day = d => `<time datetime="${d}">${new Date(d).toLocaleDateString('it', {dateStyle: 'long', timeZone: 'UTC'})}</time>`; // {{date privacy}}: the version people accept is the date they read
for (const {metafile} of runs) for (const [path, o] of Object.entries(metafile.outputs)) if (o.entryPoint) files[o.entryPoint.replace(/^web\/(src\/)?/, '')] = {path: '/' + path, imports: o.imports.filter(i => i.kind === 'import-statement').map(i => '/' + i.path)};
for (const page of ['index.html', 'informazioni.html', 'condizioni.html']) {
  const html = await readFile('web/' + page, 'utf8');
  await writeFile('static/' + page, html.replace(/\{\{(.+?)\}\}/g, (_, name) => { if (name.startsWith('date ')) return day(versions[name.slice(5)]); if (!files[name]) throw new Error('unknown file ' + name); return files[name].path })
    .replace('<!-- preload -->', files['main.ts'].imports.map(p => `<link rel="modulepreload" href="${p}">`).join('\n')));
}
