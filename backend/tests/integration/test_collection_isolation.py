# I documenti delle collezioni condividono parte del lessico per verificare che la
# ricerca rispetti il perimetro anche quando un risultato esterno è pertinente.

"""Real pgvector/RDF checks with overlapping vocabulary and adversarial UUIDs."""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from rdflib import RDFS, URIRef
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.orm import Session
from starlette.requests import Request

from app.agents.context import KnowledgeBaseContext
from app.agents.tools.read_page import read_document_page
from app.database import initialize_db  # noqa: F401
from app.database.base import Base
from app.database.collection import (
    CollectionJobModel,
    CollectionModel,
    CollectionOntologyModel,
)
from app.database.conversation import ConversationRoutingDecisionModel
from app.database.document import DocumentModel
from app.database.knowledge_graph import (
    DocumentKnowledgeGraphModel,
    GraphIndexAttemptModel,
)
from app.dependencies.scope import get_collection_scope
from app.knowledge_graph.graph_retrieval import GraphRetrieval
from app.knowledge_graph.rdf import (
    Entity,
    Evidence,
    Fact,
    Predicate,
    build_document_graph,
)
from app.knowledge_graph.repository import GraphRepository, GraphScopeUnavailable
from app.models.collection import CollectionCreate
from app.models.collection_routing import ConversationRoutingTrace
from app.models.conversation import ConversationMessage
from app.models.document import (
    Document,
    DocumentChunk,
    DocumentPage,
    DocumentSourceSpan,
)
from app.models.ontology import OntologySchema
from app.models.retrieval import RetrievalMode
from app.repositories.collection import CollectionRepository
from app.repositories.conversation.postgres import PostgresConversationRepository
from app.repositories.document.postgres import PostgresDocumentRepository
from app.services.collection import CollectionService
from app.services.retrieval import RetrievalService

DATABASE_URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="TEST_DATABASE_URL not set")


@pytest.fixture
def corpus():
    schema_name = "collection_isolation_" + uuid4().hex
    admin = create_engine(DATABASE_URL)
    with admin.begin() as connection:
        connection.execute(
            text("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
        )
        connection.execute(text(f'CREATE SCHEMA "{schema_name}"'))
    engine = create_engine(
        DATABASE_URL,
        connect_args={"options": f"-csearch_path={schema_name},public"},
        execution_options={"schema_translate_map": {None: schema_name}},
    )
    Base.metadata.create_all(engine)
    identifiers = []
    with Session(engine) as session:
        service = CollectionService(CollectionRepository(session))
        a, b = [service.create(CollectionCreate(name=name)) for name in ("A", "B")]
        identifiers.extend([a.id, b.id])
        documents = []
        # Il marcatore è diverso per collezione, mentre testo di contesto ed embedding
        # sono confrontabili.
        for collection, marker in ((a, "ALPHA"), (b, "BETA")):
            quote = f"Risk provider requires obligation {marker}."
            document = Document(
                collection_id=collection.id,
                name=f"{marker}.pdf",
                content=b"%PDF",
                uploaded_at=None,
            )
            page = DocumentPage(document_id=document.id, page_number=1, text=quote)
            span = DocumentSourceSpan(
                page_id=page.id,
                page_number=1,
                start_offset=0,
                end_offset=len(quote),
                text=quote,
            )
            chunk = DocumentChunk(
                id=uuid4(),
                page_id=page.id,
                chunk_index=0,
                text=quote,
                embedding=[1.0] + [0.0] * 767,
                source_spans=[span],
            )
            PostgresDocumentRepository(session).insert(document, [page], [chunk])
            graph = build_document_graph(
                document.id,
                [
                    (
                        Fact(
                            Entity("Risk provider"),
                            Predicate.REQUIRES,
                            Entity("obligation"),
                        ),
                        Evidence(document.id, chunk.id, span),
                    )
                ],
            )
            GraphRepository(session).replace(document.id, graph)
            session.commit()
            documents.append((document, page, chunk))
        yield engine, session, a, b, documents
        session.rollback()
        for identifier in identifiers:
            collection = session.get(CollectionModel, identifier)
            if collection is not None:
                session.delete(collection)
        session.commit()
    engine.dispose()
    with admin.begin() as connection:
        connection.execute(text(f'DROP SCHEMA "{schema_name}" CASCADE'))
    admin.dispose()


def test_routing_catalog_uses_only_nonempty_collections_and_independent_metadata(
    corpus,
):
    _, session, a, b, _ = corpus
    empty = CollectionModel(
        name="Empty collection", description="No uploaded documents"
    )
    independent = DocumentModel(
        id=uuid4(), name="AI Act independent.pdf", content=b"%PDF"
    )
    session.add_all([empty, independent])
    session.commit()
    try:
        candidates = CollectionRepository(session).routing_candidates()
        assert {c.collection_id for c in candidates} == {a.id, b.id, None}
        assert all(c.document_count == 1 for c in candidates)
        assert "AI Act independent.pdf" in next(
            c.description for c in candidates if c.collection_id is None
        )
        assert CollectionRepository(session).contains_documents(a.id)
        assert not CollectionRepository(session).contains_documents(empty.id)
    finally:
        session.delete(independent)
        session.delete(empty)
        session.commit()


def test_routing_trace_survives_reload_and_cascades_with_conversation(corpus):
    _, session, a, _, _ = corpus
    repository = PostgresConversationRepository(session)
    trace = ConversationRoutingTrace(
        mode="automatic",
        reason="La domanda cita AI Act.",
        model="fixture-router",
        elapsed_ms=12,
        candidate_ids=[a.id],
    )
    conversation = repository.create(a.id, routing=trace)
    identifier = conversation.id
    session.expire_all()
    restored = repository.get(identifier)
    assert restored.collection_id == a.id
    assert restored.routing == trace
    assert session.get(ConversationRoutingDecisionModel, identifier) is not None
    repository.delete(identifier)
    assert session.get(ConversationRoutingDecisionModel, identifier) is None


def test_legacy_conversations_keep_scope_without_routing_trace(corpus):
    _, session, a, _, _ = corpus
    repository = PostgresConversationRepository(session)
    conversation = repository.create(a.id)
    restored = repository.get(conversation.id)
    assert restored.collection_id == a.id
    assert restored.routing is None
    repository.delete(conversation.id)


@pytest.mark.parametrize("mode", list(RetrievalMode))
def test_all_retrieval_modes_exclude_overlapping_foreign_collection(corpus, mode):
    engine, session, a, _, documents = corpus
    repository = PostgresDocumentRepository(session, collection_id=a.id, scoped=True)
    service = RetrievalService(
        SimpleNamespace(embed=lambda _: [1.0] + [0.0] * 767),
        repository,
        graph_retrieval=GraphRetrieval(
            engine, max_bytes=100_000, hops=2, collection_id=a.id, scoped=True
        ),
    )
    outcome = service.retrieve_mode("What does Risk provider require?", mode, top_k=10)
    assert outcome.chunks
    assert {hit.document_id for hit in outcome.chunks} == {documents[0][0].id}
    assert all("BETA" not in hit.text for hit in outcome.chunks)
    assert outcome.effective_mode == mode


def test_foreign_document_page_chunk_and_parent_uuid_are_inaccessible(corpus):
    _, session, a, _, documents = corpus
    foreign, page, chunk = documents[1]
    repository = PostgresDocumentRepository(session, collection_id=a.id, scoped=True)
    assert repository.get(foreign.id) is None
    assert repository.get_document_page(page.id) is None
    assert repository.get_page_details(page.id) is None
    assert repository.get_document_chunk(chunk.id) is None
    assert repository.get_parent_chunks([chunk.id]) == {}
    assert repository.get_retrieved_chunks([chunk.id]) == {}
    assert not repository.delete(foreign.id)


def test_agent_page_reader_and_grounding_registry_cannot_resolve_foreign_uuids(corpus):
    _, session, a, _, documents = corpus
    repository = PostgresDocumentRepository(session, collection_id=a.id, scoped=True)
    retrieval = RetrievalService(
        SimpleNamespace(embed=lambda _: [1.0] + [0.0] * 767), repository
    )
    context = KnowledgeBaseContext(
        retrieval_service=retrieval,
        validation_service=SimpleNamespace(),
        collection_id=a.id,
    )
    own = repository.get_retrieved_chunks([documents[0][2].id])[documents[0][2].id]
    context.register([own])
    assert "BETA" not in read_document_page(str(documents[1][1].id), context)
    assert context.pages_read == {}
    resolved, invalid = context.resolve_evidence([str(documents[1][2].id)])
    assert invalid == [str(documents[1][2].id)]
    assert resolved == [own]


def test_conversation_scope_comes_from_database_and_cannot_be_switched(corpus):
    _, session, a, b, _ = corpus
    conversation = PostgresConversationRepository(session).create(a.id)
    request = Request(
        {
            "type": "http",
            "path_params": {"conversation_id": str(conversation.id)},
            "query_string": b"",
        }
    )
    assert get_collection_scope(request, None, session) == a.id
    conflict = Request(
        {
            "type": "http",
            "path_params": {"conversation_id": str(conversation.id)},
            "query_string": f"collection_id={b.id}".encode(),
        }
    )
    with pytest.raises(HTTPException) as error:
        get_collection_scope(conflict, b.id, session)
    assert error.value.status_code == 409
    session.rollback()


def test_independent_document_scope_excludes_every_collection(corpus):
    engine, session, _, _, _ = corpus
    repository = PostgresDocumentRepository(session, scoped=True)
    assert repository.search([1.0] + [0.0] * 767, 10, 0.5) == []
    assert repository.list_documents() == []
    assert GraphRetrieval(engine, max_bytes=100_000, hops=2, scoped=True).retrieve(
        "risk", 10
    ) == ([], "not_indexed")


def test_foreign_citation_cannot_be_persisted_to_conversation(corpus):
    _, session, a, _, documents = corpus
    conversations = PostgresConversationRepository(session)
    conversation = conversations.create(a.id)
    foreign_chunk = PostgresDocumentRepository(session).get_retrieved_chunks(
        [documents[1][2].id]
    )
    message = ConversationMessage(
        id=None,
        conversation_id=conversation.id,
        role="assistant",
        content="Unsupported",
        resources=list(foreign_chunk.values()),
        created_at=None,
    )
    with pytest.raises(ValueError, match="conversation collection"):
        conversations.add_message(conversation.id, message)
    assert conversations.get_messages(conversation.id) == []


def schema():
    return OntologySchema(
        domain_name="Risk rules",
        classes=[{"id": "RiskProvider", "label": "Risk provider"}],
    )


def test_approval_hides_incompatible_graph_and_hybrid_falls_back(corpus):
    engine, session, a, _, _ = corpus
    collections = CollectionService(CollectionRepository(session))
    proposal = collections.store_proposal(a.id, schema())
    session.commit()
    collections.approve(a.id, proposal.id)
    graphs = GraphRetrieval(
        engine, max_bytes=100_000, hops=2, collection_id=a.id, scoped=True
    )
    assert graphs.retrieve("Risk provider", 10) == ([], "graph_incompatible")
    service = RetrievalService(
        SimpleNamespace(embed=lambda _: [1.0] + [0.0] * 767),
        PostgresDocumentRepository(session, collection_id=a.id, scoped=True),
        graph_retrieval=graphs,
    )
    outcome = service.retrieve_mode("risk", RetrievalMode.HYBRID)
    assert outcome.effective_mode == RetrievalMode.VECTOR
    assert outcome.graph_status == "graph_incompatible"
    assert outcome.chunks


def test_concurrent_approvals_leave_exactly_one_active_version(corpus):
    engine, session, a, _, _ = corpus
    service = CollectionService(CollectionRepository(session))
    proposals = [service.store_proposal(a.id, schema()) for _ in range(2)]
    session.commit()
    ids = [proposal.id for proposal in proposals]
    session.rollback()

    def approve(identifier):
        with Session(engine) as worker:
            CollectionService(CollectionRepository(worker)).approve(a.id, identifier)

    with ThreadPoolExecutor(max_workers=2) as workers:
        list(workers.map(approve, ids))
    session.expire_all()
    versions = session.scalars(
        select(CollectionOntologyModel).where(
            CollectionOntologyModel.collection_id == a.id
        )
    ).all()
    approved = [row.id for row in versions if row.status == "approved"]
    assert len(approved) == 1
    assert session.get(CollectionModel, a.id).active_ontology_id == approved[0]


def test_collection_deletion_cascades_documents_graphs_conversations(corpus):
    _, session, a, b, documents = corpus
    conversations = PostgresConversationRepository(session)
    conversation = conversations.create(a.id)
    CollectionService(CollectionRepository(session)).delete(a.id)
    assert session.get(DocumentModel, documents[0][0].id) is None
    assert GraphRepository(session).get(documents[0][0].id) is None
    assert conversations.get(conversation.id) is None
    assert session.get(CollectionModel, b.id) is not None
    assert session.get(DocumentModel, documents[1][0].id) is not None


def test_manual_document_reindex_is_durable_and_invalidates_running_attempt(corpus):
    from app.api.knowledge_graph import reindex_document

    _, session, a, _, documents = corpus
    document_id = documents[0][0].id
    old_token = uuid4()
    session.add(
        GraphIndexAttemptModel(
            document_id=document_id,
            attempt_id=old_token,
            status="indexing",
            ontology_version="1",
            started_at=datetime.now(UTC),
        )
    )
    session.commit()
    reindex_document(document_id, session, a.id)
    session.expire_all()
    snapshot = session.get(DocumentKnowledgeGraphModel, document_id)
    attempt = session.get(GraphIndexAttemptModel, document_id)
    assert snapshot.ontology_version == "1"
    assert attempt.attempt_id != old_token and attempt.status == "queued"
    job = session.scalar(
        select(CollectionJobModel).where(
            CollectionJobModel.collection_id == a.id,
            CollectionJobModel.kind == "reindex",
        )
    )
    assert job.status == "pending"


def test_diverse_ontology_sampling_reads_ranked_prefixes_in_one_scoped_batch(corpus):
    from sqlalchemy import event

    from app.database.document import DocumentPageModel

    engine, session, collection, _, documents = corpus
    document, first, _ = documents[0]
    original = first.text
    rare = "Distinct oversight policy. The appointed specialist verifies every notice."
    pages = [
        DocumentPageModel(
            id=uuid4(),
            document_id=document.id,
            page_number=i,
            text=rare if i == 5 else original,
        )
        for i in range(2, 14)
    ]
    session.add_all(pages)
    session.commit()
    prefix_reads = []

    def observe(_conn, cursor, statement, _parameters, _context, _executemany):
        if "substr(" in statement.lower():
            prefix_reads.append(cursor.rowcount)

    repository = CollectionRepository(session)
    baseline = repository.samples(collection.id)
    event.listen(engine, "after_cursor_execute", observe)
    try:
        diverse = repository.samples(collection.id, diversify=True)
    finally:
        event.remove(engine, "after_cursor_execute", observe)

    assert prefix_reads == [12]
    assert all(rare != result["text"] for result in baseline)
    assert [result["text"] for result in diverse] == [original, rare, original]
    assert {result["document_id"] for result in diverse} == {str(document.id)}


def test_identical_extraction_keeps_distinct_checkpoint_spans_with_one_paid_call(
    corpus,
):
    from app.database.graph_checkpoint import DocumentGraphExtractionCheckpointModel
    from app.knowledge_graph.extraction import KnowledgeExtractor
    from app.knowledge_graph.rdf import KG
    from benchmarks.graph_build import benchmark_document_index

    engine, session, collection, _, _ = corpus
    quote = "A risk provider requires a safety rule."
    extraction = {
        "entities": [
            {"id": "risk", "name": "risk provider", "kind": "Concept", "quote": quote},
            {"id": "rule", "name": "safety rule", "kind": "Concept", "quote": quote},
        ],
        "relations": [
            {
                "subject": "risk",
                "predicate": "requires",
                "object": "rule",
                "quote": quote,
            }
        ],
    }

    def invoke(_messages):
        return {
            "raw": SimpleNamespace(
                usage_metadata={"input_tokens": 23, "output_tokens": 17}
            ),
            "parsed": extraction,
            "parsing_error": None,
        }

    statement = Fact(
        Entity("risk provider", "Concept", collection_id=collection.id),
        Predicate.REQUIRES,
        Entity("safety rule", "Concept", collection_id=collection.id),
    ).uri
    for reuse, calls in ((False, 2), (True, 1)):
        document = Document(
            collection_id=collection.id,
            name=f"repeated-{reuse}.pdf",
            content=b"%PDF",
            uploaded_at=None,
        )
        reference = set()
        pages, chunks = [], []
        for number, prefix in enumerate(("Heading. ", "Second heading. "), 1):
            page = DocumentPage(
                document_id=document.id, page_number=number, text=prefix + quote
            )
            pages.append(page)
            chunks.append(
                DocumentChunk(
                    id=uuid4(),
                    page_id=page.id,
                    chunk_index=0,
                    text=quote,
                    embedding=[1.0] + [0.0] * 767,
                    source_spans=[
                        DocumentSourceSpan(
                            page_id=page.id,
                            page_number=number,
                            start_offset=len(prefix),
                            end_offset=len(page.text),
                            text=quote,
                        )
                    ],
                )
            )
            reference.add(
                (
                    str(statement),
                    str(KG[f"page/{page.id}"]),
                    len(prefix),
                    len(page.text),
                )
            )
        PostgresDocumentRepository(session).insert(document, pages, chunks)
        session.commit()

        report = benchmark_document_index(
            engine,
            KnowledgeExtractor(
                SimpleNamespace(invoke=invoke), reuse_identical_inputs=reuse
            ),
            document.id,
            collection_id=collection.id,
            reference=reference,
        )

        assert report["model_calls"] == calls
        assert (report["input_tokens"], report["output_tokens"]) == (
            23 * calls,
            17 * calls,
        )
        assert (report["assertions"], report["occurrences"], report["span_recall"]) == (
            1,
            2,
            1.0,
        )
        rows = session.scalars(
            select(DocumentGraphExtractionCheckpointModel).where(
                DocumentGraphExtractionCheckpointModel.document_id == document.id
            )
        ).all()
        assert {r.chunk_id for r in rows} == {chunk.id for chunk in chunks}
        assert sum(r.input_tokens or 0 for r in rows) == 23 * calls


def test_rapid_reapproval_fences_old_index_checkpoints_and_publication(corpus):
    from app.database.graph_checkpoint import DocumentGraphExtractionCheckpointModel
    from app.knowledge_graph.checkpoints import GraphJobFence, GraphWorkStopped
    from app.knowledge_graph.extraction import KnowledgeExtractor
    from app.knowledge_graph.indexing import index_document
    from app.services.collection_jobs import CollectionJobRunner

    engine, session, collection, _, documents = corpus
    collection_id, document_id = collection.id, documents[0][0].id
    service = CollectionService(CollectionRepository(session))
    proposals = [service.store_proposal(collection_id, schema()) for _ in range(2)]
    session.commit()
    old_version, new_version = [proposal.id for proposal in proposals]
    service.approve(collection_id, old_version)

    def claim_rebuild():
        job_id, revision = session.execute(
            select(CollectionJobModel.id, CollectionJobModel.revision).where(
                CollectionJobModel.collection_id == collection_id,
                CollectionJobModel.kind == "reindex",
            )
        ).one()
        session.rollback()
        return CollectionJobRunner(engine).claim(job_id=job_id, revision=revision)

    job = claim_rebuild()
    assert job is not None
    old_fence = GraphJobFence(job.id, job.revision, job.lease_token)

    def approve_during_extraction(_messages):
        with Session(engine) as worker:
            CollectionService(CollectionRepository(worker)).approve(
                collection_id, new_version
            )
        return {"entities": [], "relations": []}

    with pytest.raises(GraphWorkStopped):
        index_document(
            engine,
            KnowledgeExtractor(SimpleNamespace(invoke=approve_during_extraction)),
            document_id,
            expected_collection_id=collection_id,
            job_fence=old_fence,
        )

    replacement = claim_rebuild()
    assert replacement is not None and replacement.revision != job.revision
    extractor = KnowledgeExtractor(
        SimpleNamespace(invoke=lambda _: {"entities": [], "relations": []})
    )
    index_document(
        engine,
        extractor,
        document_id,
        expected_collection_id=collection_id,
        job_fence=GraphJobFence(
            replacement.id, replacement.revision, replacement.lease_token
        ),
    )
    with pytest.raises(GraphWorkStopped):
        index_document(
            engine,
            extractor,
            document_id,
            expected_collection_id=collection_id,
            job_fence=old_fence,
        )
    snapshot = session.get(DocumentKnowledgeGraphModel, document_id)
    assert snapshot.ontology_version == str(new_version)
    versions = session.scalars(
        select(DocumentGraphExtractionCheckpointModel.ontology_version).where(
            DocumentGraphExtractionCheckpointModel.document_id == document_id
        )
    ).all()
    assert versions == [str(new_version)]


def test_graph_statistics_and_loading_apply_combined_ontology_byte_budget(corpus):
    from app.api.knowledge_graph import graph_statistics
    from app.knowledge_graph.repository import GraphCorpusTooLarge

    _, session, a, _, documents = corpus
    service = CollectionService(CollectionRepository(session))
    proposal = service.store_proposal(a.id, schema())
    session.commit()
    service.approve(a.id, proposal.id)
    snapshot = session.get(DocumentKnowledgeGraphModel, documents[0][0].id)
    snapshot.ontology_version = str(proposal.id)
    session.commit()
    snapshot_bytes = len(snapshot.asserted_turtle.encode("utf-8"))
    ontology_bytes = len(proposal.turtle.encode("utf-8"))
    settings = SimpleNamespace(
        graph_retrieval_max_bytes=snapshot_bytes + 1, graph_retrieval_hops=2
    )
    statistics = graph_statistics(session, settings, a.id)
    assert statistics.serialized_bytes == snapshot_bytes + ontology_bytes
    assert not statistics.available
    with pytest.raises(GraphCorpusTooLarge):
        GraphRepository(session, collection_id=a.id, scoped=True).load_corpus(
            max_bytes=snapshot_bytes + 1
        )


def test_partial_snapshots_preserve_scope_version_and_live_evidence(corpus):
    from rdflib import Graph

    engine, session, collection, _, documents = corpus
    active = documents[0][0]
    stale = DocumentModel(
        id=uuid4(), collection_id=collection.id, name="Stale", content=b"%PDF"
    )
    session.add(stale)
    session.flush()
    session.add(
        DocumentKnowledgeGraphModel(
            document_id=stale.id,
            ontology_version="superseded",
            asserted_turtle="x" * 100_001,
        )
    )
    for index in range(8):
        metadata = DocumentModel(
            id=uuid4(),
            collection_id=collection.id,
            name=f"Metadata {index}",
            content=b"%PDF",
        )
        session.add(metadata)
        session.flush()
        rdf = Graph()
        rdf.add((URIRef(f"urn:metadata:{index}"), RDFS.label, URIRef("urn:label")))
        GraphRepository(session).replace(metadata.id, rdf)
    session.commit()

    def reader(allow_partial=True, max_bytes=100_000):
        return GraphRetrieval(
            engine,
            max_bytes=max_bytes,
            hops=2,
            collection_id=collection.id,
            scoped=True,
            allow_partial=allow_partial,
        )

    partial = reader()
    chunks, status = partial.retrieve("Risk provider", 10)
    assert status == "partial_coverage"
    assert {chunk.document_id for chunk in chunks} == {active.id}
    assert partial.coverage() == {
        "indexed_documents": 9,
        "evidence_documents": 1,
        "total_documents": 10,
        "ontology_version": "1",
    }
    assert reader(allow_partial=False).retrieve("Risk provider", 10) == (
        [],
        "graph_incompatible",
    )
    assert reader(max_bytes=5).retrieve("Risk provider", 10) == ([], "corpus_limit")

    session.delete(session.get(DocumentModel, active.id))
    session.commit()
    updated = reader()
    assert updated.retrieve("Risk provider", 10) == ([], "no_graph_evidence")
    assert updated.coverage() == {
        "indexed_documents": 8,
        "evidence_documents": 0,
        "total_documents": 9,
        "ontology_version": "1",
    }
    # A reader holding the old corpus still verifies every premise against live chunks.
    assert partial.retrieve("Risk provider", 10) == ([], "partial_coverage")

    service = CollectionService(CollectionRepository(session))
    proposal = service.store_proposal(collection.id, schema())
    session.commit()
    service.approve(collection.id, proposal.id)
    changed = reader()
    assert changed.retrieve("Risk provider", 10) == ([], "not_indexed")
    assert changed.coverage() == {
        "indexed_documents": 0,
        "evidence_documents": 0,
        "total_documents": 9,
        "ontology_version": str(proposal.id),
    }


def test_ann_uses_same_scope_model_and_threshold_as_exact_control(corpus):
    from benchmarks.graph_rag import Dataset, Question, Reference
    from benchmarks.retrieval_variants import compare_ann

    engine, session, collection, _, documents = corpus
    for document, _, _ in documents:
        session.get(DocumentModel, document.id).embedding_model = "fixture"
    session.commit()
    _, page, chunk = documents[0]
    evidence = [Reference(document="ALPHA.pdf", page=1, quote=page.text)]
    dataset = Dataset(
        corpus="synthetic",
        questions=[
            Question(
                id=identifier,
                query=identifier,
                category="rare_term",
                evidence=evidence,
                reference_answer=page.text,
                required_phrases=["Risk provider"],
            )
            for identifier in ("matching", "below-threshold")
        ],
    )
    report = compare_ann(
        dataset,
        engine,
        collection.id,
        "fixture",
        lambda query: [1.0 if query == "matching" else -1.0] + [0.0] * 767,
        top_k=10,
        passes=1,
    )

    matched, below_threshold = report["rows"]
    assert matched["ann_ids"] == matched["exact_ids"] == [str(chunk.id)]
    assert matched["selectivity"] == 0.5
    assert below_threshold["ann_ids"] == below_threshold["exact_ids"] == []


def test_scoped_graph_reads_completeness_and_payload_from_one_snapshot(corpus):
    engine, session, collection, _, documents = corpus
    with Session(engine) as writer:
        second = DocumentModel(
            id=uuid4(), collection_id=collection.id, name="Second", content=b"%PDF"
        )
        writer.add(second)
        writer.flush()
        second_id = second.id
        writer.add(
            DocumentKnowledgeGraphModel(
                document_id=second_id,
                ontology_version="1",
                asserted_turtle='<urn:second> <urn:predicate> "second" .',
            )
        )
        writer.commit()

    removed = False

    def remove_snapshot_after_first_graph_select(
        conn, cursor, statement, parameters, context, executemany
    ):
        nonlocal removed
        if (
            not removed
            and statement.lstrip().startswith("SELECT")
            and "document_knowledge_graphs" in statement
        ):
            removed = True
            with Session(engine) as writer:
                row = writer.get(DocumentKnowledgeGraphModel, second_id)
                assert row is not None
                writer.delete(row)
                writer.commit()

    repository = GraphRepository(session, collection_id=collection.id, scoped=True)
    event.listen(
        engine, "after_cursor_execute", remove_snapshot_after_first_graph_select
    )
    try:
        graph = repository.load_corpus(max_bytes=100_000)
    finally:
        event.remove(
            engine, "after_cursor_execute", remove_snapshot_after_first_graph_select
        )
    assert (URIRef("urn:second"), URIRef("urn:predicate"), None) in graph
    assert session.get(DocumentKnowledgeGraphModel, documents[0][0].id) is not None
    with pytest.raises(GraphScopeUnavailable, match="graph_incompatible"):
        repository.load_corpus(max_bytes=100_000)


def test_graph_retrieval_reuses_current_scoped_snapshot_across_readers(corpus):
    engine, session, a, b, documents = corpus

    def retrieval(collection_id, max_bytes=100_000):
        return GraphRetrieval(
            engine,
            max_bytes=max_bytes,
            hops=2,
            collection_id=collection_id,
            scoped=True,
        )

    def read(run_search=False):
        reader = retrieval(a.id)
        if run_search:
            chunks, status = reader.retrieve("Risk provider", 10)
            assert status is None
            assert {chunk.document_id for chunk in chunks} == {documents[0][0].id}
        graph, status = reader._snapshot()
        assert status is None
        return graph

    with ThreadPoolExecutor(max_workers=4) as readers:
        graphs = list(readers.map(read, [True] * 8))
    original = graphs[0]
    assert original and all(graph is original for graph in graphs)
    assert retrieval(b.id)._snapshot()[0] is not original
    assert retrieval(a.id, max_bytes=1)._snapshot() == (None, "corpus_limit")

    document = documents[0][0]
    snapshot = session.get(DocumentKnowledgeGraphModel, document.id)
    old_turtle = snapshot.asserted_turtle
    assert "Risk provider" in old_turtle
    new_turtle = old_turtle.replace("Risk provider", "Risk reviewer")
    assert len(new_turtle) == len(old_turtle)
    snapshot.asserted_turtle = new_turtle
    session.commit()
    replacement = read()
    assert replacement is not original
    assert "Risk reviewer" in {
        str(label) for label in replacement.objects(None, RDFS.label)
    }
    assert "Risk provider" in {
        str(label) for label in original.objects(None, RDFS.label)
    }

    generic = GraphRepository(session, collection_id=a.id, scoped=True)
    mutable_graph = generic.load_corpus(max_bytes=100_000)
    mutable_graph.remove((None, None, None))
    assert replacement and read() is replacement
    assert generic.load_corpus(max_bytes=100_000)

    service = CollectionService(CollectionRepository(session))
    proposal = service.store_proposal(a.id, schema())
    session.commit()
    service.approve(a.id, proposal.id)
    assert retrieval(a.id)._snapshot() == (None, "graph_incompatible")
    snapshot = session.get(DocumentKnowledgeGraphModel, document.id)
    snapshot.ontology_version = str(proposal.id)
    session.commit()
    changed_ontology = read()
    assert changed_ontology is not replacement
    assert read() is changed_ontology

    session.delete(session.get(DocumentKnowledgeGraphModel, document.id))
    session.commit()
    assert retrieval(a.id)._snapshot() == (None, "graph_incompatible")
    session.add(
        DocumentKnowledgeGraphModel(
            document_id=document.id,
            ontology_version=str(proposal.id),
            asserted_turtle=old_turtle,
        )
    )
    session.commit()
    restored = read()
    assert restored is not changed_ontology
    assert "Risk provider" in {
        str(label) for label in restored.objects(None, RDFS.label)
    }


def test_graph_cache_checks_utf8_size_on_every_reader(corpus):
    from app.knowledge_graph.repository import GraphCorpusTooLarge

    engine, session, collection, _, documents = corpus
    snapshot = session.get(DocumentKnowledgeGraphModel, documents[0][0].id)
    original = snapshot.asserted_turtle
    # Leave only one graph statement so exceeding the limit does not require
    # parsing a large RDF fixture. The extra octets are in a valid comment.
    prefix = '<urn:big> <urn:predicate> "yes" .\n#'
    snapshot.asserted_turtle = prefix + "é" * (2 * 1024 * 1024)
    size = len(snapshot.asserted_turtle.encode("utf-8"))
    assert len(snapshot.asserted_turtle) < 4 * 1024 * 1024 < size
    session.commit()

    def read(max_bytes):
        return GraphRetrieval(
            engine,
            collection_id=collection.id,
            scoped=True,
            max_bytes=max_bytes,
            hops=1,
        )._snapshot()

    first, status = read(size)
    assert status is None and (URIRef("urn:big"), None, None) in first
    second, status = read(size)
    assert status is None and second is not first
    assert read(size - 1) == (None, "corpus_limit")

    snapshot.asserted_turtle = original
    session.commit()
    exact_limit = len(original.encode("utf-8"))
    current, status = read(exact_limit)
    assert status is None and current is not None
    assert read(exact_limit)[0] is current
    assert read(exact_limit - 1) == (None, "corpus_limit")
    with pytest.raises(GraphCorpusTooLarge):
        GraphRepository(session).load_corpus(max_bytes=exact_limit)
