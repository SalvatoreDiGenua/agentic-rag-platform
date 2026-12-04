# I grafi di prova mettono in relazione percorsi, predicati e citazioni per verificare
# che un risultato conservi le prove delle singole premesse.

from uuid import UUID, uuid4

import pytest
from rdflib import RDFS, Literal, URIRef
from sqlalchemy import create_engine

from app.knowledge_graph.graph_retrieval import (
    GraphEvidence,
    GraphRetrieval,
    search_evidence,
)
from app.knowledge_graph.rdf import (
    Entity,
    Evidence,
    Fact,
    Predicate,
    build_document_graph,
)
from app.models.document import DocumentSourceSpan
from tests.helpers import graph_corpus, make_chunk


def test_graph_query_follows_two_hops_and_keeps_documentary_premises():
    doc, page = uuid4(), uuid4()
    bike, brake, pad = map(Entity, ("Bicycle", "Brake", "Pad"))
    first, second = uuid4(), uuid4()
    facts = []
    for fact, chunk, quote in [
        (
            Fact(brake, Predicate.PART_OF, bike),
            first,
            "The brake is part of the bicycle.",
        ),
        (Fact(pad, Predicate.PART_OF, brake), second, "The pad is part of the brake."),
    ]:
        facts.append(
            (
                fact,
                Evidence(
                    doc,
                    chunk,
                    DocumentSourceSpan(
                        page_id=page,
                        page_number=1,
                        start_offset=0,
                        end_offset=len(quote),
                        text=quote,
                    ),
                ),
            )
        )
    graph = build_document_graph(doc, facts)
    query = "What parts does the Bicycle have?"

    assert [hit.chunk_id for hit in search_evidence(graph, query, hops=1)] == [first]
    assert [hit.chunk_id for hit in search_evidence(graph, query, hops=2)] == [
        first,
        second,
    ]
    assert not search_evidence(graph, "What about a tricycle?", hops=2)


def test_directional_predicate_hint_prefers_assertion_supporting_owl_inverse():
    doc, page = uuid4(), uuid4()
    bike, brake, factory = map(Entity, ("Bicycle", "Brake", "Factory"))
    facts = []
    for fact, quote in [
        (Fact(bike, Predicate.PART_OF, factory), "The bicycle is part of the factory."),
        (Fact(brake, Predicate.PART_OF, bike), "The brake is part of the bicycle."),
    ]:
        facts.append(
            (
                fact,
                Evidence(
                    doc,
                    uuid4(),
                    DocumentSourceSpan(
                        page_id=page,
                        page_number=1,
                        start_offset=0,
                        end_offset=len(quote),
                        text=quote,
                    ),
                ),
            )
        )
    graph = build_document_graph(doc, facts)

    assert (
        search_evidence(graph, "What parts does the Bicycle have?", hops=1)[0].chunk_id
        == facts[1][1].chunk_id
    )


def test_graph_recovers_documented_mentions_and_context_without_asserted_relations(
    monkeypatch,
):
    from app.knowledge_graph.repository import GraphRepository
    from app.repositories.document.postgres import PostgresDocumentRepository

    leaf = make_chunk("Masked self-attention prevents access to future tokens.")
    parent = make_chunk(
        f"The Transformer applies attention in the decoder. {leaf.text}",
        page_id=leaf.page_id,
    ).model_copy(update={"document_id": leaf.document_id})
    leaf = leaf.model_copy(update={"parent_id": parent.chunk_id})
    quote = "self-attention"
    evidence = Evidence(
        leaf.document_id,
        leaf.chunk_id,
        DocumentSourceSpan(
            page_id=leaf.page_id,
            page_number=5,
            start_offset=7,
            end_offset=7 + len(quote),
            text=quote,
        ),
    )
    distractor = make_chunk(
        "The Transformer mentions attention in its abstract."
    ).model_copy(update={"document_id": leaf.document_id})
    abstract = Evidence(
        distractor.document_id,
        distractor.chunk_id,
        DocumentSourceSpan(
            page_id=distractor.page_id,
            page_number=1,
            start_offset=4,
            end_offset=15,
            text="Transformer",
        ),
    )
    graph = build_document_graph(
        leaf.document_id,
        [],
        mentions=[
            (Entity("Masked self-attention"), evidence),
            (Entity("Transformer"), abstract),
        ],
    )
    indexed = {chunk.chunk_id: chunk for chunk in (leaf, distractor)}
    monkeypatch.setattr(
        GraphRepository,
        "load_corpus_with_coverage",
        lambda _, **kwargs: graph_corpus(graph),
    )
    monkeypatch.setattr(
        PostgresDocumentRepository,
        "get_retrieved_chunks",
        lambda _, ids: {
            chunk_id: indexed[chunk_id] for chunk_id in ids if chunk_id in indexed
        },
    )
    monkeypatch.setattr(
        PostgresDocumentRepository,
        "get_parent_chunks",
        lambda _, ids: {parent.chunk_id: parent} if parent.chunk_id in ids else {},
    )
    retrieval = GraphRetrieval(create_engine("sqlite://"), max_bytes=100_000, hops=2)

    chunks, status = retrieval.retrieve("Quale attenzione usa il Transformer?", 1)
    assert [chunk.chunk_id for chunk in chunks] == [parent.chunk_id]
    assert status == "entity_mentions"
    assert retrieval.retrieve("Quale tecnologia usa la blockchain?", 5) == (
        [],
        "no_graph_evidence",
    )


@pytest.fixture
def scoped_graph(monkeypatch):
    from app.knowledge_graph.repository import GraphRepository
    from app.repositories.document.postgres import PostgresDocumentRepository

    collection, other = uuid4(), uuid4()
    chunk = make_chunk("L'IA è una tecnologia.")
    evidence = Evidence(
        chunk.document_id,
        chunk.chunk_id,
        DocumentSourceSpan(
            page_id=chunk.page_id,
            page_number=1,
            start_offset=0,
            end_offset=len(chunk.text),
            text=chunk.text,
        ),
    )
    ia = Entity("IA", aliases=("sistemi basati sull'IA",), collection_id=collection)
    homonym = Entity("IA", collection_id=collection, identity="other")
    foreign = Entity("foreign", collection_id=other)
    extras = [Entity(f"Entity {i}", collection_id=collection) for i in range(70)]
    graph = build_document_graph(
        chunk.document_id,
        [],
        mentions=[(entity, evidence) for entity in [ia, homonym, *extras]],
    )
    graph.add((URIRef("urn:schema-only"), RDFS.label, Literal("schema only")))
    foreign_graph = build_document_graph(
        chunk.document_id, [], mentions=[(foreign, evidence)]
    )
    calls = []

    def load(repo, **kwargs):
        calls.append(repo.collection_id)
        return graph_corpus(foreign_graph if repo.collection_id == other else graph)

    monkeypatch.setattr(GraphRepository, "load_corpus_with_coverage", load)
    monkeypatch.setattr(
        PostgresDocumentRepository,
        "get_retrieved_chunks",
        lambda _, ids: {chunk.chunk_id: chunk} if chunk.chunk_id in ids else {},
    )
    monkeypatch.setattr(
        PostgresDocumentRepository, "get_parent_chunks", lambda _, ids: {}
    )

    def make():
        return GraphRetrieval(
            create_engine("sqlite://"),
            max_bytes=100_000,
            hops=2,
            collection_id=collection,
            scoped=True,
        )

    return make, ia, homonym, foreign, extras, calls, chunk


def test_candidates_are_bounded_stable_and_evidence_eligible(scoped_graph):
    make, ia, homonym, foreign, _, _, _ = scoped_graph
    retrieval = make()
    candidates = retrieval.candidate_entities("SISTEMI BASATI SULL'IA: perché IA?")
    ids = [candidate.uri for candidate in candidates]
    assert len(ids) == 64
    assert ids == [
        candidate.uri
        for candidate in retrieval.candidate_entities(
            "SISTEMI BASATI SULL'IA: perché IA?"
        )
    ]
    assert str(ia.uri) in ids and str(homonym.uri) in ids
    assert str(foreign.uri) not in ids and "urn:schema-only" not in ids
    assert all(
        len(c.labels) <= 3 and all(len(label) <= 120 for label in c.labels)
        for c in candidates
    )
    assert retrieval.resolve_seed_ids("tricycle") == ()
    assert retrieval.resolve_seed_ids("magia") == ()


def test_candidate_labels_remain_distinct_after_truncation(monkeypatch):
    from app.knowledge_graph.repository import GraphRepository

    prefix = "Long label " + "x" * 110
    entity = Entity("IA", aliases=(prefix + " first", prefix + " second"))
    chunk = make_chunk("IA")
    evidence = Evidence(
        chunk.document_id,
        chunk.chunk_id,
        DocumentSourceSpan(
            page_id=chunk.page_id,
            page_number=1,
            start_offset=0,
            end_offset=2,
            text="IA",
        ),
    )
    graph = build_document_graph(chunk.document_id, [], mentions=[(entity, evidence)])
    monkeypatch.setattr(
        GraphRepository,
        "load_corpus_with_coverage",
        lambda _, **kwargs: graph_corpus(graph),
    )
    retrieval = GraphRetrieval(create_engine("sqlite://"), max_bytes=100_000, hops=1)

    candidate = retrieval.candidate_entities("IA")[0]
    assert candidate.labels == ["IA", prefix[:120]]


def test_explicit_seed_resolves_only_in_active_snapshot(scoped_graph):
    make, ia, _, foreign, _, _, chunk = scoped_graph
    retrieval = make()
    result = retrieval.retrieve_detailed(
        "artificial intelligence", 5, entity_ids=[str(ia.uri)]
    )
    assert result.matched_entity_ids == (str(ia.uri),)
    assert [item.chunk_id for item in result.chunks] == [chunk.chunk_id]
    assert (
        retrieval.retrieve_detailed(
            "unrelated", 5, entity_ids=[str(foreign.uri), "urn:invented"]
        ).chunks
        == []
    )


def test_explicit_and_literal_seeds_share_one_eight_seed_cap(scoped_graph):
    make, ia, homonym, _, extras, _, _ = scoped_graph
    retrieval = make()
    explicit = [str(ia.uri), str(ia.uri), *(str(e.uri) for e in extras[:6])]
    expected = (str(ia.uri), *(str(e.uri) for e in extras[:6]), str(homonym.uri))
    assert retrieval.resolve_seed_ids("IA", explicit) == expected
    assert (
        retrieval.retrieve_detailed("IA", 5, entity_ids=explicit).matched_entity_ids
        == expected
    )
    disjoint = [str(e.uri) for e in extras[:8]]
    assert retrieval.resolve_seed_ids("IA", disjoint) == tuple(disjoint)


def test_snapshot_is_loaded_once_per_request_and_new_turn_refreshes(
    scoped_graph, monkeypatch
):
    from app.knowledge_graph.repository import GraphCorpusTooLarge, GraphRepository

    make, _, _, _, _, calls, _ = scoped_graph
    labels = []
    original_labels = GraphRetrieval._eligible_labels

    def observe_labels(graph):
        labels.append(graph)
        return original_labels(graph)

    monkeypatch.setattr(
        GraphRetrieval, "_eligible_labels", staticmethod(observe_labels)
    )
    retrieval = make()
    assert retrieval.candidate_entities("IA") == retrieval.candidate_entities("IA")
    retrieval.resolve_seed_ids("IA")
    retrieval.retrieve_detailed("IA", 3)
    retrieval.retrieve_detailed("IA", 3)
    assert len(calls) == 1
    assert len(labels) == 1
    make().candidate_entities("IA")
    assert len(calls) == 2
    assert len(labels) == 2
    failed = []

    def fail(*args, **kwargs):
        failed.append(1)
        raise GraphCorpusTooLarge()

    monkeypatch.setattr(GraphRepository, "load_corpus_with_coverage", fail)
    broken = make()
    assert broken.candidate_entities("IA") == []
    assert broken.retrieve("IA", 3) == ([], "corpus_limit")
    assert len(failed) == 1


@pytest.mark.parametrize(
    ("indexed", "evidence", "status"),
    [
        (0, 0, "not_indexed"),
        (10, 0, "no_graph_evidence"),
        (9, 1, "partial_coverage"),
        (10, 1, "no_graph_evidence"),
    ],
)
def test_partial_coverage_status_is_independent_of_query_match(
    monkeypatch, indexed, evidence, status
):
    from rdflib import Graph

    from app.knowledge_graph.repository import GraphCorpus, GraphRepository

    graph = Graph()
    graph.add((URIRef("urn:document"), RDFS.label, Literal("Document metadata")))
    loads = []

    def load(_, **kwargs):
        loads.append(kwargs)
        return GraphCorpus(graph, indexed, evidence, 10, "current")

    monkeypatch.setattr(GraphRepository, "load_corpus_with_coverage", load)
    retrieval = GraphRetrieval(
        create_engine("sqlite://"), max_bytes=1024, hops=1, allow_partial=True
    )

    assert retrieval.retrieve("Unrelated question", 10) == ([], status)
    assert retrieval.coverage() == {
        "indexed_documents": indexed,
        "evidence_documents": evidence,
        "total_documents": 10,
        "ontology_version": "current",
    }
    assert len(loads) == 1


def test_partial_corpus_filters_live_snapshots_before_transferring_turtle(monkeypatch):
    from sqlalchemy import text
    from sqlalchemy.orm import Session

    from app.database import initialize_db  # noqa: F401
    from app.knowledge_graph.rdf import KG
    from app.knowledge_graph.repository import (
        GraphCorpusTooLarge,
        GraphRepository,
        GraphScopeUnavailable,
    )

    scope, current, stale, foreign_scope, foreign = [uuid4() for _ in range(5)]
    source = KG[f"document/{current}"]
    turtle = f"<urn:evidence> <{KG.sourceDocument}> <{source}> ."
    monkeypatch.setattr(GraphRepository, "active_ontology", lambda _: ("current", None))
    with Session(create_engine("sqlite://")) as session:
        session.execute(text("CREATE TABLE documents (id TEXT, collection_id TEXT)"))
        session.execute(
            text(
                "CREATE TABLE document_knowledge_graphs "
                "(document_id TEXT, ontology_version TEXT, asserted_turtle TEXT)"
            )
        )
        for document, collection, version, asserted in (
            (current, scope, "current", turtle),
            (stale, scope, "old", "should never be parsed"),
            (foreign, foreign_scope, "current", "should never be parsed"),
        ):
            session.execute(
                text("INSERT INTO documents VALUES (:id, :scope)"),
                {"id": document.hex, "scope": collection.hex},
            )
            session.execute(
                text(
                    "INSERT INTO document_knowledge_graphs VALUES (:id, :version, :rdf)"
                ),
                {"id": document.hex, "version": version, "rdf": asserted},
            )
        repository = GraphRepository(session, collection_id=scope, scoped=True)
        limit = len(turtle.encode())
        with pytest.raises(GraphScopeUnavailable, match="graph_incompatible"):
            repository.load_corpus_with_coverage(max_bytes=limit)
        with pytest.raises(GraphCorpusTooLarge):
            repository.load_corpus_with_coverage(
                max_bytes=limit - 1, allow_partial=True
            )
        corpus = repository.load_corpus_with_coverage(
            max_bytes=limit, allow_partial=True
        )
        assert (
            corpus.indexed_documents,
            corpus.evidence_documents,
            corpus.total_documents,
        ) == (1, 1, 2)
        assert list(corpus.graph.objects(None, KG.sourceDocument)) == [source]

        session.execute(
            text("DELETE FROM documents WHERE id = :id"), {"id": current.hex}
        )
        corpus = repository.load_corpus_with_coverage(
            max_bytes=limit, allow_partial=True
        )
        assert (
            corpus.indexed_documents,
            corpus.evidence_documents,
            corpus.total_documents,
        ) == (0, 0, 1)
        assert not corpus.graph


def _retrieval_for_graph(monkeypatch, graph, chunks, parents=()):
    from app.knowledge_graph.repository import GraphRepository
    from app.repositories.document.postgres import PostgresDocumentRepository

    indexed = {chunk.chunk_id: chunk for chunk in chunks}
    parent_index = {chunk.chunk_id: chunk for chunk in parents}
    monkeypatch.setattr(
        GraphRepository,
        "load_corpus_with_coverage",
        lambda _, **kwargs: graph_corpus(graph),
    )
    monkeypatch.setattr(
        PostgresDocumentRepository,
        "get_retrieved_chunks",
        lambda _, ids: {key: indexed[key] for key in ids if key in indexed},
    )
    monkeypatch.setattr(
        PostgresDocumentRepository,
        "get_parent_chunks",
        lambda _, ids: {key: parent_index[key] for key in ids if key in parent_index},
    )
    return GraphRetrieval(create_engine("sqlite://"), max_bytes=100_000, hops=2)


def _documented_chunk(document_id, text, page_number, *, start=100):
    chunk = make_chunk(text).model_copy(update={"document_id": document_id})
    span = DocumentSourceSpan(
        page_id=chunk.page_id,
        page_number=page_number,
        start_offset=start,
        end_offset=start + len(text),
        text=text,
    )
    chunk = chunk.model_copy(
        update={"page_number": page_number, "source_spans": [span]}
    )
    return chunk, Evidence(document_id, chunk.chunk_id, span)


@pytest.mark.parametrize(
    "top_k,shared_chunk,valid_second,complete",
    [
        (2, False, True, True),
        (1, False, True, False),
        (2, False, False, False),
        (1, True, True, True),
    ],
)
def test_verified_paths_keep_every_premise_after_top_k(
    monkeypatch,
    top_k,
    shared_chunk,
    valid_second,
    complete,
):
    doc = uuid4()
    bike, brake, pad = map(Entity, ("Bicycle", "Brake", "Pad"))
    first_fact = Fact(brake, Predicate.PART_OF, bike)
    second_fact = Fact(pad, Predicate.PART_OF, brake)
    first_text = "The brake is part of the bicycle."
    second_text = "The pad is part of the brake."
    first, first_source = _documented_chunk(
        doc, f"{first_text} {second_text}" if shared_chunk else first_text, 1
    )
    second, second_source = _documented_chunk(doc, second_text, 2)
    if shared_chunk:
        second_source = first_source
    elif not valid_second:
        second = second.model_copy(update={"source_spans": [], "text": "No proof"})
    graph = build_document_graph(
        doc, [(first_fact, first_source), (second_fact, second_source)]
    )
    retrieval = _retrieval_for_graph(monkeypatch, graph, [first, second])
    retrieval.verify_paths = True

    result = retrieval.retrieve_detailed("What parts does the Bicycle have?", top_k)

    assert result.chunks[0].chunk_id == first.chunk_id
    assert bool(result.paths) == complete
    if complete:
        assert [premise.assertion_id for premise in result.paths[0].premises] == [
            str(first_fact.uri),
            str(second_fact.uri),
        ]
        assert result.paths[0].premises[1].evidence[0].chunk_id == (
            first.chunk_id if shared_chunk else second.chunk_id
        )


@pytest.mark.parametrize("valid_offsets", [False, True])
def test_strict_graph_mention_checks_legacy_offsets_on_the_scoped_page(
    monkeypatch, valid_offsets
):
    from app.models.document import DocumentPage
    from app.repositories.document.postgres import PostgresDocumentRepository

    text = "Beacon identifies a safe location."
    legacy = make_chunk(text)
    prefix = "Preface. "
    page = DocumentPage(
        id=legacy.page_id,
        document_id=legacy.document_id,
        page_number=1,
        text=prefix + text,
    )
    offset = len(prefix) if valid_offsets else 0
    quote = DocumentSourceSpan(
        page_id=page.id,
        page_number=page.page_number,
        start_offset=offset,
        end_offset=offset + len(text),
        text=text,
    )
    graph = build_document_graph(
        legacy.document_id,
        [],
        mentions=[
            (Entity("Beacon"), Evidence(legacy.document_id, legacy.chunk_id, quote))
        ],
    )
    retrieval = _retrieval_for_graph(monkeypatch, graph, [legacy])
    monkeypatch.setattr(
        PostgresDocumentRepository,
        "get_document_page",
        lambda _, page_id: page if page_id == page.id else None,
    )
    retrieval.verify_paths = True

    result = retrieval.retrieve_detailed("What is Beacon?", 5)

    assert bool(result.chunks) == valid_offsets
    assert result.status == (
        "entity_mentions" if valid_offsets else "no_graph_evidence"
    )


def test_definition_outranks_intro_even_when_relations_exist(monkeypatch):
    document_id = uuid4()
    definition = "IA is a machine-based system that infers outputs from inputs."
    entity = Entity("IA", description=definition)
    intro, intro_evidence = _documented_chunk(
        document_id,
        "IA systems and their outputs are discussed in this introduction.",
        2,
    )
    gold, gold_evidence = _documented_chunk(document_id, definition, 4)
    relation, relation_evidence = _documented_chunk(
        document_id, "A compiler processes programs.", 7
    )
    graph = build_document_graph(
        document_id,
        [(Fact(entity, Predicate.USES, Entity("Compiler")), relation_evidence)],
        mentions=[(entity, intro_evidence), (entity, gold_evidence)],
    )
    retrieval = _retrieval_for_graph(monkeypatch, graph, [intro, gold, relation])

    ordinary = retrieval.retrieve_detailed("What is IA?", 1)
    assert [chunk.chunk_id for chunk in ordinary.chunks] == [relation.chunk_id]
    result = retrieval.retrieve_detailed("What is IA?", 1, intent="definition")

    assert [chunk.chunk_id for chunk in result.chunks] == [gold.chunk_id]
    assert result.chunks[0].text == definition
    assert result.chunks[0].source_spans == [gold_evidence.span]
    assert result.chunks[0].page_number == 4
    assert result.matched_entity_ids == (str(entity.uri),)


def test_intro_only_graph_does_not_synthesize_definition(monkeypatch):
    document_id = uuid4()
    invented = "IA is a machine-based system that infers outputs from inputs."
    entity = Entity("IA", description=invented)
    intro, evidence = _documented_chunk(
        document_id, "This introduction discusses IA systems.", 2
    )
    graph = build_document_graph(document_id, [], mentions=[(entity, evidence)])
    retrieval = _retrieval_for_graph(monkeypatch, graph, [intro])

    result = retrieval.retrieve_detailed("What is IA?", 3, intent="definition")

    assert [chunk.chunk_id for chunk in result.chunks] == [intro.chunk_id]
    assert result.chunks[0].text == "This introduction discusses IA systems."
    assert result.chunks[0].source_spans == [evidence.span]
    assert invented not in result.chunks[0].text
    assert all(span.page_number != 4 for c in result.chunks for span in c.source_spans)


@pytest.mark.parametrize("invalid", ["description", "quote", "offsets", "parent"])
def test_definition_drops_invalid_description_or_source_span(monkeypatch, invalid):
    document_id = uuid4()
    definition = "IA infers outputs from inputs."
    entity = Entity("IA", description=definition)
    intro, intro_evidence = _documented_chunk(
        document_id, "IA systems systems systems systems systems are introduced.", 2
    )
    text = "IA receives inputs." if invalid == "description" else definition
    candidate, evidence = _documented_chunk(document_id, text, 4)
    parents = []
    if invalid == "quote":
        evidence = Evidence(
            document_id,
            candidate.chunk_id,
            evidence.span.model_copy(update={"end_offset": 102, "text": "IA"}),
        )
    if invalid == "offsets":
        evidence = Evidence(
            document_id,
            candidate.chunk_id,
            evidence.span.model_copy(
                update={"start_offset": 101, "end_offset": 101 + len(text)}
            ),
        )
    if invalid == "parent":
        parent = candidate.model_copy(
            update={"chunk_id": uuid4(), "text": "Unrelated incompatible parent text."}
        )
        candidate = candidate.model_copy(update={"parent_id": parent.chunk_id})
        parents = [parent]
        assert not GraphEvidence(
            document_id, candidate.chunk_id, evidence.span
        ).supports(parent)
    graph = build_document_graph(
        document_id, [], mentions=[(entity, intro_evidence), (entity, evidence)]
    )
    retrieval = _retrieval_for_graph(
        monkeypatch, graph, [intro, candidate], parents=parents
    )

    result = retrieval.retrieve_detailed("Define IA systems", 1, intent="definition")

    expected = candidate if invalid == "parent" else intro
    assert [chunk.chunk_id for chunk in result.chunks] == [expected.chunk_id]
    assert result.chunks[0].source_spans == expected.source_spans
    if invalid == "offsets":
        assert not GraphEvidence(
            document_id, candidate.chunk_id, evidence.span
        ).supports(candidate)


def test_definition_promotes_parent_with_normalized_text_and_preserves_raw_span(
    monkeypatch,
):
    document_id = uuid4()
    raw = "IA is a machine-based\n  system that infers outputs."
    entity = Entity("IA", description=raw)
    leaf, evidence = _documented_chunk(document_id, raw, 4)
    leaf = leaf.model_copy(
        update={"text": "IA is a machine-based system that infers outputs."}
    )
    parent = leaf.model_copy(
        update={
            "chunk_id": uuid4(),
            "text": "Definitions. IA is a machine-based system that infers outputs.",
        }
    )
    leaf = leaf.model_copy(update={"parent_id": parent.chunk_id})
    graph = build_document_graph(document_id, [], mentions=[(entity, evidence)])
    retrieval = _retrieval_for_graph(monkeypatch, graph, [leaf], [parent])

    result = retrieval.retrieve_detailed("What is IA?", 1, intent="definition")

    assert [chunk.chunk_id for chunk in result.chunks] == [parent.chunk_id]
    assert result.chunks[0].source_spans == [evidence.span]
    assert GraphEvidence(document_id, leaf.chunk_id, evidence.span).supports(parent)


def test_definition_ranks_capped_overlap_then_page_and_chunk_uuid(monkeypatch):
    document_id = uuid4()
    entity = Entity("IA")
    chunks, mentions = [], []
    for number, page, text in [
        (4, 1, "IA systems systems systems systems."),
        (3, 4, "IA systems systems systems systems systems systems."),
        (2, 2, "IA systems systems systems systems systems."),
        (1, 2, "IA systems systems systems systems systems."),
    ]:
        chunk, evidence = _documented_chunk(document_id, text, page)
        span = evidence.span.model_copy(update={"page_id": UUID(int=5 - number)})
        chunk = chunk.model_copy(
            update={
                "chunk_id": UUID(int=number),
                "page_id": span.page_id,
                "source_spans": [span],
            }
        )
        evidence = Evidence(document_id, chunk.chunk_id, span)
        chunks.append(chunk)
        mentions.append((entity, evidence))
    graph = build_document_graph(document_id, [], mentions=mentions)
    retrieval = _retrieval_for_graph(monkeypatch, graph, chunks)

    result = retrieval.retrieve_detailed("Define IA systems", 4, intent="definition")

    assert [chunk.chunk_id for chunk in result.chunks] == [
        UUID(int=1),
        UUID(int=2),
        UUID(int=3),
        UUID(int=4),
    ]


def test_definition_merges_explicit_seed_mentions_without_term_fanout(monkeypatch):
    document_id = uuid4()
    entity = Entity("IA", description="IA infers outputs.")
    gold, evidence = _documented_chunk(document_id, "IA infers outputs.", 4)
    distractor, other_evidence = _documented_chunk(
        document_id, "Systems systems systems are discussed here.", 1
    )
    graph = build_document_graph(
        document_id,
        [],
        mentions=[(entity, evidence), (Entity("Systems overview"), other_evidence)],
    )
    retrieval = _retrieval_for_graph(monkeypatch, graph, [gold, distractor])

    result = retrieval.retrieve_detailed(
        "Define systems", 3, entity_ids=[str(entity.uri)], intent="definition"
    )

    assert [chunk.chunk_id for chunk in result.chunks] == [gold.chunk_id]


def test_definition_keeps_defining_quote_when_chunk_also_has_relation_evidence(
    monkeypatch,
):
    document_id = uuid4()
    description = "IA infers outputs."
    entity = Entity("IA", description=description)
    prefix = "IA uses a compiler. "
    gold, full = _documented_chunk(document_id, prefix + description, 4)
    relation = Evidence(
        document_id,
        gold.chunk_id,
        full.span.model_copy(
            update={"text": prefix.rstrip(), "end_offset": 100 + len(prefix.rstrip())}
        ),
    )
    defining = Evidence(
        document_id,
        gold.chunk_id,
        full.span.model_copy(
            update={"text": description, "start_offset": 100 + len(prefix)}
        ),
    )
    intro, intro_evidence = _documented_chunk(
        document_id, "IA systems systems systems are introduced.", 2
    )
    graph = build_document_graph(
        document_id,
        [(Fact(entity, Predicate.USES, Entity("Compiler")), relation)],
        mentions=[(entity, relation), (entity, defining), (entity, intro_evidence)],
    )
    retrieval = _retrieval_for_graph(monkeypatch, graph, [intro, gold])

    result = retrieval.retrieve_detailed("Define IA systems", 5, intent="definition")

    assert [chunk.chunk_id for chunk in result.chunks] == [
        gold.chunk_id,
        intro.chunk_id,
    ]
    assert result.chunks[0].source_spans == [full.span]


@pytest.mark.parametrize("both_retained", [False, True])
def test_grade_only_receives_graph_paths_with_all_sources(both_retained):
    from types import SimpleNamespace
    from unittest.mock import Mock

    from app.agents.tools.grade_retrieved_chunks import grade_retrieval
    from app.agents.tools.search_knowledge_base import retrieve_chunks
    from app.knowledge_graph.graph_retrieval import (
        GraphEvidence,
        GraphPath,
        GraphPremise,
    )
    from app.models.document import DocumentSourceSpan
    from app.models.retrieval import RetrievalMode
    from app.models.validation import RelevanceGrade
    from tests.helpers import make_context

    first, second = make_chunk("First premise."), make_chunk("Second premise.")

    def evidence(chunk):
        return GraphEvidence(
            chunk.document_id,
            chunk.chunk_id,
            DocumentSourceSpan(
                page_id=chunk.page_id,
                page_number=1,
                start_offset=0,
                end_offset=len(chunk.text),
                text=chunk.text,
            ),
        )

    path = GraphPath(
        (
            GraphPremise("first", (evidence(first),)),
            GraphPremise("second", (evidence(second),)),
        )
    )
    selected = [first, second] if both_retained else [first]
    retrieve_mode = Mock(
        return_value=SimpleNamespace(
            chunks=selected,
            effective_mode=RetrievalMode.GRAPH,
            graph_status=None,
            graph_paths=(path,),
        )
    )
    context = make_context(retrieval=SimpleNamespace(retrieve_mode=retrieve_mode))
    context.retrieval_mode = RetrievalMode.GRAPH
    grader = Mock(
        return_value=RelevanceGrade(
            relevant_chunk_numbers=[1], covers_question=False, missing_aspects=[]
        )
    )
    context.validation_service.grade_relevance = grader

    retrieve_chunks("question", "normal", context)
    grade_retrieval("question", context)

    assert grader.call_args.args[1] == selected
    assert grader.call_args.kwargs.get("graph_passages", ()) == (
        ((1, 2),) if both_retained else ()
    )
    assert context.graph_paths == []
