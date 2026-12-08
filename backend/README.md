# Backend Agentic RAG

API FastAPI su Python 3.13, servita da Uvicorn. SQLAlchemy e psycopg gestiscono
PostgreSQL 18 con pgvector. Il gateway OmniRoute serve gli embedding di Jina
Text Small, il reranking e i modelli per la generazione e verifica delle risposte.

## Avvio locale

Per usare tutti i servizi in container, segui il [README generale](../README.md).
Per eseguire solo FastAPI sulla macchina host, avvia PostgreSQL dalla root.

```sh
docker compose up -d --wait db
```

Da `backend/`, installa `uv` 0.9.26 e sincronizza l’ambiente Python 3.13.
`pyproject.toml` dichiara le dipendenze e `uv.lock` fissa le versioni usate
in sviluppo, in CI e nell’immagine Docker. Per il solo runtime, usa `--no-dev`
al posto di `--group dev`.

```sh
uv sync --locked --python 3.13 --group dev
```

In PowerShell attiva l’ambiente e prepara la configurazione.

```powershell
.\.venv\Scripts\Activate.ps1
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Su Linux e macOS esegui `source .venv/bin/activate` e
`cp -n .env.example .env`.

Per gli ambienti che usano `pip`, crea un ambiente con `py -3.13 -m venv .venv`
su Windows o `python3.13 -m venv .venv` su Linux e macOS. Attivalo con i comandi
sopra. Su Windows installa con `python -m pip install -r requirements.txt`.
Su Linux e macOS filtra i due pacchetti Windows dal manifest UTF-16.

```sh
python -c 'from pathlib import Path; lines = Path("requirements.txt").read_text(encoding="utf-16").splitlines(); Path(".venv/requirements-linux.txt").write_text(chr(10).join(line for line in lines if not line.startswith(("pywin32==", "win32_setctime=="))) + chr(10))'
python -m pip install -r .venv/requirements-linux.txt
```

Configura il gateway in `.env`, quindi esegui da `backend/`.

```sh
python -m app.database.migrations
python -m app.database.check_connection
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Swagger è su [localhost:8000/docs](http://localhost:8000/docs) e lo schema
OpenAPI su [localhost:8000/openapi.json](http://localhost:8000/openapi.json).
Il worker si avvia con `python -m app.jobs`. RDFLib carica lo store `Oxigraph`
tramite il plugin `oxrdflib`, installato con le dipendenze runtime.

| Configurazione                                                                                     | Uso                                                                                                                                                                                                              |
| -------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `OMNIROUTE_URL`, `OPEN_AI_URL`, `OMNIROUTE_API_KEY`, `OMNIROUTE_MODEL`                             | Endpoint di completamento, URL base, credenziale e modello del gateway. In Compose gli URL sono impostati da `DOCKER_OMNIROUTE_URL` e `DOCKER_OPEN_AI_URL` della root, con default `host.docker.internal:20128`. |
| `POSTGRES_*`                                                                                       | Connessione al DB. In locale la porta pubblicata predefinita è `5433`. In Compose il backend usa `db:5432` e le credenziali definite nello stack.                                                                |
| `EMBEDDING_MODEL`, `RERANKER_MODEL`                                                                | Default `jina-ai/jina-embeddings-v5-text-small` e `jina-ai/jina-reranker-v2-base-multilingual`. Imposta `RERANKER_MODEL=` per disabilitare il riordino. |
| `CHUNKING_TOKENIZER_PATH`, `INGESTION_EMBEDDING_BATCH_SIZE`                                          | Percorso facoltativo di un `tokenizer.json` locale e dimensione del batch del worker, predefinita a `64`. |
| `GROUNDING_MODEL`, `GROUNDING_TIMEOUT_SECONDS`                                                     | Modello facoltativo per la verifica, con fallback a `OMNIROUTE_MODEL`, e budget temporale facoltativo condiviso dai controlli di grounding.                                                                      |
| `AGENT_HISTORY_WINDOW`                                                                             | Numero massimo di messaggi recenti forniti all’agente, con default `12`.                                                                                                                                         |
| `AUTH_USERNAME`, `AUTH_PASSWORD_HASH`, `AUTH_SESSION_SECRET`, `AUTH_COOKIE_SECURE`, `CORS_ORIGINS` | Credenziali, firma e trasporto del cookie, origini autorizzate. La procedura per generare le credenziali è nel [README generale](../README.md#2-configura-laccesso).                                             |

## Indicizzazione e retrieval

La proposta dell'ontologia usa `ONTOLOGY_MODEL` (default `auto/best-reasoning`)
sullo stesso endpoint OmniRoute e con la stessa credenziale del backend.
`ONTOLOGY_REASONING_EFFORT` imposta il reasoning, `ONTOLOGY_TIMEOUT_SECONDS`
il timeout per tentativo (default180s), `ONTOLOGY_MAX_TOKENS` il budget di
generazione (default8192), `ONTOLOGY_MAX_CLASSES` e `ONTOLOGY_MAX_RELATIONS`
le dimensioni massime della proposta (default12 e20). Il budget di token può
includere il ragionamento secondo il provider scelto dal gateway. Le proposte
oltre i limiti vengono rifiutate, senza troncare classi o riferimenti.
I retry rimangono gestiti dal worker persistente.

Configura queste variabili in `backend/.env`, usando `backend/.env.example`
come unico template: Compose le carica tramite `env_file` e Python locale
legge lo stesso file dalla cartella backend. Dopo una modifica ricrea il backend. La configurazione della
chat e della generazione dei metadati rimane indipendente da questi override.

Il frontend usa `POST /ingestion/jobs` per accettare i PDF e avviare un lavoro
persistente. La risposta `202` conferma la presa in carico; il documento diventa
ricercabile quando il lavoro raggiunge `ready`. Il caricamento HTTP e le fasi
di estrazione, chunking, embedding e salvataggio hanno avanzamenti separati.
`GET /ingestion/jobs?collection_id=UUID` recupera i lavori della raccolta anche
dopo un refresh; senza parametro recupera solo quelli indipendenti.
`POST /ingestion/jobs/{id}/retry` riprova un errore con sorgente ancora disponibile;
`POST /ingestion/jobs/{id}/cancel` annulla un singolo lavoro. Le chiavi UUID
`idempotency_keys`, una per file, evitano duplicati quando la risposta HTTP va persa.
Gli endpoint sincroni precedenti restano disponibili per compatibilità.

Il worker Procrastinate viene eseguito separatamente da FastAPI. Dopo il comando
di bootstrap, in un secondo terminale con lo stesso ambiente avviare
`python -m app.jobs`. Compose avvia automaticamente il servizio `worker` dopo
il backend. Lo schema applicativo viene aggiornato con revisioni Alembic;
il worker inizializza lo schema separato `rag_jobs` gestito dalla libreria.
Una lavorazione interrotta viene recuperata dopo
la scadenza del lease. Per default viene elaborato un PDF alla volta, con batch
di 16 embedding, al massimo 20 lavori attivi e 200MiB di sorgenti temporanee.
Le sorgenti dei lavori completati o annullati vengono rimosse dalla coda;
quelle degli errori riprovabili restano disponibili per 24 ore. I metadati della
coda scadono dopo 7 giorni; i documenti salvati restano nella raccolta.

I record applicativi costituiscono l'outbox transazionale: il worker inoltra
soltanto lavori già confermati, identificati da UUID e revisione. Procrastinate
gestisce la consegna; avanzamento, quote, tentativi e lease di pubblicazione
rimangono controlli del dominio. Prima di riconsegnare un task interrotto,
il recupero revoca il token del vecchio proprietario. Le continuazioni del
grafo conservano i checkpoint e non consumano un tentativo di errore. La
riconciliazione parte ogni due secondi su un esecutore distinto, anche quando
gli esecutori dei documenti sono occupati. I metadati terminali della libreria
vengono eliminati dopo 24 ore; la cronologia API segue i limiti sopra indicati.
Gli aggiornamenti futuri della versione Procrastinate richiedono anche le
migrazioni ufficiali del suo schema, senza ricreare `rag_jobs`.

I limiti di elaborazione predefiniti sono 1000 pagine, 10 milioni di caratteri
estratti e 20.000 chunk. Il superamento genera un errore esplicito, senza un
indice parziale. I PDF scansionati richiedono OCR prima del caricamento.
Le variabili `INGESTION_*` sono descritte in [`.env.example`](.env.example).
Compose applica al backend un limite di memoria di 4GiB, modificabile con
`BACKEND_MEMORY_LIMIT` nell'ambiente Compose. Il limite contiene l'uso del
container; il parser PDF può comunque avere picchi durante la decompressione.

L'indice RDF viene elaborato a tranche (`GRAPH_INDEX_SLICE_SECONDS`, default 120).
I risultati validati di ciascun chunk vengono conservati, così una ripresa
non ripete le chiamate già completate. Un errore in un documento non blocca
gli altri. La ricerca vettoriale è utilizzabile mentre il grafo è in coda.
La ripresa ordinaria conserva i checkpoint; `force=true` nell'endpoint di
reindicizzazione del documento li elimina. L'eventuale snapshot precedente
resta leggibile fino alla pubblicazione atomica del nuovo grafo.

Le raccolte delimitano ricerca, conversazioni e ontologie. Per una ricerca
diretta usa `POST /retrieval?collection_id=UUID`; per una nuova chat usa
`POST /conversations?collection_id=UUID`. I turni successivi leggono la raccolta
dal database e non possono cambiarla. L'assenza del parametro seleziona lo
spazio dei documenti indipendenti. Gli endpoint di gestione sono sotto
`/collections`; [contratti, schema e job](../docs/SMART_COLLECTIONS.md).

1. `pypdf` estrae il testo conservando numeri e contenuto delle pagine. I PDF
   devono contenere testo estraibile. I file scansionati richiedono OCR a monte.
2. La preparazione del testo ricongiunge le probabili continuazioni tra pagine
   adiacenti. `HierarchicalNodeParser` di LlamaIndex usa `SentenceSplitter`
   per generare nodi padre da 480 token e foglie con un obiettivo di 192 token.
   Al primo utilizzo il backend carica il tokenizer multilingue da Hugging
   Face e lo mette in cache. Se il backend non può raggiungere Hugging Face,
   indica una copia locale del `tokenizer.json` con `CHUNKING_TOKENIZER_PATH`.
3. Il backend invia in batch le foglie a `${OPEN_AI_URL}/embeddings`, con
   `task=retrieval.passage` e `dimensions=768`. Padre e foglie risiedono in
   `document_chunks`. `parent_id` collega ogni foglia al padre e `source_spans`
   conserva in JSONB gli estratti e gli offset nelle pagine originali.
4. Il backend invia la domanda con `task=retrieval.query`. pgvector seleziona
   per similarità coseno le foglie dei documenti indicizzati con il modello
   configurato. Quando richiesto, `${OPEN_AI_URL}/rerank` riordina i candidati.
   Se il reranker è indisponibile, rimane valido l’ordine della ricerca.
   Nel flusso LangGraph, più foglie dello stesso padre possono essere
   sostituite dal padre prima della valutazione di pertinenza.

[Estrazione PDF](app/services/pdf_extractor.py) ·
[Chunking](app/services/chunking.py) ·
[Retrieval](app/services/retrieval.py) ·
[Persistenza](app/repositories/document/postgres.py)

## Retrieval dei documenti

| Modalità            | Valore API | Come recupera le evidenze                                                                                                                                                                                                                                                            |
| ------------------- | ---------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **Vector RAG**      | `vector`   | Confronta l’embedding della domanda con quelli dei chunk in pgvector. Il reranker, quando richiesto e configurato, riordina i candidati.                                                                                                                                             |
| **GraphRAG**        | `graph`    | Collega le entità della domanda al grafo RDF e interroga le loro relazioni con query SPARQL parametrizzate, fino a due passaggi. Restituisce i chunk originali che sostengono le relazioni. Se il grafo è indisponibile o privo di evidenze pertinenti, restituisce una lista vuota. |
| **Hybrid GraphRAG** | `hybrid`   | Esegue entrambe le ricerche e combina le graduatorie con Reciprocal Rank Fusion (RRF). Deduplica per ID del chunk e registra i canali che hanno trovato ogni passaggio. Se un solo canale restituisce evidenze, usa i risultati di quel canale.                                      |

OWL-RL può dare priorità a relazioni inverse, per esempio `hasPart` a partire
da `partOf`. La citazione rimanda al passaggio che documenta la relazione
di partenza. Sia LangGraph sia LangChain applicano i controlli di pertinenza e
grounding alle evidenze documentali. [Retrieval a grafo](app/knowledge_graph/graph_retrieval.py)

Quando le relazioni non forniscono chunk validi, GraphRAG cerca le menzioni
documentate delle entità. Può includere il chunk padre se contiene l’estratto
originale della menzione. Questo percorso è riportato come `entity_mentions`
nella traccia GraphRAG.

`GROUNDING_REASONING_EFFORT` permette di regolare il solo verificatore delle
fonti. Se omesso, il verificatore usa `LLM_REASONING_EFFORT`.

### Scelta della modalità

Dal **Pannello di amministrazione** dell’avatar seleziona la modalità e premi
**Salva**. L’impostazione è globale e risiede in PostgreSQL, nella stessa riga
di `agent_settings` che contiene l’agente attivo. Il valore iniziale è
`vector`. Via API, `GET /agent-settings` legge la configurazione e
`PUT /agent-settings` accetta anche il solo campo `retrieval_mode`.

Il backend legge la modalità salvata per ogni richiesta di ricerca diretta
e per ogni messaggio di conversazione.

### Indicizzazione del grafo

Con `GRAPH_AUTO_INDEX=true`, valore predefinito, il backend indicizza
il grafo della raccolta tramite job persistente dopo aver salvato l'indice
vettoriale. I PDF indipendenti non attivano questa elaborazione. L'estrattore
identifica entità e relazioni dai chunk e verifica le citazioni contro il
testo originale delle pagine. PostgreSQL conserva uno snapshot RDF per
documento. Per indicizzare i PDF già presenti, esegui dalla root:

```sh
docker compose exec backend python -m app.knowledge_graph.indexing
```

Aggiungi `--document-id UUID` per elaborare un singolo PDF. Le API
`GET /knowledge-graph/stats` e `GET /knowledge-graph/documents/{id}`
mostrano disponibilità e stato. `POST /knowledge-graph/documents/{id}/reindex`
avvia una nuova indicizzazione. `GRAPH_RETRIEVAL_HOPS` imposta uno o due
passaggi, con default due. `GRAPH_RETRIEVAL_MAX_BYTES` limita la dimensione
complessiva degli snapshot caricati in memoria, con default 4 MiB.

Imposta `GRAPH_INDEX_MODEL` in `backend/.env` con l’alias esatto di OmniRoute.
Il modello deve supportare le risposte strutturate tramite chiamata a funzione.
Se il valore è vuoto, l’estrazione usa `OMNIROUTE_MODEL`. La proposta
dell’ontologia usa `ONTOLOGY_MODEL`. In Compose, applica una modifica al file
ricreando backend e worker con `docker compose up -d backend worker`. Al primo
aggiornamento del codice, aggiungi `--build` per applicare anche la migrazione.

Il nuovo alias si applica ai prossimi job. Alla ripresa di un’indicizzazione,
il worker ricrea i checkpoint associati a un alias diverso o privo di
provenienza. Gli snapshot già pronti restano consultabili. Per rigenerarne
uno, usa l’endpoint di reindicizzazione con `force=true`. Per confrontare
modelli specifici usa alias diretti del provider. Gli alias dinamici `auto/*`
delegano la scelta di ogni richiesta a OmniRoute.

`GRAPH_INDEX_REASONING_EFFORT` regola il ragionamento dell’estrattore con
default `low`. `GRAPH_INDEX_MAX_CONCURRENCY` limita le chiamate parallele al
gateway per documento, con default 5.

### Prova via API

Dopo l’accesso, seleziona **Hybrid GraphRAG** dal pannello di amministrazione
oppure imposta `{"retrieval_mode": "hybrid"}` tramite `PUT /agent-settings`.
In Swagger, invia questo JSON a `POST /retrieval`.

```json
{
  "query": "Come funziona il meccanismo di attenzione nel Transformer?",
  "top_k": 10,
  "rerank": true
}
```

La risposta riporta `retrieval_mode` per la modalità letta dalle impostazioni,
`effective_mode` per quella effettiva, `channels` per la provenienza dei
chunk e `graph_status` per il motivo di un eventuale fallback o dell’assenza
di evidenze a grafo. Per esempio, `not_indexed` indica che il grafo non è
ancora indicizzato. [Architettura e benchmark GraphRAG](../docs/GRAPH_RAG_ARCHITECTURE.md)

## Agenti e citazioni

### Varianti da valutare

Usa un database e un backend di test dedicati. Esegui `python -m app.database.migrations`
per applicare la revisione `20261121_document_fts`, che indicizza i chunk già presenti
senza rigenerare gli embedding. Prova e misura la creazione dell'indice su una copia prima
di pianificare l'upgrade di un database in uso.

| Impostazione | Percorso di prova |
|---|---|
| `RETRIEVAL_LEXICAL=true` | Aggiunge la graduatoria full-text al retrieval ibrido di API e agenti. |
| `RETRIEVAL_RERANK_AFTER_FUSION=true` | Applica il cross-encoder al pool fuso nel retrieval ibrido di API e agenti. |
| `GRAPH_HYBRID_ALLOW_PARTIAL=true` | Usa gli snapshot compatibili con l'ontologia attiva anche durante l'indicizzazione. `graph_status=partial_coverage` segnala che manca almeno uno snapshot. La modalità `graph` richiede la copertura completa. |
| `GRAPH_VERIFY_PATHS=true` | Valida le fonti RDF per premessa e inoltra al grader soltanto cammini completi rispetto ai passaggi disponibili. |
| `ONTOLOGY_DIVERSIFY_SAMPLES=true` | Seleziona un campione più vario per le nuove proposte di ontologia e richiede una citazione verificabile per ogni voce. |
| `SINGLE_QUERY_PLAN=true` | Con `QUERY_UNDERSTANDING_ENABLED=true`, usa la domanda originale come base del planner e subordina la seconda ricerca all'esito della prima. |
| `AGENT_TURN_METRICS=true` | Scrive una riga `conversation_phase_metrics` per turno con durate, contatori e identificatori. Include turni riusciti, falliti e interrotti. |
| `AGENT_TOOL_REUSE=langchain`, `langgraph` o `both` | Riutilizza la stessa lettura di pagina e il giudizio completo equivalente all'interno di un turno. Il controllo usa `off`. |

Le varianti partono disattivate. Il benchmark confronta le opzioni sperimentali con le
impostazioni correnti prima di un'eventuale attivazione predefinita. Il campionamento
si applica alle nuove proposte. La strategia registrata su ciascuna proposta determina
quale regola di validazione usare durante modifica e approvazione.

Per un confronto in-process, prepara una collezione di test con i documenti del
dataset e applica le migrazioni. Esegui il benchmark da `backend/`.

```text
python -m benchmarks.rag_quality --gold benchmarks/rag_quality_smoke.json --validate-only
python -m benchmarks.retrieval_variants --dataset benchmarks/synthetic_qualification.json --collection-id <UUID> --output retrieval-qualification.json --compare-ann
```

Il report confronta le quattro configurazioni con la profondità nativa e a pari
profondità. Tiene separati provenienza lessicale, stato del grafo e cammini RDF
verificati. Per le conversazioni, `python -m benchmarks.graph_rag --help` mostra
come incrociare `--answer-runtime` e `--answer-transport`. Usa un'istanza dedicata
per quel driver, perché modifica e ripristina le impostazioni globali. I casi
con risposte e generazione richiedono un profilo modello per la valutazione.

L'override `docker-compose.rag-qualification.yml` pubblica l'API di prova su
`127.0.0.1:58000`. Usalo con il progetto Compose `rag-quality-test` e con
credenziali, volumi e gateway di valutazione dedicati. Esegui i tre parser
come processi separati nel banco prova. Il container applicativo usa pypdf.

[Procedura ed esiti della qualificazione](../docs/superpowers/specs/2026-12-04-rag-quality-results.md) ·
[Piano e soglie di valutazione](../docs/superpowers/plans/2026-12-04-rag-quality.md)

### Approvazione delle ontologie e risoluzione delle sigle

L'ontologia esporta le etichette preferite e alternative con SKOS e mantiene
`rdfs:label` per le ricerche esistenti. `ONTOLOGY_SHACL_VALIDATE=true` attiva un
controllo del Turtle prima di approvare una bozza. Il controllo verifica tipi,
dominio e codominio delle relazioni e la corrispondenza delle evidenze con la
proposta. La verifica della citazione sulla pagina archiviata avviene prima del
controllo SHACL. Ogni bozza conserva la propria politica sulle evidenze.

Per il profilo locale con SHACL, installare le dipendenze in un ambiente già
configurato per il backend con `uv pip install --no-deps -r benchmarks/requirements-ontology-eval.txt`.
L'immagine Docker del backend installa il validatore SHACL di default. La
validazione delle approvazioni è attiva con `ONTOLOGY_SHACL_VALIDATE=true`,
come in `backend/.env.example`. Per aggiornare un'immagine esistente, eseguire
dalla radice del progetto:

```text
docker compose build backend
docker compose up -d --no-build --force-recreate --wait backend worker
```

Per disattivare il controllo sulle approvazioni successive, impostare
`ONTOLOGY_SHACL_VALIDATE=false` e ricreare l'API. Per produrre l'immagine di
controllo del benchmark, usare `docker compose build --build-arg
INSTALL_ONTOLOGY_SHACL=0 backend`. Se il flag di validazione è attivo e il
validatore manca, l'approvazione restituisce `503`.

Il worker supporta `GRAPH_RESOLVE_DOCUMENT_ALIASES=true` per collegare tra chunk
una sigla dichiarata esplicitamente nello stesso PDF. Il collegamento richiede
una sola espansione con evidenza verificata del tipo previsto e conserva le
citazioni dei singoli fatti. Entrambi i flag sono disattivati per impostazione
iniziale. Per applicare o ritirare il profilo su uno snapshot esistente,
ricreare il worker con il flag desiderato, richiedere
`POST /knowledge-graph/documents/{id}/reindex?collection_id={id_raccolta}` e
attendere `ready` su `GET /knowledge-graph/documents/{id}?collection_id={id_raccolta}`.
Il reindex per documento può riusare i checkpoint compatibili e rigenera il
risultato dagli input disponibili in quel momento.

Il benchmark delle ontologie registra `entity_review` per ogni campionamento.
I contatori riportano le menzioni uniche considerate, quelle oltre il limite di
500 e le coppie simili tra PDF distinti con lo stesso tipo. RapidFuzz seleziona
fino a cinque candidati per menzione, con soglia 90 su 100 e prima della
deduplicazione delle coppie. Il confronto dei campionamenti usa entrambi i bracci
con la risoluzione documentale disattivata.

[Piano del profilo ontologia e grafo](../docs/superpowers/plans/2026-12-04-ontology-knowledge-graph.md)

### Comprensione della domanda

La comprensione semantica delle domande è opt-in: `QUERY_UNDERSTANDING_ENABLED`
ha default `false`. Per provarla abilita `QUERY_UNDERSTANDING_ENABLED=true`
nell'ambiente di uno stack di valutazione dedicato e ricrea il backend.
Il rollback consiste nel ripristinare `false` e ricreare il backend; RDF e
conversazioni esistenti non richiedono migrazioni o reindicizzazione.
Il planner usa lo stesso modello configurato per la chat con reasoning `low`
locale al ruolo, senza cambiare l'impostazione principale: al massimo una
chiamata separata per turno, timeout 8 secondi, zero retry del provider e
768 token di output. Restano due tentativi logici di ricerca e il limite
LangChain di 12 chiamate nel ciclo principale. In modalità `graph` non
si usano embedding, ricerca vettoriale o ricerca testuale nell'intero documento.

Il dataset `benchmarks/query_understanding.json` contiene domande IT/EN e
varianti AI/IA con fonti reali già presenti; non caricare PDF sintetici e non
reindicizzare per questa prova. La definizione annotata è sulla pagina PDF
fisica 3 (pagina stampata 2), distinta dall'introduzione sulla pagina fisica 2.
Nello snapshot ispezionato la pagina 3 manca di evidenze a grafo: una risposta
limitata è un esito sicuro, non un recupero completo della definizione.
Le metriche `answer_citation_recall` e `answer_evidence_complete` usano le
citazioni effettive dello stream e restano separate da precision/recall del
`/retrieval` grezzo. Per protocollo, limiti e gate di rilascio consulta il
[benchmark di comprensione delle domande](../docs/GRAPH_RAG_ARCHITECTURE.md#comprensione-delle-domande-e-rollout).

- **LangGraph**, predefinito, usa un grafo esplicito per instradare la domanda.
  Per le domande sui documenti il grafo ricerca, valuta la pertinenza, integra
  evidenze dalle pagine quando necessario, genera una bozza e verifica il
  grounding. [Implementazione LangGraph](app/agents/langgraph_rag.py)
- **LangChain** delega al modello la scelta degli strumenti di ricerca,
  lettura e verifica. [Implementazione LangChain](app/agents/langchaing_rag.py)
- La selezione dell’agente è globale e persistita in `agent_settings`. Viene
  letta per ogni richiesta di conversazione. Il messaggio dell’assistente
  conserva il proprio `agent_type`, anche se l’impostazione cambia dopo.
- Le citazioni collegano i messaggi ai chunk verificati tramite
  `conversation_message_chunks`. Un chunk che attraversa più pagine può
  esporre un estratto per ciascuna pagina. Eliminare il PDF rimuove i relativi
  riferimenti anche dallo storico.

## API

Le route applicative protette usano una sessione con cookie firmato, HttpOnly
e SameSite Lax. Il backend controlla l’origine delle richieste che modificano
dati. In Docker il browser accede alle route tramite `/api`, che Nginx rimuove
prima di inoltrare la richiesta.

| Route FastAPI                                                                                                       | Funzione                                                                                                                                                                                 |
| ------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET /health`                                                                                                       | Health check.                                                                                                                                                                            |
| `POST /auth/login`, `GET /auth/me`, `POST /auth/logout`                                                             | Apertura, lettura e chiusura della sessione.                                                                                                                                             |
| `GET /agent-settings`, `PUT /agent-settings`                                                                        | Legge e aggiorna agente attivo e modalità di ricerca globali. Il PUT accetta anche un solo campo.                                                                                        |
| `GET /documents`, `POST /documents`, `GET /documents/{id}`, `DELETE /documents/{id}`, `GET /documents/{id}/file`    | Elenco, upload singolo, metadati, eliminazione e download del PDF.                                                                                                                       |
| `POST /documents/bulk`                                                                                              | Upload multipart di massimo 10 PDF, 20 MiB per file e 50 MiB complessivi di file. Con `Accept: application/x-ndjson` emette un risultato per file, altrimenti restituisce un array JSON. |
| `POST /retrieval`                                                                                                   | Ricerca diretta nella modalità salvata in `agent_settings`.                                                                                                                              |
| `GET /knowledge-graph/stats`, `GET /knowledge-graph/documents/{id}`, `POST /knowledge-graph/documents/{id}/reindex` | Disponibilità, stato e reindicizzazione RDF.                                                                                                                                             |
| `POST /chat`                                                                                                        | RAG a richiesta singola, con visualizzazione degli embedding facoltativa.                                                                                                                |
| `POST /conversations`, `GET /conversations`, `GET /conversations/{id}`, `DELETE /conversations/{id}`                | Creazione, elenco, dettaglio ed eliminazione delle conversazioni.                                                                                                                        |
| `POST /conversations/{id}/messages`                                                                                 | Risposta sincrona. Accetta un form multipart con domanda e PDF facoltativo.                                                                                                              |
| `POST /conversations/{id}/messages/stream`                                                                          | Riceve la domanda in JSON e restituisce eventi NDJSON `tool_activity`, `content`, `citations`, `done` o `error`. L’evento `content` contiene la risposta finale.                         |

## Schema e test

`python -m app.database.migrations` applica le revisioni Alembic prima di
Uvicorn, anche in Docker. Il database vuoto riceve pgvector, tabelle, indici
e tutte le revisioni a partire da `20261113_baseline`. Gli avvii successivi sono idempotenti.
Il valore iniziale della modalità di ricerca è `vector`.

Per un database esistente non ancora versionato, prima del primo avvio della
nuova immagine eseguire esplicitamente, dopo backup e revisione dello schema:

```sh
python -m app.database.migrations --stamp-existing
# Oppure dalla radice del progetto, senza avviare il server:
docker compose run --rm --no-deps backend python -m app.database.migrations --stamp-existing
```

L'adozione confronta tabelle, colonne, tipi, default, indici e vincoli tramite
Alembic; verifica inoltre le colonne delle chiavi primarie e le espressioni
CHECK normalizzate da PostgreSQL in tabelle temporanee. Una differenza blocca
lo stamp, senza adattare o cancellare dati. Il downgrade della baseline è
disabilitato perché eliminerebbe documenti. Il vecchio `create_tables()` resta
un'utilità di compatibilità; non è il comando di avvio del container.
I comandi e il modello
dei dati sono descritti nella [documentazione GraphRAG](../docs/GRAPH_RAG_ARCHITECTURE.md).

### Aggiornare gli embedding dei documenti esistenti

La migrazione `20261121_embedding_model` aggiunge il modello associato a
ogni documento. I vettori prodotti prima della migrazione restano archiviati
e vengono esclusi dalla ricerca vettoriale fino all’aggiornamento. I documenti
restano disponibili per la ricerca lessicale e per GraphRAG.

Dopo aver applicato le migrazioni, esegui da `backend/` il comando per la
raccolta da aggiornare, oppure seleziona i documenti senza raccolta.

```sh
python -m app.database.reembed --collection-id <UUID>
python -m app.database.reembed --unassigned
```

Con Compose esegui dalla radice `docker compose run --rm --no-deps backend
python -m app.database.reembed` seguito da `--collection-id <UUID>` oppure
`--unassigned`. Il comando invia al gateway i testi dei passaggi già indicizzati
e aggiorna i vettori un documento alla volta. PDF, chunk, riferimenti e grafo
restano disponibili. In caso di interruzione, rilancia lo stesso comando per
riprendere dai documenti ancora da aggiornare.

### Test

Da `backend/` con l’ambiente Python attivo. Usa il gruppo `dev` con `uv`.
Se hai preparato l’ambiente con `pip`, esegui prima
`python -m pip install -r requirements-dev.txt`.

```sh
python -m pytest -q tests --ignore=tests/integration
python -m ruff format --check app tests
```

Per includere i test di integrazione, imposta `TEST_DATABASE_URL` su un
database PostgreSQL dedicato ai test con pgvector disponibile e riesegui
`python -m pytest -q tests`. Le fixture possono creare tabelle e scrivere dati.
