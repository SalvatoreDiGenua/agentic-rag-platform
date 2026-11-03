# Docker deployment (demo)

One Compose file in the **repository root** orchestrates three separate containers:

| Service | Container | Access |
| --- | --- | --- |
| Angular + Nginx | `frontend` | http://localhost:8080 |
| FastAPI | `backend` | http://localhost:8080/api/* via Nginx, and http://127.0.0.1:8000/docs locally |
| PostgreSQL 18 + pgvector | `db` | Docker network only; data stored in `postgres_data` |

`frontend/Dockerfile` builds Angular for Docker (`baseApiUrl: '/api'`) and serves it through Nginx. Nginx proxies `/api/` to `backend:8000/`. The backend uses `backend/Dockerfile`, waits for PostgreSQL and initializes the pgvector extension and ORM tables idempotently before starting Uvicorn. The model cache persists in `model_cache`.

## First run

From the repository root:

1. Create `backend/.env` from `backend/.env.example` and **replace the LLM gateway URL, API key and model ID** with real values. The other mandatory setting is an embedding model whose output has 768 dimensions. No valid LLM credentials are included in the repository.
2. Optionally create `.env` from `.env.example` at the root if you want to override the PostgreSQL credentials for this demo. The defaults match the old Compose file.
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
- PostgreSQL is not exposed on the host. Backend port 8000 is bound to the host loopback only; the frontend listens on port 8080.
- Docker DNS names are `db` and `backend`. Do not use `localhost` as a container-to-container hostname.
- When your LLM gateway runs on the host machine, replace `localhost` in its URL with `host.docker.internal` (configured via `host-gateway` for Linux in Compose). Public remote API endpoints can be used directly.
- Keep `backend/.env` out of version control. Demo-hardcoded credentials/session secrets are **not suitable for public deployment**.
- The backend `requirements.txt` is UTF-16 and contains Windows-only packages. The backend Dockerfile decodes it as UTF-16 and filters those packages, matching the existing backend CI.
- Rebuilding does not delete the PostgreSQL volume. If you change `POSTGRES_PASSWORD` **after** the first database initialization, you must update the DB role password or intentionally recreate the volume with `docker compose down -v` (which deletes all data).
- The first RAG request may download embedding/reranker models; the named cache volume avoids downloading them again on later runs.
