# Frontend Agentic RAG

SPA Angular 22 con TypeScript 6, componenti standalone e change detection
zoneless. Angular Material e CDK forniscono i componenti interattivi,
Tailwind CSS 4 e SCSS gestiscono gli stili, Transloco carica le traduzioni
italiane e inglesi.

## Avvio locale

Usa Node.js 22.22.3 o successivo nella linea 22 e npm. Avvia il backend
sulla porta `8000` seguendo il [README backend](../backend/README.md) oppure
avvia lo stack come indicato nel [README generale](../README.md).

Da `frontend/`.

```sh
npm ci
npm start
```

La CLI apre [localhost:4200](http://localhost:4200). Lo script
`npm run start-local-machine` espone il server di sviluppo su tutte le
interfacce alla porta `5200`. Per accedere da un altro dispositivo, configura
`baseApiUrl` con un indirizzo raggiungibile dal browser. Usa lo stesso
hostname per frontend e backend così il cookie resta same-site e aggiungi
l’origine del frontend a `CORS_ORIGINS` nel backend.

## Routing, sessione e configurazione

| Area            | Percorso e responsabilità                                                                                                                                        |
| --------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Accesso         | `/login` apre la pagina pubblica. `authGuard` verifica la sessione per le route protette sotto `/shell`.                                                         |
| Chat            | `/shell/chat` carica in lazy loading cronologia, risposte, attività dell’agente e citazioni.                                                                     |
| Documenti       | `/shell/documents` carica in lazy loading elenco, upload multiplo, esiti per file e anteprima.                                                                   |
| Amministrazione | L’avatar della toolbar apre un dialog Material per scegliere LangGraph o LangChain e fare logout. L’agente attivo è un’impostazione globale salvata dal backend. |

In locale il client chiama direttamente `http://localhost:8000`. Nella build
Docker usa `/api` sullo stesso host della SPA. `provideApi` imposta
`withCredentials: true` per il client Angular. Il browser conserva il cookie
di sessione HttpOnly e lo invia con le richieste. La chat via `fetch` usa
`credentials: 'include'` e gestisce esplicitamente la scadenza su HTTP 401.

[Route](src/app/app.routes.ts) · [Configurazione Angular](src/app/app.config.ts) ·
[Ambienti](src/environments/) · [Dialog di amministrazione](src/app/features/shell/components/administration-dialog/)

## Smart Collections

`/shell/collections` elenca le raccolte e mantiene un collegamento ai documenti
indipendenti in `/shell/documents`. Il dettaglio `/shell/collections/:collection_id`
contiene documenti, informazioni, ontologia e accesso alla chat. Il nome alla
creazione è facoltativo: il backend può proporlo dopo il caricamento dei PDF.
Le modifiche ai metadati inviano solo i campi cambiati, preservando l'origine
automatica degli altri campi.

L'editor strutturato mostra classi, gerarchie, proprietà, domain/range, sinonimi
ed evidenze. Le bozze possono essere salvate, approvate o rifiutate; le altre
versioni sono in sola lettura. Il client aggiorna ogni cinque secondi gli stati
persistenti dei job attivi. Una nuova ontologia non impedisce il recupero
vettoriale durante la ricostruzione del grafo.

La chat accetta `collection_id` per una nuova conversazione. Dopo la creazione
legge l'ambito dalla conversazione persistita e disabilita il cambio raccolta.
La cronologia usa lo stesso filtro. Le bozze e le code dei messaggi restano
separate anche passando tra raccolte prima della creazione della conversazione.
La toolbar permette di passare tra italiano e inglese.

L'upload usa lo stesso trasporto NDJSON, con progressi ed esiti per PDF, su
`POST /collections/{collection_id}/documents`. I documenti indipendenti
continuano a usare `POST /documents/bulk`. Le azioni mutanti usano
`ngx-request-lock` per impedire richieste duplicate.

Per rigenerare il client da uno schema OpenAPI esportato, senza avviare il server:

```sh
npx openapi-generator-cli generate -i ../backend/openapi.smart-collections.json -g typescript-angular -o src/app/api --additional-properties=supportsES6=true,stringEnums=true
```

## Client API e streaming

Il client TypeScript Angular in `src/app/api/` è generato dallo schema
FastAPI. Con il backend in ascolto sulla porta `8000` e Java disponibile
nel PATH, rigeneralo da `frontend/` dopo le modifiche al contratto HTTP.

```sh
npm run generate:api
```

La versione di OpenAPI Generator è fissata in
[`openapitools.json`](openapitools.json).

- **Chat.** `ChatStreamService` usa `fetch` e `ReadableStream` per leggere
  progressivamente l’NDJSON di `POST /conversations/{id}/messages/stream`.
  Il pannello di amministrazione seleziona Vector RAG, GraphRAG o Hybrid
  GraphRAG per i prossimi messaggi. Il pannello salva la scelta insieme alle
  impostazioni dell’agente e il backend la applica alla chat.
  Un decoder UTF-8 conserva le righe spezzate fra pacchetti. Il flusso mostra
  l’avanzamento degli strumenti e poi il testo finale, le citazioni e lo
  stato della verifica. Il servizio di invio gestisce l’annullamento con
  `AbortController`. [Stream della chat](src/app/features/chat/state/chat-stream.ts)
- **Upload.** Il servizio documenti chiede NDJSON a `POST /documents/bulk`
  e usa gli eventi di progresso di Angular HttpClient con backend XHR per
  aggiornare l’interfaccia con l’esito dei singoli PDF.
  [Upload documenti](src/app/core/services/documents/document-upload.ts)
- **Citazioni.** L’anteprima carica il PDF come binario con il cookie di
  sessione. Il visualizzatore basato su `ngx-extended-pdf-viewer` apre la
  pagina del riferimento e la chat mostra l’estratto restituito dall’API.
  [Download PDF](src/app/core/services/documents/document-file.ts) ·
  [Visualizzatore](src/app/shared/components/pdf-viewer/)

## Build, test e Docker

```sh
npm run build
npm run lint
npm install --no-save --package-lock=false jsdom
npm test -- --watch=false
```

Angular CLI esegue i test con Vitest. L’installazione di `jsdom` fornisce
l’ambiente DOM usato dai test, come nel workflow CI.

`npm run build:docker` combina le configurazioni `production,docker`. Il
Dockerfile compila con Node e copia la build browser in Nginx. Nginx gestisce
le route della SPA e inoltra `/api/` a `backend:8000`, rimuovendo il
prefisso. Il buffering del proxy è disabilitato per lo streaming, il limite
del body è 51 MiB e i timeout del proxy sono 300 secondi. Gli asset PDF.js
`.mjs` e `.wasm` hanno regole MIME dedicate.

[Build Angular](angular.json) · [Dockerfile](Dockerfile) · [Nginx](nginx.conf)
