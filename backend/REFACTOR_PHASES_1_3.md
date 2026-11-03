# Backend reliability changes (phases 1–3)

The backend remains a modular FastAPI application. No orchestration endpoint is
introduced in this branch.

## Endpoints

- `POST /chat`: deterministic vector retrieval plus generation. Conversation
  messages are not persisted; optional uploaded PDFs **are** ingested into the
  shared document knowledge base.
- `POST /conversations/{id}/messages`: persisted conversation history and
  retrieval through LangChain tools.
- `POST /documents`: textual-PDF ingestion into PostgreSQL/pgvector.
- `POST /retrieval`: direct vector-search diagnostic endpoint.

## Operational constraints

- Uploads are limited to 20 MiB and checked for `.pdf` extension and PDF
  signature. Invalid/non-extractable PDFs return 422; oversized uploads 413.
  This is intentionally not a malware scanner, and encrypted/scanned PDFs are
  unsupported until OCR/validation is implemented.
- Blocking processing called by async routes is offloaded to a threadpool.
  SQLAlchemy is still synchronous, so do not share sessions concurrently.
- Retrieval configuration is bounded to 1–50 results and similarity in [-1, 1].
- Grounding is conservative: the final answer must match the successfully
  verified draft exactly; an unavailable checker is **not** considered a pass.
  If evidence was retrieved but the final response is not verified, the service
  returns a guarded fallback instead of an unverified answer.
- Only real retrieved DB chunks used as grounding evidence are persisted as
  sources; full-page reads currently support verification but cannot be stored
  as `document_chunks` foreign keys.

## Remaining work and limitations

- Add SQL migrations, persistent agent execution status and per-run tracing.
- Separate per-message conversational citations from retrieved candidate chunks.
- Add ingestion jobs, background workers and document-level lifecycle state.
- Add hybrid/BM25 retrieval and an evaluation corpus for measurable quality.
- `python -m compileall -q backend/app backend/tests` checks source syntax.
- `pytest -q backend/tests` requires the project dependencies; integration
  database tests require `TEST_DATABASE_URL` and PostgreSQL with pgvector.

Do not deploy this branch to production before running the database integration
tests and verifying environment-specific LLM/provider behavior.
