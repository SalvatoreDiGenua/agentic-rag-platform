# Agentic RAG Platform

Agentic RAG Platform è una chat per interrogare una raccolta di PDF. L’agente
cerca i passaggi pertinenti e verifica se sostengono la risposta. Le citazioni
rimandano alle pagine originali. Dal pannello dell’avatar puoi alternare
LangGraph e LangChain anche nella stessa conversazione.

Le **Raccolte** separano i domini documentali e le relative chat. Dopo l'upload
il backend propone nome, descrizione e keyword. Puoi generare un'ontologia,
modificarla e approvarla prima di usarla nel Knowledge Graph. I documenti
indipendenti conservano caricamento e chat vettoriale senza configurazione
ontologica. Le API delle raccolte gestiscono i metadati, l’associazione dei
documenti e il ciclo di generazione e approvazione dell’ontologia.

Nelle nuove chat la prima domanda seleziona automaticamente la raccolta tramite
LLM, usando nome, descrizione e keyword. Se il contesto è ambiguo, la domanda
rimane in attesa della tua scelta. Il pulsante **Automatico** accanto al titolo
permette di scegliere prima dell'invio una raccolta o i documenti indipendenti.
La raccolta resta fissa per tutta la conversazione.

[Avvio con Docker](#avvio-con-docker) · [Gestione dei container](#gestione-dei-container) ·
[Frontend](frontend/README.md) · [Backend](backend/README.md)

## Modalità di ricerca

Nel **Pannello di amministrazione**, accessibile dall’avatar, puoi scegliere
come cercare le evidenze nei PDF. La scelta vale per tutte le conversazioni
e resta salvata dopo il riavvio.

- **Vector RAG** cerca i passaggi per similarità semantica con la domanda.
- **GraphRAG** segue le relazioni tra le entità nel grafo di conoscenza.
- **Hybrid GraphRAG** combina i risultati della ricerca vettoriale e a grafo.

Il [README del backend](backend/README.md#retrieval-dei-documenti) spiega
come funzionano le tre modalità, come indicizzare i PDF e come usare le API.

## Avvio con Docker

### 1. Configura il gateway

Installa Docker con Compose v2 e avvia un gateway LLM compatibile con OpenAI
che supporti le chiamate a strumenti. L’esempio usa OmniRoute sulla porta
`20128` della macchina host. Avvia il gateway fuori dallo stack Compose.
OmniRoute serve anche gli embedding di Jina Text Small. Per un archivio già
popolato, segui la procedura di [aggiornamento degli embedding](backend/README.md#aggiornare-gli-embedding-dei-documenti-esistenti).

Esegui i comandi dalla root del repository. Su PowerShell copia il file di
esempio se `backend/.env` non esiste già. Su Linux e macOS usa
`cp -n backend/.env.example backend/.env`.

```powershell
if (-not (Test-Path backend/.env)) {
    Copy-Item backend/.env.example backend/.env
}
```

In `backend/.env`, imposta `OMNIROUTE_API_KEY` e `OMNIROUTE_MODEL`. Se il
gateway usa un altro indirizzo, aggiungi queste variabili al file `.env` nella
root e sostituisci gli URL di esempio.

```dotenv
DOCKER_OMNIROUTE_URL=http://gateway.example:20128/v1/chat/completions
DOCKER_OPEN_AI_URL=http://gateway.example:20128/v1
```

### 2. Configura l’accesso

Se hai già credenziali configurate in `backend/.env`, puoi passare all’avvio.
Per crearne di nuove, costruisci l’immagine del backend e genera l’hash della
password e una chiave casuale per la firma delle sessioni.

```sh
docker compose build backend
docker compose run --rm --no-deps backend python -m app.security.sessions
docker compose run --rm --no-deps backend python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Inserisci i valori ottenuti in `backend/.env`. Mantieni gli apici singoli
intorno all’hash per preservare i caratteri `$`.

```dotenv
AUTH_USERNAME=admin
AUTH_PASSWORD_HASH='incolla-qui-l-hash'
AUTH_SESSION_SECRET=incolla-qui-la-chiave-generata
AUTH_COOKIE_SECURE=false
```

`AUTH_COOKIE_SECURE=false` permette l’accesso su HTTP in locale. Usa
`AUTH_COOKIE_SECURE=true` se servi l’app via HTTPS. Tieni i segreti nei file `.env` locali.

### 3. Avvia lo stack

```sh
docker compose up -d --build
docker compose ps
```

Compose costruisce frontend e backend e scarica l’immagine di PostgreSQL con
pgvector se manca in locale. Il backend inizializza lo schema all’avvio.

| Risorsa | Indirizzo |
| --- | --- |
| Applicazione web | [http://localhost:8080](http://localhost:8080) |
| Swagger UI di FastAPI | [http://localhost:8000/docs](http://localhost:8000/docs) |
| Health check API | [http://localhost:8080/api/health](http://localhost:8080/api/health) |
| PostgreSQL dall’host | `127.0.0.1:5433` |

Accedi, apri **Documenti** e carica i [PDF di esempio](backend/data/).
In **Chat**, prova a chiedere «Come funziona il meccanismo di attenzione nel
Transformer?».

Puoi inviare fino a 10 PDF e 50 MiB per batch. Nginx accetta fino a 51 MiB per
richiesta API, compresi i dati del multipart.

## Architettura

| Servizio Compose | Ruolo |
| --- | --- |
| `frontend` | Angular 22 e TypeScript. Nginx serve l’app su porta 8080 e inoltra le richieste `/api/*` a FastAPI, rimuovendo il prefisso `/api`. |
| `backend` | Python 3.13, FastAPI e Uvicorn. Gestisce sessioni, documenti, ricerca semantica e conversazioni. Usa un gateway LLM compatibile con OpenAI per la generazione e la verifica. |
| `db` | PostgreSQL 18 con pgvector. Conserva documenti, pagine, chunk, vettori e conversazioni. |

Per i dettagli su chunking, agenti, API e sviluppo locale, consulta il
[README backend](backend/README.md). Il [README frontend](frontend/README.md)
descrive routing, streaming e generazione del client TypeScript.
Per usare GraphRAG con PDF già caricati, puoi reindicizzarli per costruire il
grafo. Il benchmark confronta la qualità delle risposte nelle tre modalità di
ricerca.

## Gestione dei container

Esegui i comandi dalla root. Per ricostruire l’intero stack, usa
`docker compose up -d --build`. Su uno stack già avviato, aggiungi `--no-deps`
e indica il servizio per ricostruire e aggiornare solo quel container.

### Frontend o configurazione Nginx

```sh
docker compose up -d --build frontend
```

Se il backend è già in esecuzione, puoi limitare l’operazione al solo frontend.

```sh
docker compose up -d --no-deps --build frontend
```

### Backend

```sh
docker compose up -d --no-deps --build --wait backend
docker compose restart frontend
```

Riavvia il frontend dopo aver ricreato il backend, così Nginx risolve di nuovo
l’indirizzo del container. Se hai modificato solo la configurazione, usa
`docker compose up -d --no-deps --force-recreate --wait backend` e riavvia
il frontend.

### Log, stato e arresto

```sh
docker compose ps
docker compose logs --tail=100 -f backend frontend
docker compose down
```

Il volume `postgres_data` conserva i documenti e le conversazioni.
`model_cache` conserva i modelli scaricati dal backend. L’opzione
`docker compose down -v` elimina entrambi i volumi e i relativi dati.

Per scaricare una versione aggiornata dell’immagine di PostgreSQL selezionata
nel Compose, usa `docker compose pull db`, poi
`docker compose up -d --wait` per applicarla. Per personalizzare porta host
o credenziali del database, imposta gli override Compose `POSTGRES_HOST_PORT`,
`POSTGRES_USER`, `POSTGRES_PASSWORD` e `POSTGRES_DB` nel file opzionale `.env`
della root. L'unico template applicativo è [backend/.env.example](backend/.env.example).
PostgreSQL applica le credenziali iniziali quando crea il database nel volume.

### Diagnostica rapida

- **La chat non risponde.** Controlla i log del backend e verifica che il
  gateway sia raggiungibile dal container con l’URL, la chiave e il modello
  configurati. Dentro Docker il gateway sulla macchina host è raggiunto
  tramite `host.docker.internal`.
- **Upload con errore 413.** Verifica che il batch rispetti i limiti e che
  il frontend Docker sia stato ricostruito con il
  [file Nginx del repository](frontend/nginx.conf).

## Formattazione prima del commit

Dalla root del progetto, installa gli strumenti di sviluppo e attiva l’hook
Git. I comandi usano `uv` 0.9.26 e PowerShell.

```powershell
npm --prefix frontend ci
uv sync --project backend --locked --python 3.13 --group dev
./backend/.venv/Scripts/python.exe -m pre_commit install --install-hooks
```

Su Linux e macOS usa `backend/.venv/bin/python` al posto dell’eseguibile Windows.
L’hook usa Ruff per i file Python del backend e Prettier per i file supportati
del frontend. Quando un formatter modifica un file in stage, controlla il diff,
aggiungi la versione formattata con `git add` e ripeti il commit.

Per controllare o applicare la formattazione del backend, usa Ruff.

```powershell
./backend/.venv/Scripts/python.exe -m ruff format --check backend/app backend/tests
./backend/.venv/Scripts/python.exe -m ruff format backend/app backend/tests
```
