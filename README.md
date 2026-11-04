# Agentic RAG Platform

Carica i PDF, fai una domanda in chat e apri la pagina citata per controllare
la risposta. PostgreSQL conserva i documenti e la cronologia delle conversazioni.

L’agente cerca passaggi pertinenti nei PDF, legge le pagine originali e verifica
se le fonti sostengono la risposta. È il flusso RAG (Retrieval-Augmented
Generation) del progetto.

🐳 [Avvio con Docker](#avvio-con-docker) · 📚 [Architettura](#architettura) ·
🛠️ [Gestione dei container](#gestione-dei-container)

## Avvio con Docker

### 1. Configura il gateway

Installa Docker con Compose v2 e avvia un gateway LLM compatibile con OpenAI
che supporti le chiamate a strumenti. L’esempio usa OmniRoute sulla porta
`20128` della macchina host. Avvia il gateway fuori dallo stack Compose.
Al primo utilizzo FastEmbed può scaricare i modelli di embedding.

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
docker compose up -d --build --wait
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

### Frontend

- La chat mostra la risposta in streaming, le attività dell’agente e la
  cronologia. Le citazioni aprono la pagina nel visualizzatore.
  [Chat](frontend/src/app/features/chat/) · [Visualizzatore PDF](frontend/src/app/shared/components/pdf-viewer/)
- Da Documenti puoi aprire un’anteprima o caricare più PDF e controllare l’esito
  di ciascun file. [Documenti](frontend/src/app/features/documents/)
- Il frontend usa il client TypeScript generato da OpenAPI. I servizi della
  chat e dell’upload gestiscono lo streaming.
  [Client API](frontend/src/app/api/) · [Servizi](frontend/src/app/core/services/)

### Backend

- All’upload il backend estrae il testo per pagina, lo divide in chunk e
  salva gli embedding calcolati con FastEmbed.
  [Indicizzazione](backend/app/services/document.py)
- La ricerca seleziona i chunk per similarità vettoriale in pgvector. Un
  reranker può riordinare i risultati.
  [Retrieval](backend/app/services/retrieval.py)
- L’agente LangChain usa gli strumenti di ricerca e lettura delle pagine,
  valuta i passaggi e verifica la risposta rispetto alle fonti.
  [Agente conversazionale](backend/app/agents/conversational_rag.py)
- Le API di documenti, retrieval e conversazioni richiedono una sessione con
  cookie firmato e HttpOnly. [Route FastAPI](backend/app/api/)

## Gestione dei container

Per ricostruire l’intero stack, usa lo stesso comando del primo avvio
(`docker compose up -d --build --wait`). Per aggiornare un singolo servizio,
parti dal blocco che ti serve.

### Frontend o configurazione Nginx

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
o credenziali del database, usa il file [`.env.example`](.env.example) della
root come riferimento. PostgreSQL applica le credenziali iniziali quando crea il database nel volume.

### Diagnostica rapida

- **La chat non risponde.** Controlla i log del backend e verifica che il
  gateway sia raggiungibile dal container con l’URL, la chiave e il modello
  configurati. Dentro Docker il gateway sulla macchina host è raggiunto
  tramite `host.docker.internal`.
- **Upload con errore 413.** Verifica che il batch rispetti i limiti e che
  il frontend Docker sia stato ricostruito con il
  [file Nginx del repository](frontend/nginx.conf).

## Formattazione prima del commit

Dalla root del progetto, dopo aver creato il virtualenv del backend, installa
gli strumenti di sviluppo e attiva l’hook Git. Comandi per Windows.

```powershell
npm --prefix frontend ci
./backend/.venv/Scripts/python.exe -m pip install -r backend/requirements-dev.txt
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
