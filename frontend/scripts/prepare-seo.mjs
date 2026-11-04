// Esegui dopo ng build passando SITE_URL=https://dominio.it.
import { readFileSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';

const siteUrl = process.env['SITE_URL'];
if (!siteUrl) {
  console.error('SITE_URL è obbligatorio, ad es. https://rag.example.it');
  process.exit(1);
}

let origin;
try {
  const url = new URL(siteUrl);
  if (
    url.protocol !== 'https:' ||
    url.username ||
    url.password ||
    url.pathname !== '/' ||
    url.search ||
    url.hash
  ) {
    throw new Error('SITE_URL deve essere un dominio HTTPS senza percorso');
  }
  origin = url.origin;
} catch {
  console.error(
    'SITE_URL non valido: usa un URL HTTPS completo senza percorso.',
  );
  process.exit(1);
}

const file = resolve(
  process.argv[2] ?? 'dist/agentic-rag-platform/browser/index.html',
);
let html = readFileSync(file, 'utf8');
for (const [source, target] of [
  ['rel="canonical" href="/"', `rel="canonical" href="${origin}/"`],
  ['property="og:url" content="/"', `property="og:url" content="${origin}/"`],
  [
    'property="og:image" content="/og-image.png"',
    `property="og:image" content="${origin}/og-image.png"`,
  ],
  [
    'name="twitter:image" content="/twitter-image.png"',
    `name="twitter:image" content="${origin}/twitter-image.png"`,
  ],
]) {
  if (!html.includes(source)) throw new Error(`Tag SEO non trovato: ${source}`);
  html = html.replace(source, target);
}
writeFileSync(file, html);
console.log(`Metadati social pronti per ${origin}`);
