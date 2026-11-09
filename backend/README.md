# Backend Agentic RAG

API FastAPI su Python 3.13, servita da Uvicorn. SQLAlchemy e psycopg gestiscono
PostgreSQL 18 con pgvector. FastEmbed calcola gli embedding in locale e può
riordinare i risultati con un reranker. Generazione e verifica delle risposte
passano per il gateway LLM compatibile con OpenAI configurato nell’ambiente.

## Avvio locale

Per usare tutti i servizi in container, segui il [README generale](../README.md).
Per eseguire solo FastAPI sulla macchina host, avvia PostgreSQL dalla root.

```sh
docker compose up -d --wait db
```

Da `backend/`, crea l’ambiente Python. L’esempio usa PowerShell.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Su Linux e macOS, usa `python3.13 -m venv .venv` e `source .venv/bin/activate`.
Il file dei requisiti è UTF-16 e include pacchetti Windows. Installa gli altri
con lo stesso filtro usato in Docker e CI.

```sh
python -c 'from pathlib import Path; lines = Path("requirements.txt").read_text(encoding="utf-16").splitlines(); Path(".venv/requirements-linux.txt").write_text(chr(10).join(line for line in lines if not line.startswith(("pywin32==", "win32_setctime=="))) + chr(10))'
python -m pip install -r .venv/requirements-linux.txt
cp -n .env.example .env
```

Configura il gateway in `.env`, quindi esegui da `backend/`.

```sh
python -m app.database.initialize_db
python -m app.database.check_connection
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Swagger è su [localhost:8000/docs](http://localhost:8000/docs) e lo schema
OpenAPI su [localhost:8000/openapi.json](http://localhost:8000/openapi.json).

| Configurazione | Uso |
| --- | --- |
| `OMNIROUTE_URL`, `OPEN_AI_URL`, `OMNIROUTE_API_KEY`, `OMNIROUTE_MODEL` | Endpoint di completamento, URL base, credenziale e modello del gateway. In Compose gli URL sono impostati da `DOCKER_OMNIROUTE_URL` e `DOCKER_OPEN_AI_URL` della root, con default `host.docker.internal:20128`. |
| `POSTGRES_*` | Connessione al DB. In locale la porta pubblicata predefinita è `5433`. In Compose il backend usa `db:5432` e le credenziali definite nello stack. |
| `EMBEDDING_MODEL`, `RERANKER_MODEL` | Modello di embedding multilingue MPNet e reranker Jina multilingue per impostazione predefinita. Il modello di embedding deve produrre vettori a 768 dimensioni. |
| `GROUNDING_MODEL`, `GROUNDING_TIMEOUT_SECONDS` | Modello facoltativo per la verifica, con fallback a `OMNIROUTE_MODEL`, e budget temporale facoltativo condiviso dai controlli di grounding. |
| `AGENT_HISTORY_WINDOW` | Numero massimo di messaggi recenti forniti all’agente, con default `12`. |
| `AUTH_USERNAME`, `AUTH_PASSWORD_HASH`, `AUTH_SESSION_SECRET`, `AUTH_COOKIE_SECURE`, `CORS_ORIGINS` | Credenziali, firma e trasporto del cookie, origini autorizzate. La procedura per generare le credenziali è nel [README generale](../README.md#2-configura-laccesso). |

## Indicizzazione e retrieval

1. `pypdf` estrae il testo conservando numeri e contenuto delle pagine. I PDF
   devono contenere testo estraibile. I file scansionati richiedono OCR a monte.
2. La preparazione del testo ricongiunge le probabili continuazioni tra pagine
   adiacenti. `HierarchicalNodeParser` di LlamaIndex usa `SentenceSplitter`
   per generare nodi padre da 480 token e foglie con un obiettivo di 192 token,
   ridotto se la finestra del modello di embedding è più piccola.
3. FastEmbed calcola gli embedding delle sole foglie in batch. Padre e foglie
   risiedono in `document_chunks`. `parent_id` è una chiave esterna sulla
   stessa tabella e `source_spans` conserva in JSONB gli estratti e gli offset
   nelle pagine originali.
4. pgvector seleziona le foglie per similarità coseno tramite indice HNSW.
   Quando il reranking è richiesto e disponibile, il cross-encoder riordina
   i candidati. Nel flusso LangGraph, due foglie distinte dello stesso padre
   possono essere sostituite dal padre prima della valutazione di pertinenza.

[Estrazione PDF](app/services/pdf_extractor.py) ·
[Chunking](app/services/chunking.py) ·
[Retrieval](app/services/retrieval.py) ·
[Persistenza](app/repositories/document/postgres.py)

## Agenti e citazioni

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

| Route FastAPI | Funzione |
| --- | --- |
| `GET /health` | Health check. |
| `POST /auth/login`, `GET /auth/me`, `POST /auth/logout` | Apertura, lettura e chiusura della sessione. |
| `GET /agent-settings`, `PUT /agent-settings` | Legge o modifica l’agente attivo. |
| `GET /documents`, `POST /documents`, `GET /documents/{id}`, `DELETE /documents/{id}`, `GET /documents/{id}/file` | Elenco, upload singolo, metadati, eliminazione e download del PDF. |
| `POST /documents/bulk` | Upload multipart di massimo 10 PDF, 20 MiB per file e 50 MiB complessivi di file. Con `Accept: application/x-ndjson` emette un risultato per file, altrimenti restituisce un array JSON. |
| `POST /retrieval` | Ricerca vettoriale diretta. |
| `POST /chat` | RAG a richiesta singola, con visualizzazione degli embedding facoltativa. |
| `POST /conversations`, `GET /conversations`, `GET /conversations/{id}`, `DELETE /conversations/{id}` | Creazione, elenco, dettaglio ed eliminazione delle conversazioni. |
| `POST /conversations/{id}/messages` | Risposta sincrona. Accetta un form multipart con domanda e PDF facoltativo. |
| `POST /conversations/{id}/messages/stream` | Riceve la domanda in JSON e restituisce eventi NDJSON `tool_activity`, `content`, `citations`, `done` o `error`. L’evento `content` contiene la risposta finale. |

## Schema e test

`app.database.initialize_db` abilita pgvector e crea le tabelle mancanti
dai modelli ORM. In Docker viene eseguito prima di Uvicorn. Il bootstrap
applica le definizioni delle colonne al momento della creazione delle tabelle.
Per inizializzare la nuova tabella del Knowledge Graph su un database esistente,
esegui `python -m app.database.initialize_db`. Poi puoi indicizzare i PDF già
presenti con `python -m app.knowledge_graph.indexing`. I comandi e il modello
dei dati sono descritti nelle [fondamenta GraphRAG](../docs/GRAPH_RAG_ARCHITECTURE.md).

Da `backend/` con l’ambiente Python attivo.

```sh
python -m pytest -q tests --ignore=tests/integration
python -m pip install -r requirements-dev.txt
python -m ruff format --check app tests
```

Per includere i test di integrazione, imposta `TEST_DATABASE_URL` su un
database PostgreSQL dedicato ai test con pgvector disponibile e riesegui
`python -m pytest -q tests`. Le fixture possono creare tabelle e scrivere dati.
