# Smart Collections foundation and durable jobs

Implemented unit 1 on the existing branch. No migrations, dependency changes, database resets or commits were performed.

## Files

Added:

- `backend/app/database/collection.py`: collections, ontology versions and durable job rows.
- `backend/app/models/collection.py`, `backend/app/models/ontology.py`: request/response and validated generation schemas.
- `backend/app/repositories/collection.py`: collection reads, document summaries, bounded content sampling and evidence integrity.
- `backend/app/services/collection.py`: CRUD, manual metadata preservation, job enqueueing, ontology editing/approval/rejection/versioning.
- `backend/app/services/collection_jobs.py`: compatible gateway structured output, leases, retry, heartbeat, stale completion checks and polling worker.
- `backend/app/dependencies/collection.py`, `backend/app/api/collections.py`: authenticated collection API integration.
- `backend/tests/test_collections.py`: deterministic CRUD, validation, ontology lifecycle, jobs, gateway and bulk upload tests.

Modified:

- `backend/app/database/document.py`, `backend/app/database/conversation.py`: indexed nullable cascading `collection_id` foreign keys.
- `backend/app/models/document.py`: optional collection IDs on document, summary and detail responses.
- `backend/app/models/conversation.py`: optional conversation collection ID.
- `backend/app/database/initialize_db.py`: register all collection tables; bootstrap creates directly from ORM and enables vector. Removed obsolete retrieval-mode ALTER compatibility logic.
- `backend/app/main.py`: router registration behind existing authentication; lifespan starts/stops the polling worker.
- `backend/tests/test_initialize_db.py`: empty-schema bootstrap registration and cascading scope checks.

Root owns existing document/conversation persistence, scope enforcement, upload post-insert hooks and retrieval integration. Graph unit owns RDF compilation, extraction, snapshot version checks and graph-only reindexing. Frontend unit owns generated clients and all UI.

## Contracts

- `CollectionModel.active_ontology_id` identifies the approved ontology UUID. Generic graph version is `v1`; domain graph version is `str(active_ontology_id)`.
- `CollectionOntologyModel` has `id`, `collection_id`, positive `version`, `status`, `schema_json`, `turtle`, `generation_metadata`, creation/update timestamps. Unique `(collection_id, version)` and a partial unique index enforce at most one approved version per collection.
- Ontology statuses: `draft`, `approved`, `superseded`, `rejected`, `failed`. Approved and superseded versions are immutable through the API.
- `OntologySchema`: `domain_name`, `domain_description`, `classes`, `relations`. Classes use `id`, `label`, `description`, `parent_id`, `synonyms`, `evidence`. Relations use `id`, `label`, `description`, `domain`, `range`, `synonyms`, `evidence`. Evidence requires document UUID, page UUID and exact quote.
- API ontology responses use `schema_json`. The Pydantic Python attribute is `schema_definition` with that alias, avoiding collision with Pydantic's deprecated `schema_json` method.
- Collection responses include `name_source`, `manual_fields`, separate metadata/ontology/reindex statuses and errors, `active_ontology_id`, timestamps and `document_count`.
- States are `idle`, `pending`, `processing`, `ready`, `failed`. Enqueue endpoints return HTTP 202. Approve/reject return updated collection; ontology PATCH returns updated proposal.
- Upload transaction hook: `CollectionService(CollectionRepository(session)).stage_upload(collection_id, auto_graph_index=...)` stages metadata and optional graph work without committing. Root document persistence invokes it inside the upload transaction before document flush, so document/job state commits or rolls back together. Module helper `app.services.collection_jobs.queue_metadata(collection_id, explicit=False)` remains available for independent explicit enqueueing.
- Graph integration: lazy imports `app.knowledge_graph.domain_ontology.compile_ontology(schema, collection_id) -> str` and `app.knowledge_graph.indexing.reindex_collection(engine, collection_id)`.
- Collection upload wraps the existing domain conversion and insert flow, setting `document.collection_id` before parsing/indexing/persistence. Existing bulk route body limits, file validation, JSON results and NDJSON progress are reused. Maximum 10 files, combined PDF content 50 MiB, existing per-file 20 MiB limit.
- NULL collection IDs remain the independent-document workspace. Existing shared authenticated workspace authorization remains in force.

Endpoints: collection CRUD, `GET/POST /collections/{id}/documents`, `POST .../metadata/regenerate`, `GET .../ontologies`, `POST .../ontologies/propose`, `PATCH .../ontologies/{ontology_id}`, `POST .../approve`, `POST .../reject`, `POST .../reindex`.

## Consistency and recovery

Every mutation serializes on the collection row. Ontology approval validates and recompiles the schema, supersedes the old approved row, changes the active pointer and enqueues graph rebuilding in one transaction. In-flight proposal generation is invalidated on approval. Proposal version allocation also locks the collection.

`stage_upload` acquires the collection lock under `no_autoflush` before pending document persistence, then stages metadata/reindex work in the caller's transaction. The caller owns commit/rollback. This closes the crash window between committing a document and later enqueueing its jobs. Metadata work is skipped when all three fields are manual; automatic graph work remains controlled by the existing configuration.

Jobs are durable database rows, unique per collection/kind. Enqueue changes the revision UUID, clears prior leases and resets the bounded retry budget. Workers claim pending work or expired processing leases with `FOR UPDATE SKIP LOCKED`, assign a fresh lease token, commit and release their connection before generation or graph rebuilding. A heartbeat extends the 120-second lease every 30 seconds. Every completion checks both revision and lease token and refuses expired leases. A deleted collection cannot be recreated by a completion. Three failed or interrupted attempts exhaust the budget; ordinary retries back off for 10 and 20 seconds. Startup automatically polls persisted jobs and recovers expired leases.

Lock order is collection then job for enqueue/completion/sample setup/approval. Claim locks only the job and commits before collection access. Heartbeat locks only the job. No worker holds a collection lock or a database connection during a model call.

Meaningful manually supplied creation fields are tracked separately; empty description/keyword placeholders from the creation form remain automatic. PATCH treats explicitly empty fields as intentional manual clearing. Generation rechecks manual fields under the final collection lock, including edits made while generation was running. Explicit regeneration also preserves manual fields. Metadata edits never rebuild embeddings or graphs.

Sampling selects up to 20 evenly spaced documents across the collection's complete upload chronology, including oldest and newest, and first/middle/last pages within each. A 36,000-character budget is divided fairly between selected documents and their selected pages, with at most 1,500 characters per excerpt; early long documents cannot consume later documents' budget. Count and bounded offset queries fetch at most 20 document UUIDs; SQL substring projection bounds page text transferred into application memory. Proposal metadata records `even_20_documents_first_middle_last_pages_fair_36000_chars`. Empty/insufficient text is reported without calling the provider. Prompts mark excerpts as untrusted data. Both metadata and ontology generation call the existing OpenAI-compatible model builder with structured Pydantic output and a 60-second timeout, without model-level retries; the durable queue owns retry.

Ontology validation rejects arbitrary URIs, reserved base identifiers, duplicate IDs and labels, missing references, cycles and invalid domain/range. Evidence is checked against current collection membership, document/page identity and exact page text, during storage, editing and approval. RDF compilation uses the graph unit's server-owned namespaces and literal serialization.

## Verification

Executed in `backend` using `.venv/Scripts/python.exe`:

- `-m pytest tests/test_collections.py tests/test_initialize_db.py tests/test_documents_bulk.py tests/test_document_validation.py -q -p no:cacheprovider`: **32 passed**.
- After adding the atomic upload staging contract: `-m pytest tests/test_collections.py -q -p no:cacheprovider`: **23 passed**, including two new upload-transaction tests.
- After correcting representative sampling: the same focused collection suite reports **24 passed**. A 25-document corpus proves even selection includes the newest document and all 20 selected documents receive exactly their 1,800-character share across three pages.
- After fixing empty creation placeholders and testing explicit PATCH clearing: the focused collection suite reports **26 passed**, Ruff clean.
- `-m pytest tests/test_auth.py tests/test_api_conversations.py -q -p no:cacheprovider`: **12 passed**.
- Ruff check with `--no-cache` on all unit-owned new files, main and updated tests: **passed**. Ruff formatting applied.

Tests cover collection CRUD and cascading deletion, document scoping, manual edits during model execution, unsafe/duplicate vocabulary, hierarchy/domain/range validation, evidence integrity, approval/supersession/rejection/versioning, immutable approved versions, collection ownership checks, revision replacement, expired lease recovery, heartbeat token guards, bounded failure and interruption budgets, deleted collections, proposal failures with rollback, no automatic activation, reindex scope, empty text, existing gateway configuration, bulk upload NDJSON behavior and rollback of a failed upload together with its staged jobs/states.

Unit persistence tests use disposable SQLite memory with JSONB compilation for deterministic database behavior; they do not prove PostgreSQL locking. Root separately owns real PostgreSQL concurrent approval, bootstrap and collection isolation integration verification. No external model evaluation was run. Only existing LangSmith deprecation warnings remained in these test runs.

## Limits

- No document-move API was introduced: moving is optional in the source requirements and would require explicit graph membership invalidation.
- Sampling is bounded, so large collections are represented by a subset; model-generated schemas still require human semantic review.
- A process executes one collection job at a time. Multiple API workers coordinate through PostgreSQL leases; a long rebuild can delay other jobs within a single process.
- Cancellation cannot interrupt a synchronous provider operation already executing in a worker thread. Provider timeouts bound generation; committed job state and leases permit process-restart recovery, while graph/metadata stale guards protect final persistence.
- The active ontology foreign key ensures existence; application locking/ownership checks enforce same-collection approval. Raw SQL that bypasses services must preserve that invariant.

Schema initialization on a new database remains `python -m app.database.initialize_db`. Existing databases must be recreated externally as required by the project specification; no conversion procedure is supplied.
