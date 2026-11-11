# Dynamic graph vocabulary and collection benchmark

## Implemented contracts

- `app.knowledge_graph.domain_ontology.compile_ontology(schema, collection_id) -> str` revalidates `OntologySchema`, chooses the RDF namespace on the server and returns Turtle. `ontology_namespace(collection_id)` returns `https://salvatoredigenua.github.io/agentic-rag-platform/kg/collection/{UUID}/ontology#`.
- `DomainVocabulary(schema, collection_id)` accepts the validated domain classes and relations alongside generic `Entity`, `Concept` and the original extraction predicates. It resolves subclass ancestry and checks every custom relation's domain/range before serialization. Unknown identifiers cannot become arbitrary RDF URIs. Labels, descriptions, synonyms and quotes are RDF literals.
- Domain classes extend `kg:Entity` unless a declared parent is supplied. Domain object properties extend `kg:relatedTo`. Schema evidence retains its document, page and exact quote under `kg:definitionEvidence`, separately from asserted instance `kg:hasEvidence`.
- `KnowledgeExtractor.for_collection(collection_id, vocabulary)` produces job-local configuration. Provider structured output receives enums generated from the active vocabulary, while deterministic `Runnable` substitutes remain supported. Prompt vocabulary includes IDs, ancestry, domain/range and bounded descriptors; proposal evidence is omitted rather than repeated on every chunk. The existing generic extraction schema remains available for legacy direct tests and CLI use.
- `build_document_graph(..., vocabulary=...)` validates types, predicates, collection identity and endpoint compatibility again. `infer(asserted, ontology=domain_graph)` supports OWL-RL over the unchanged base ontology plus domain definitions, returning only the inferred delta and no invented documentary sources.
- `GraphRepository.replace(document_id, graph, ontology_version=...)` must persist the supplied version. The generic version remains the existing `ONTOLOGY_VERSION = "1"`; domain graph versions are the active approved ontology UUID as a string.

## Grounding and identity

Existing page/span verification remains mandatory. Foreign-document pages cannot supply evidence, changed page offsets are rejected, every accepted relation quote is copied from one verified excerpt, and each relation quote must mention both endpoints. Invalid typed relations are omitted without discarding other grounded mentions.

Entity URIs include collection identity. One-word concepts and named/domain instances remain document-local unless their quote contains an identifying description that includes the name and at least three additional words. An identical grounded identifying description can bridge those entities across PDFs in the same collection. Multiword generic concepts bridge by normalized name and type within the collection. Explicit acronym definitions provide aliases only when type and defining quote agree. This is deliberately conservative normalization, not a claim of complete semantic entity resolution.

## Indexing and stale work

`index_document(engine, extractor, document_id, expected_collection_id=...)` reads collection membership and the currently active approved schema when execution begins. Both initial attempt publication and final snapshot replacement lock collection then document, refresh their ORM state, and recheck version/membership. This lock order also serializes forced document invalidation. LLM calls occur after the initial transaction closes. The per-document attempt UUID is a compare-and-swap token. A superseded attempt or changed collection/version raises `StaleGraphIndex` and cannot replace a snapshot. The snapshot and successful attempt status commit together.

`reindex_collection(engine, collection_id, extractor=None) -> list[UUID]` rebuilds only missing or incompatible snapshots for that collection. It reads existing pages and already embedded chunks; it never invokes the embedding service or rewrites embeddings. Every selected document is checked again against the requested collection before extraction. Retries skip snapshots already compatible with the active version. The function propagates errors so the durable collection job runner can record failures and retry.

`index_in_background(document_id)` exits before building an LLM when the document has no collection. Direct administrative `index_document`/CLI usage retains generic extraction for legacy tests and explicit maintenance. Production scoped graph retrieval excludes independent documents and incompatible collection snapshots.

## Reproducible benchmark interface

The existing CLI and default three-mode iteration remain available. New options:

- `--collection-id UUID`: collection-scoped document listing/upload, retrieval, fresh answer conversations, graph status and graph statistics.
- `--ontology-regime generic|domain`: assert the expected active regime.
- `--expected-ontology-id UUID`: require the exact approved active version.
- Repeatable `--regime vector|graph-generic|hybrid-generic|graph-domain|hybrid-domain`: select any compatible regimes. The benchmark never proposes, approves, rejects or switches ontologies. Generic and domain conditions require separate invocations around explicit human approval.
- `--ontology-reference PATH`: compare the active domain JSON schema with a manually annotated `OntologySchema` reference. `backend/benchmarks/synthetic_ontology_reference.json` supplies an example for the existing bicycle corpus.

Every collection run verifies active ontology state before and after retrieval/answer requests and restores the previous global retrieval mode in a `finally` block. Graph regimes require compatible ready snapshots. Results record collection, regime, active ontology, dataset/reference hashes, effective fallback mode, evidence completeness and the existing precision/recall, latency, citation and answer metrics.

From `backend`, using an existing empty benchmark collection:

```powershell
.venv/Scripts/python.exe -m benchmarks.graph_rag --collection-id <COLLECTION_UUID> --ontology-regime generic --regime vector --regime graph-generic --regime hybrid-generic --upload-synthetic --wait-seconds 600 --label generic-baseline --output benchmarks/results/generic
```

After reviewing and approving a domain proposal in the application, and waiting for its collection reindex:

```powershell
.venv/Scripts/python.exe -m benchmarks.graph_rag --collection-id <SAME_COLLECTION_UUID> --ontology-regime domain --expected-ontology-id <APPROVED_ONTOLOGY_UUID> --regime graph-domain --regime hybrid-domain --ontology-reference benchmarks/synthetic_ontology_reference.json --wait-seconds 600 --label approved-domain --output benchmarks/results/domain
```

Add `--answers` only for an explicitly intended provider-backed answer experiment. The deterministic test suite uses mock transports and extractors; it does not run an external model benchmark.

## Ontology quality measurement limits

`benchmarks.graph_rag.ontology_quality(candidate, reference)` measures class/property/direct-hierarchy precision and recall using exact local identifiers. Domain correctness, range correctness and combined correctness use the matched-property denominator. Counts accompany precision/recall; undefined denominators return JSON `null`. Annotators must align equivalent class/property identifiers before comparison. These structural scores do not evaluate semantic truth, paraphrase equivalence or the quality of the evidence supporting a proposal. Existing answer phrase matching is a reproducible heuristic, not an independent semantic correctness judge.

## Verification

```powershell
.venv/Scripts/python.exe -B -m pytest tests/test_graph_benchmark.py tests/test_domain_ontology_graph.py tests/test_knowledge_graph.py tests/test_knowledge_graph_extraction.py tests/test_graph_retrieval.py -q -p no:cacheprovider
.venv/Scripts/python.exe -B -m ruff check --no-cache app/knowledge_graph/domain_ontology.py app/knowledge_graph/extraction.py app/knowledge_graph/rdf.py app/knowledge_graph/indexing.py benchmarks/graph_rag.py tests/test_graph_benchmark.py tests/test_domain_ontology_graph.py
```

Observed: 50 deterministic tests passed; Ruff checks passed. Tests cover dynamic predicates, subclass range validation, unsafe identifiers, RDF literal injection, exact source provenance, collection identity and homonyms, stale versions/attempts, pre-publication scope changes, bounded prompt metadata without repeated evidence, moved documents, independent-document exclusion, collection-only reindex selection, all five benchmark regimes, version changes during requests, scoped conversations/uploads and manually annotated quality metrics. No external model benchmark was executed and no retrieval-quality improvement is claimed. Base `ontology/v1.ttl` is unchanged.
