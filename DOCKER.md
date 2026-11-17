# Docker deployment (demo)

One Compose file in the **repository root** orchestrates the database, API, worker and frontend:

| Service | Container | Access |
| --- | --- | --- |
| Angular + Nginx | `frontend` | http://localhost:8080 |
| FastAPI | `backend` | http://localhost:8080/api/* via Nginx, and http://127.0.0.1:8000/docs locally |
| PostgreSQL 18 + pgvector | `db` | Docker: `db:5432`; from the computer: `127.0.0.1:5433` (configurable); persistent `postgres_data` |

`frontend/Dockerfile` builds Angular for Docker (`baseApiUrl: '/api'`) and serves it through Nginx. Nginx proxies `/api/` to `backend:8000/`. The backend uses `backend/Dockerfile`, waits for PostgreSQL, then **executes `python -m app.database.migrations` before Uvicorn starts**. Empty databases receive the frozen Alembic baseline; subsequent boots upgrade to the current revision. Existing unversioned databases require explicit adoption before the first upgraded boot, as described below. The model cache persists in `model_cache`.

## First run

From the repository root:

1. Create `backend/.env` from `backend/.env.example` and **replace the LLM gateway URL, API key and model ID** with real values. The other mandatory setting is an embedding model whose output has 768 dimensions. No valid LLM credentials are included in the repository.
2. Use `backend/.env.example` as the only application template and copy it to `backend/.env`. Optional Compose infrastructure overrides such as `POSTGRES_HOST_PORT`, `POSTGRES_USER`, `POSTGRES_PASSWORD` and `POSTGRES_DB` can be set in a root `.env`; no root example file is required. Ontology settings are read directly from `backend/.env`.
3. Run:

```bash
docker compose up --build -d
docker compose ps
docker compose logs -f backend
```

Then open **http://localhost:8080**. The application uses the demo auth defaults currently defined in `backend/app/config.py` unless you override them in `backend/.env`.

For a direct backend health check use `http://127.0.0.1:8000/health`. The public frontend health endpoint is `http://localhost:8080/api/health`.

## Commands

```bash
docker compose logs -f frontend backend db
docker compose restart backend
docker compose down                       # Stop and remove containers, keep database and model cache
docker compose down -v                    # DELETES persistent database and cached models
docker compose exec db psql -U agentic_rag -d agentic_rag
```

The last command uses the default DB credentials; adjust the username/database if overridden.

## Important details

- **One Compose project, three containers**, not three processes in one container.
- PostgreSQL is published **only on localhost** for pgAdmin/DBeaver at `127.0.0.1:5433` by default (`POSTGRES_HOST_PORT` in the root `.env`). Backend still connects to `db:5432`. Backend port 8000 is host-loopback only; frontend listens on port 8080.
- Docker DNS names are `db` and `backend`. Do not use `localhost` as a container-to-container hostname.
- Your local `backend/.env` can retain `OMNIROUTE_URL=http://localhost:20128/v1/chat/completions` and `OPEN_AI_URL=http://localhost:20128/v1`. Compose overrides those addresses **inside Docker** to `http://host.docker.internal:20128/...`, since `localhost` inside the container refers to the container itself. On Linux, the host gateway must be reachable and the model service may need to bind to an interface reachable from Docker, not only `127.0.0.1`. For a remote gateway set `DOCKER_OMNIROUTE_URL` and `DOCKER_OPEN_AI_URL` in the **root** `.env`.
- Keep `backend/.env` out of version control. Demo-hardcoded credentials/session secrets are **not suitable for public deployment**.
- The backend `requirements.txt` is UTF-16 and contains Windows-only packages. The backend Dockerfile decodes it as UTF-16 and filters those packages, matching the existing backend CI.
- Rebuilding does not delete the PostgreSQL volume. If you change `POSTGRES_PASSWORD` **after** the first database initialization, you must update the DB role password or intentionally recreate the volume with `docker compose down -v` (which deletes all data).
- The first RAG request may download embedding/reranker models; the named cache volume avoids downloading them again on later runs.

## Diagnose a database connection failure

Run these commands from the **repository root**:

```bash
docker compose ps
docker compose logs --tail=80 db backend
docker compose exec db sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" psql -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT 1"'
docker compose run --rm backend python -m app.database.check_connection
```

The last command reports the hostname, port and database used by SQLAlchemy (without printing the password), checks authentication, and verifies that pgvector and the core tables exist.

**Important credential rules:**

- Docker Compose reads database credentials from the **repository-root `.env`** (or defaults in `docker-compose.yml`). Those same credentials are injected into `db` and `backend`. Database values in `backend/.env` are overridden by Compose; that file is for LLM and other backend settings.
- A PostgreSQL data volume preserves the password originally initialized for that role. Editing the root `.env` later does **not** change the password stored in PostgreSQL. Use the original credentials or change the database role's password safely.
- Do **not** run `docker compose down -v` to troubleshoot: that would delete the database.
- Existing data volumes from the previous Compose project name may have a different name. Use `docker volume ls` before assuming data disappeared.
- If the DB is healthy but the backend fails before Uvicorn starts, inspect the backend logs for `OperationalError`, `UndefinedTable`, `CREATE EXTENSION` or missing configuration.
- A host database client connects to `127.0.0.1:5433` by default, while the backend container connects to `db:5432`.

## Automatic database initialization

The `worker` service runs `python -m app.jobs` with the same configuration and
model cache as the API. FastAPI no longer starts polling threads. Start both
services when deploying this revision: `docker compose up -d backend worker`.
The worker creates the library-owned `rag_jobs` schema on first start; the
application tables are a transactional outbox, so no existing jobs or PDF bytes
are copied into queue payloads. A separate maintenance executor handles stalled
delivery recovery, admission reconciliation and retention. Stalled recovery
revokes the previous domain execution token before retrying delivery. SIGTERM
stops both executors; an unexpected executor exit fails the worker process so
Compose's restart policy can restart it. The implementation work itself has
not deployed or restarted the running application services.

The backend image launches:

```bash
python -m app.database.migrations && exec uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Alembic enables `vector` and installs the frozen baseline on an empty database; later revisions update the versioned schema without recreating it. Failures prevent Uvicorn from starting and appear in `docker compose logs backend`.

Before deploying this image against an existing unversioned database, back up and review its schema, then explicitly adopt it:

```bash
docker compose run --rm --no-deps backend python -m app.database.migrations --stamp-existing
```

Adoption refuses schema differences and does not repair them silently. Startup never stamps automatically. The baseline downgrade refuses to drop application data. The library-adoption work has not run this command on the running application database.

Database configuration for your demo is already `agentic_rag / agentic_rag`, and **the Docker container uses `POSTGRES_HOST=db`, `POSTGRES_PORT=5432`**. No database password is baked into the Dockerfile or image layers.

For manual rechecking (safe with existing data):

```bash
docker compose exec backend python -m app.database.migrations
docker compose run --rm backend python -m app.database.check_connection
```

Your model `sentence-transformers/paraphrase-multilingual-mpnet-base-v2` has 768-dimensional embeddings, matching the application's current pgvector schema. Keep model configuration consistent with previously indexed documents.
