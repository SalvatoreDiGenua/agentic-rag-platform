# Automatic collection routing implementation plan

Approved intent: route the first question automatically using collection metadata; ask for a choice when ambiguous; retain one immutable collection per conversation. Remove the full-width select above chat and place a compact scope menu next to the chat title, preserving the existing Material/Tailwind design.

## Contracts

- `POST /conversations/start` accepts `StartConversationRequest`: `query` (nonempty, max 10000 characters), `mode` (`automatic` default, or `manual`), `collection_id` (UUID or null). Automatic requests cannot specify a collection. Manual null selects independent documents.
- Response `StartConversationResult`: `status` (`selected`, `ambiguous`, `no_match`, `unavailable`), `conversation` (Conversation or null), `candidates` (array of `CollectionRoutingCandidate`), `reason` (short text), `mode`, `model` (string or null), `elapsed_ms` (number).
- `CollectionRoutingCandidate`: `collection_id` (UUID or null for independent documents), `name`, `description` (nullable), `keywords` (string array), `document_count`.
- Existing `Conversation` gains optional `routing: ConversationRoutingTrace | null`. Trace has `mode`, `reason`, `model`, `elapsed_ms`, `candidate_ids` (array UUID or null). Persist trace in a new dependent `conversation_routing_decisions` table, created by existing create_all bootstrap; existing tables need no new columns. Creation of conversation and trace is atomic. Existing endpoints remain available.
- Only nonempty accessible collections enter automatic routing. The model sees bounded name/description/keyword metadata and an optional independent-documents candidate. It cannot query documents or choose arbitrary UUIDs. Model output is structured and validated. Unknown IDs, malformed responses or provider failure fail closed and return a recoverable selection state.
- With no nonempty collection available, automatic mode can start the independent workspace without a model call. With multiple plausible matches, no conversation or message is persisted until a manual choice. A nonmatching question does not silently fall back to independent documents.
- No transaction or DB connection remains checked out during LLM calls. Use the existing model gateway lazily, with bounded timeout and no new providers/dependencies. Routing occurs once; all subsequent tools/retrieval/grounding use persisted scope.
- Persist short routing rationale/model/latency/candidate IDs for experimental inspection; do not treat model confidence as calibrated probability.

## Work and ownership

1. Backend (coordinator): model contracts, router service/dependency, start endpoint before UUID routes, atomic routing audit persistence, bootstrap, deterministic tests, OpenAPI export.
2. Frontend (focused subagent): compact header menu, automatic/manual/independent mode, first-turn startup and ambiguity recovery, immutable scope display, IT/EN copy, regenerated API client, tests and browser checks. Own frontend files only.
3. Verification (coordinator): actual Python 3.13 container tests, Angular build/test/lint via MCP, Docker rebuild/start without resetting data, HTTP and browser checks, documentation.

## Acceptance checks

- [x] Metadata router selects correct collection, refuses unknown IDs, handles ambiguity/no match/provider errors and missing metadata.
- [x] Manual collection/independent choice skips LLM; persisted trace and scope survive reload; no implicit changes to existing conversations.
- [x] No RAG/stream starts before scope is resolved; first question is retained during clarification and sent exactly once after selection.
- [x] Header has no native select or separate scope strip; compact keyboard-accessible menu and mobile layout work.
- [x] Existing queues, cancellation, streaming, citations, history and isolation regressions pass.
- [x] Tests/build/lint and documentation verified; backend code tested on actual Docker Python 3.13.
- [ ] Rebuild/restart deployment stack. Port 8000 was occupied by an existing process; its inspection was declined, so no process was stopped and no deployment restart was attempted.

## Verification evidence

- Backend: 288 unit tests passed in the actual Python 3.13 Docker image with updated sources mounted read-only. Ruff and diff whitespace checks passed. Also 16 PostgreSQL isolation integration tests passed on a separate pgvector/Postgres 18 container, including real catalog projection, persisted routing trace, cascade deletion and legacy chat compatibility.
- Frontend: 74 tests, production build and lint passed through Angular CLI MCP; see `AUTO_COLLECTION_ROUTING_FRONTEND_NOTES.md` for build warnings and design checks.
- Chrome DevTools: real frontend on port 5200 with an isolated API fixture on port 8001. The fixture used actual routing/repository code and a deterministic model/stream. Confirmed automatic AI Act selection, ambiguity with retained question and exactly one resumed stream, no-match cancellation, timeout recovery via header menu, manual independent mode without classification, persisted scope after reload and keyboard ArrowDown/Enter selection. Mobile viewport 390x844: document scroll width 390px; no native chat select.
- Separate live gateway smoke check: the configured LLM selected the expected AI Act candidate from two metadata-only candidates in about 7.6 seconds. This single check does not measure routing accuracy on the user's corpus.
- The ORM bootstrap ran successfully against the project's Compose database, creating the new routing table without altering existing columns. No production collections or conversations were created by these checks. The temporary browser fixture was stopped after verification. Existing stack data was preserved.
