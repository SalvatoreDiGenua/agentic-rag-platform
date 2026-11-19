# Repository Guidelines

## Project Structure & Module Organization

- `backend/app/` contains the Python API: `api/` routes, `services/` business logic, `repositories/` persistence, `agents/` orchestration, and `knowledge_graph/` graph retrieval. Database initialization and migrations live in `database/`.
- `backend/tests/` contains backend tests; `backend/data/` holds sample documents.
- `frontend/src/app/` contains the Angular application, including `core/`, `shared/`, and feature modules. `api/` contains the generated OpenAPI client; regenerate it instead of editing generated files manually. Static assets live in `frontend/public/`.
- `docker-compose.yml` runs PostgreSQL/pgvector, FastAPI, the ingestion worker, and the frontend. CI workflows live in `.github/workflows/`.

## Build, Test, and Development Commands

Run Compose commands from the repository root:

- `docker compose up -d --build`: build and start the complete stack; the web app is on port 8080.
- `docker compose up -d --wait db`: start the database for local development.

From `backend/`, with the Python 3.13 virtual environment activated:

- `python -m app.database.migrations`: apply database migrations.
- `python -m uvicorn app.main:app --reload`: run the API locally.
- `python -m app.jobs`: run the ingestion worker separately.
- `python -m pytest -q tests --ignore=tests/integration`: run the CI unit suite.

From `frontend/` (Node.js 22):

- `npm ci`: install locked dependencies.
- `npm start`: start the development server.
- `npm run build`: build the application.
- `npm test -- --watch=false`: run Vitest tests once.
- `npm run lint` and `npm run format:check`: check ESLint and Prettier rules.
- `npm run generate:api`: regenerate the client against the running local API.

## Coding Style & Naming Conventions

Use four-space Python indentation, snake_case functions/modules, and Ruff formatting. Use two-space TypeScript indentation, single quotes, and existing kebab-case filenames. Follow `frontend/AGENTS.md` for Angular conventions. Pre-commit hooks format backend Python with Ruff and frontend files with Prettier.

## Testing Guidelines

Use pytest files named `test_*.py`; colocate frontend `*.spec.ts` tests with their implementation. Cover changed behavior and failure paths. Keep external model calls mocked in unit tests. No numeric coverage threshold is configured.

## Commit & Pull Request Guidelines

History mixes imperative summaries and `feat:` prefixes; prefer imperative messages with `feat:`, `fix:`, or `refactor:`. PRs should explain behavior changes, link issues, list validation commands, and include screenshots for UI changes. Identify migration or configuration changes.

## Configuration & Agent Instructions

Copy `backend/.env.example` to `backend/.env`; never commit secrets. Consult the backend README for platform-specific dependency installation. For library, SDK, API, CLI, or cloud-service documentation, use Context7: resolve the library ID first, then query each concept separately.

## Thesis writing and review

For work in `docs/tesi/`, read `docs/tesi/AGENTS.md` and the workflow it references before generating or revising thesis text. Keep scientific writing and its review separate from implementation changes. The thesis workflow is declarative and does not authorize automatic external calls, rewriting, or publication.
