# Smart Collections implementation plan

Source specification: `prompt.md`. Work stays on the current branch. No migrations, database reset, additional frameworks, or external model benchmark runs.

## Decisions

- A document or conversation with `collection_id = NULL` belongs to the independent-document workspace. Its retrieval excludes all collections. This follows the explicit upload instruction in section 8 over the contradictory blanket acceptance criterion.
- Authenticated users share the existing application workspace and authorization model; this change does not invent user tenancy.
- Collections own documents and conversations through cascading foreign keys. Deletion requires an explicit confirmation in the interface.
- Existing repositories, upload processing, streaming, grounding, and embedding model remain in use. Retrieval repositories are bound to one immutable scope for every request, including direct UUID reads.
- Ontology proposals are validated JSON, serialized by RDFLib under server-owned namespaces. Approval and version changes are serialized with a collection row lock. Incompatible graph snapshots cannot enter retrieval.
- Database-backed jobs with leases/revision tokens handle metadata, proposal generation, and graph rebuilds. Startup resumes interrupted work. LLMs use the existing compatible gateway with deterministic substitutes in tests.
- UI expands the incumbent Angular Material design with collection list/detail, structured ontology forms, scoped chat, and English/Italian translations.

## Work units and ownership

1. Collections foundation and smart jobs: `database/collection.py`, collection FK fields and domain fields, `models/collection.py`, `models/ontology.py`, `repositories/collection.py`, `services/collection.py`, `services/collection_jobs.py`, collection API/dependencies, bootstrap/main registration. Tests for CRUD, validation, versioning and jobs.
2. Dynamic graph vocabulary: `knowledge_graph/extraction.py`, `rdf.py`, `indexing.py`, domain ontology compilation/validation helper. Tests for dynamic predicates, provenance and stale attempts. Graph repository/retrieval are integrated separately by the coordinator.
3. Angular collection UX: frontend code only, generated API client from exported OpenAPI, list/detail, ontology editor, upload scope, immutable chat scope, translations and frontend tests.
4. Isolation and integration: document/conversation repository implementations, retrieval binding, agent context, APIs, graph repository/retrieval, adversarial isolation tests, benchmarks, documentation and final verification.

## Shared interfaces

- ORM: `CollectionModel` and `CollectionOntologyModel` in `app.database.collection`; collection fields include `active_ontology_id: UUID | None`. Ontology rows have `id`, `collection_id`, integer `version`, `status`, `schema_json`, `turtle`, timestamps. Graph version is `v1` for generic, or `str(active_ontology_id)` for domain snapshots.
- Domain documents and conversations expose optional `collection_id: UUID | None = None`.
- Collection API prefix `/collections`; CRUD; `GET/POST /{collection_id}/documents` (bulk list of files), `POST /{collection_id}/metadata/regenerate`, `GET /{collection_id}/ontologies`, `POST /{collection_id}/ontologies/propose`, `PATCH /{collection_id}/ontologies/{ontology_id}`, `POST .../approve`, `POST .../reject`, `POST /{collection_id}/reindex`.
- Domain schema: `OntologySchema` in `app.models.ontology`, with domain name/description, classes (`id`, `label`, `description`, `parent_id`, `synonyms`, `evidence`), relations (`id`, `label`, `description`, `domain`, `range`, `synonyms`, `evidence`). Evidence contains `document_id`, `page_id`, `quote`. Identifiers are local names, never arbitrary URIs.
- Graph indexer resolves collection and active schema from the DB at execution and verifies the same version before committing; never re-embeds.
- Unscoped administrative document repositories remain available. Production retrieval always uses `PostgresDocumentRepository(session, collection_id=..., scoped=True)` and a matching `GraphRetrieval` scope.

## Verification ledger

- [x] Foundation CRUD, schema bootstrap and scoped upload tests.
- [x] Metadata, schema validation, approval/versioning and job tests.
- [x] Vector/graph/hybrid SQL isolation and foreign UUID access tests.
- [x] Dynamic extraction, stale indexing and graph compatibility tests.
- [x] Frontend build, lint and tests; browser desktop/mobile checks.
- [x] Existing backend regressions, deterministic benchmark and documentation.

Results and unresolved limits are recorded in `docs/SMART_COLLECTIONS_REPORT.md` at delivery.
