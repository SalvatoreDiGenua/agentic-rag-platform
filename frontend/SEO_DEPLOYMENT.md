# Preparazione SEO e condivisione — Agentic RAG

## Asset pronti in `public/`

| Asset                                                                       |              Dimensione | Utilizzo                                    |
| --------------------------------------------------------------------------- | ----------------------: | ------------------------------------------- |
| `favicon.svg`, `favicon.ico`, `favicon-48x48.png`                           | vettoriale, 16/32/48 px | browser                                     |
| `apple-touch-icon.png`                                                      |               180 × 180 | iOS                                         |
| `android-chrome-192x192.png`                                                |               192 × 192 | icona app                                   |
| `android-chrome-512x512.png`                                                |               512 × 512 | app / manifest                              |
| `og-image.png`                                                              |              1200 × 630 | Open Graph (LinkedIn, Facebook e anteprime) |
| `twitter-image.png`                                                         |              1200 × 600 | X / Twitter                                 |
| `social-square.png`                                                         |             1080 × 1080 | anteprima quadrata riutilizzabile           |
| `brand-mark.svg`, `brand-wordmark.svg`, `og-image.svg`, `social-square.svg` |              vettoriale | identità / sorgenti                         |

## Pubblicazione

L'applicazione attuale ha soltanto schermate private: l'HTML usa intenzionalmente `noindex, nofollow`. Non rendere indicizzabili pagine con cronologia, documenti o login per generare traffico SEO; per posizionamento organico serve una **pagina pubblica dedicata**, accessibile ai crawler e con contenuti propri.

Quando il dominio HTTPS è noto, dopo la compilazione esegui:

```bash
cd frontend
npm run build
SITE_URL=https://tuodominio.it node scripts/prepare-seo.mjs
```

Questo passaggio scrive canonical, `og:url`, `og:image` e `twitter:image` **assoluti** nel file HTML compilato. Va eseguito durante la pipeline di deploy, prima di pubblicare `dist/agentic-rag-platform/browser`. La CI esistente non richiede SITE_URL. Per una pagina marketing pubblica, predisporre metadata e robots specifici per quella pagina (e verificare Social Debugger e Rich Results Test).

Le immagini sono asset statici: non contengono metriche, recensioni o promesse non verificabili.
