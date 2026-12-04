# I casi coprono la visibilità di snapshot, fatti e ontologie nella vista a grafo,
# compresa la verifica del proprietario del documento selezionato.

"""Pure RDF and isolated in-memory query tests: never use the application DB."""

import json
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import UUID, uuid4

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from rdflib import RDF, RDFS, Graph, Literal, URIRef
from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    Uuid,
    create_engine,
    event,
    text,
)

from app.api import knowledge_graph as api
from app.config import get_settings
from app.dependencies.auth import require_user
from app.dependencies.database import get_engine
from app.knowledge_graph import visualization as view
from app.knowledge_graph.checkpoints import EXTRACTION_FORMAT
from app.knowledge_graph.domain_ontology import DomainVocabulary
from app.knowledge_graph.rdf import (
    KG,
    ONTOLOGY_VERSION,
    Entity,
    Evidence,
    Fact,
    Predicate,
    build_document_graph,
)
from app.knowledge_graph.repository import GraphScopeUnavailable
from app.models.document import DocumentSourceSpan
from app.models.graph_visualization import GraphDocument
from app.models.ontology import OntologySchema


@pytest.fixture
def store():
    # Deliberately omit document content and page text: projections must not read them.
    metadata = MetaData()
    definitions = {
        "collections": [
            Column("id", Uuid, primary_key=True),
            Column("active_ontology_id", Uuid),
        ],
        "collection_ontologies": [
            Column("id", Uuid, primary_key=True),
            Column("collection_id", Uuid),
            Column("version", Integer),
            Column("status", String),
            Column("schema_json", JSON),
        ],
        "documents": [
            Column("id", Uuid, primary_key=True),
            Column("collection_id", Uuid),
            Column("name", String),
        ],
        "document_knowledge_graphs": [
            Column("document_id", Uuid, primary_key=True),
            Column("ontology_version", String),
            Column("asserted_turtle", String),
        ],
        "document_graph_index_attempts": [
            Column("document_id", Uuid, primary_key=True),
            Column("ontology_version", String),
            Column("status", String),
            Column("started_at", DateTime(timezone=True)),
        ],
        "document_graph_work": [
            Column("document_id", Uuid, primary_key=True),
            Column("ontology_version", String),
            Column("extraction_format", Integer),
        ],
        "document_pages": [
            Column("id", Uuid, primary_key=True),
            Column("document_id", Uuid),
            Column("page_number", Integer),
        ],
    }
    tables = {
        name: Table(name, metadata, *columns) for name, columns in definitions.items()
    }
    engine = create_engine("sqlite://")
    raw = engine.raw_connection()
    raw.create_function(
        "octet_length",
        1,
        lambda value: len(value.encode()) if value is not None else None,
    )
    raw.create_function("strpos", 2, lambda value, quote: value.find(quote) + 1)
    raw.close()
    metadata.create_all(engine)
    with engine.connect() as connection:
        collection = uuid4()
        connection.execute(tables["collections"].insert().values(id=collection))
        yield SimpleNamespace(
            connection=connection, tables=tables, collection=collection
        )
    engine.dispose()


def insert(store, table, **values):
    store.connection.execute(store.tables[table].insert().values(**values))


def evidence(document, quote="A brake is part of a bicycle.", page=1):
    return Evidence(
        document,
        uuid4(),
        DocumentSourceSpan(
            page_id=uuid4(),
            page_number=page,
            start_offset=0,
            end_offset=len(quote),
            text=quote,
        ),
    )


def add_document(
    store,
    name="A",
    *,
    document=None,
    graph=None,
    version=ONTOLOGY_VERSION,
    sources=(),
    collection=None,
):
    document = document or uuid4()
    insert(
        store,
        "documents",
        id=document,
        collection_id=collection or store.collection,
        name=name,
    )
    if graph is not None:
        insert(
            store,
            "document_knowledge_graphs",
            document_id=document,
            ontology_version=version,
            asserted_turtle=graph.serialize(format="turtle")
            if isinstance(graph, Graph)
            else graph,
        )
    for source in sources:
        insert(
            store,
            "document_pages",
            id=source.span.page_id,
            document_id=document,
            page_number=source.span.page_number,
        )
    return document


def add_fact_document(
    store, name="A", *, document=None, version=ONTOLOGY_VERSION, collection=None
):
    document = document or uuid4()
    source = evidence(document)
    fact = Fact(Entity("Brake"), Predicate.PART_OF, Entity("Bicycle"))
    graph = build_document_graph(document, [(fact, source)])
    add_document(
        store,
        name,
        document=document,
        graph=graph,
        version=version,
        sources=[source],
        collection=collection,
    )
    return document, fact, source, graph


def read(store, document=None, budget=view.MAX_BYTES):
    return view._read_visualization(
        store.connection,
        SimpleNamespace(graph_retrieval_max_bytes=budget),
        store.collection,
        document,
    )


def schema():
    return OntologySchema.model_validate(
        {
            "domain_name": "Mechanics",
            "classes": [
                {"id": "Vehicle", "label": "Veicolo", "description": "A vehicle"},
                {
                    "id": "Bicycle",
                    "label": "Bicicletta",
                    "parent_id": "Vehicle",
                    "description": "A bicycle",
                },
            ],
            "relations": [
                {
                    "id": "powers",
                    "label": "Alimenta",
                    "description": "Provides power",
                    "domain": "Vehicle",
                    "range": "Bicycle",
                }
            ],
        }
    )


def approve(store, *, status="approved", schema_json=None):
    identifier = uuid4()
    insert(
        store,
        "collection_ontologies",
        id=identifier,
        collection_id=store.collection,
        version=7,
        status=status,
        schema_json=schema_json or schema().model_dump(mode="json"),
    )
    store.connection.execute(
        store.tables["collections"].update().values(active_ontology_id=identifier)
    )
    return identifier


def test_empty_collection_and_unknown_scope(store):
    result = read(store)
    assert result.ontology_version == ONTOLOGY_VERSION
    assert result.ontology_id is result.ontology_number is None
    assert (
        result.nodes
        == result.edges
        == result.ontology_nodes
        == result.ontology_edges
        == []
    )
    assert result.total_documents == 0
    with pytest.raises(GraphScopeUnavailable, match="collection_not_found"):
        view._read_visualization(store.connection, SimpleNamespace(), uuid4(), None)


def test_selected_document_ownership_and_no_foreign_or_independent_facts(store):
    own, _, _, _ = add_fact_document(store)
    foreign, _, _, _ = add_fact_document(store, collection=uuid4())
    independent = uuid4()
    insert(store, "documents", id=independent, collection_id=None, name="Independent")
    for document in [foreign, independent, uuid4()]:
        with pytest.raises(GraphScopeUnavailable, match="document_not_found"):
            read(store, document)
    result = read(store)
    assert [doc.id for doc in result.documents] == [own]
    assert all(item.document_ids == [own] for item in [*result.nodes, *result.edges])


def test_only_approved_current_version_and_ontology_filter_is_stable(store):
    active = approve(store)
    current, _, _, _ = add_fact_document(store, version=str(active))
    stale, _, _, _ = add_fact_document(store, "B", version="old")
    result = read(store, current)
    assert result.ontology_id == active and result.ontology_number == 7
    assert result.ontology_version == str(active)
    assert len(result.edges) == 1
    stale_result = read(store, stale)
    assert stale_result.edges == []
    assert stale_result.documents[1].status == "stale"
    assert stale_result.ontology_nodes == result.ontology_nodes
    assert stale_result.ontology_edges == result.ontology_edges


def test_draft_active_pointer_is_not_an_approved_ontology(store):
    approve(store, status="draft")
    with pytest.raises(GraphScopeUnavailable, match="graph_incompatible"):
        read(store)


@pytest.mark.parametrize(
    "attempt,age,work_format,snapshot,expected,available",
    [
        (None, 0, None, "1", "ready", True),
        (None, 0, None, "old", "stale", False),
        (None, 0, None, None, "not_indexed", False),
        ("failed", 0, None, "1", "failed", True),
        ("indexing", 1, None, "1", "indexing", True),
        ("indexing", 12, None, "1", "indexing", True),
        ("indexing", 13, None, "1", "stale", True),
        ("failed", 0, EXTRACTION_FORMAT - 1, "1", "queued", True),
    ],
)
def test_status_retains_snapshot_independently_of_replacement(
    attempt, age, work_format, snapshot, expected, available
):
    now = datetime.now(UTC)
    row = SimpleNamespace(
        id=uuid4(),
        name="Doc",
        snapshot_version=snapshot,
        attempt_version="1" if attempt else None,
        attempt_status=attempt,
        started_at=now - timedelta(minutes=age),
        work_version="1" if work_format is not None else None,
        extraction_format=work_format,
    )
    result = view._status(row, "1", now)
    assert (result.status, result.snapshot_available) == (expected, available)
    row.attempt_version = row.work_version = "old"
    assert view._status(row, "1", now).status == (
        "ready" if available else "stale" if snapshot else "not_indexed"
    )


def test_retained_snapshot_with_failed_attempt_still_contributes(store):
    document, _, _, _ = add_fact_document(store)
    insert(
        store,
        "document_graph_index_attempts",
        document_id=document,
        ontology_version="1",
        status="failed",
        started_at=datetime.now(UTC),
    )
    result = read(store)
    assert result.documents[0].status == "failed"
    assert result.documents[0].snapshot_available and len(result.edges) == 1


def test_document_catalog_limit_and_explicit_outside_window(store):
    documents = [add_document(store, f"{index:03}") for index in range(202)]
    last, _, _, _ = add_fact_document(store, "999")
    result = read(store)
    assert len(result.documents) == 200 and result.total_documents == 203
    assert result.documents_truncated and result.edges == []
    selected = read(store, last)
    assert len(selected.documents) == 200 and selected.documents[-1].id == last
    assert selected.documents[-2].id == documents[198]
    assert len(selected.edges) == 1


def test_corrupt_and_oversized_documents_do_not_discard_siblings_or_load_large_rdf(
    store,
):
    invalid = add_document(store, "A", graph="not valid turtle [")
    large = add_document(store, "B", graph="#" + "x" * 15000)
    valid, _, _, _ = add_fact_document(store, "C")
    reads = []

    def record(_connection, _cursor, statement, parameters, _context, _many):
        if statement.startswith("SELECT document_knowledge_graphs.asserted_turtle"):
            reads.append(parameters[0])

    event.listen(store.connection, "before_cursor_execute", record)
    result = read(store, budget=10000)
    assert [(doc.id, doc.status) for doc in result.documents] == [
        (invalid, "invalid"),
        (large, "too_large"),
        (valid, "ready"),
    ]
    assert result.truncated and len(result.edges) == 1
    assert large.hex not in reads and valid.hex in reads
    assert all("not valid turtle" not in warning for warning in result.warnings)


def test_cumulative_budget_preserves_status_and_selected_gets_full_budget(store):
    first, _, _, graph = add_fact_document(store, "A")
    second, _, _, _ = add_fact_document(store, "B")
    budget = len(graph.serialize(format="turtle").encode()) + 10
    result = read(store, budget=budget)
    assert result.edges[0].document_ids == [first]
    assert all(
        doc.status == "ready" and doc.snapshot_available for doc in result.documents
    )
    assert f"snapshot_budget_exhausted:{second}" in result.warnings
    assert result.truncated
    selected = read(store, second, budget)
    assert selected.edges[0].document_ids == [second]
    assert not selected.truncated


def test_global_four_mib_cap_honors_smaller_setting(store):
    document = add_document(store, graph="#" + "x" * (view.MAX_BYTES + 1))
    result = read(store, budget=view.MAX_BYTES * 2)
    assert result.documents[0].status == "too_large"
    assert f"snapshot_too_large:{document}" in result.warnings


def test_shared_triple_merges_provenance_but_nodes_have_no_invented_entity_quotes(
    store,
):
    first, fact, _, _ = add_fact_document(store, "A")
    second, _, _, _ = add_fact_document(store, "B")
    result = read(store)
    assert len(result.edges) == 1
    edge = result.edges[0]
    assert edge.document_ids == sorted([first, second])
    assert {source.document_id for source in edge.evidence} == {first, second}
    expected = sha256(
        json.dumps(
            [str(fact.subject.uri), str(KG.partOf), str(fact.object.uri)]
        ).encode()
    ).hexdigest()
    assert edge.id == expected
    assert all(
        node.evidence == [] and node.document_ids == sorted([first, second])
        for node in result.nodes
    )
    filtered = read(store, second)
    assert filtered.edges[0].document_ids == [second]
    assert [item.document_id for item in filtered.edges[0].evidence] == [second]


def test_isolated_nodes_keep_own_evidence_and_plain_text_labels(store):
    document = uuid4()
    entity = Entity("<b>Brake</b>", description="<script>alert(1)</script>")
    source = evidence(document, "<b>Brake</b> exists.")
    graph = build_document_graph(document, [], mentions=[(entity, source)])
    add_document(store, document=document, graph=graph, sources=[source])
    result = read(store)
    assert result.edges == [] and len(result.nodes) == 1
    node = result.nodes[0]
    assert node.label == entity.name and node.description == entity.description
    assert node.evidence[0].quote == source.span.text


@pytest.mark.parametrize(
    "corruption",
    [
        "foreign_document",
        "foreign_page",
        "bad_page_number",
        "blank_quote",
        "long_quote",
        "uri_quote",
    ],
)
def test_evidence_requires_exact_document_stored_page_positive_number_and_quote(
    store, corruption
):
    document = uuid4()
    source = evidence(document)
    entity = Entity("Isolated")
    graph = build_document_graph(document, [], mentions=[(entity, source)])
    if corruption == "foreign_document":
        graph.add((source.uri, KG.sourceDocument, KG[f"document/{uuid4()}"]))
    elif corruption == "foreign_page":
        insert(
            store,
            "document_pages",
            id=source.span.page_id,
            document_id=uuid4(),
            page_number=1,
        )
    elif corruption == "bad_page_number":
        graph.set((source.page_uri, KG.pageNumber, Literal(99)))
    elif corruption in {"blank_quote", "long_quote", "uri_quote"}:
        value = (
            URIRef("https://example.com")
            if corruption == "uri_quote"
            else Literal(" " if corruption == "blank_quote" else "x" * 2001)
        )
        graph.set((source.uri, KG.quote, value))
    add_document(
        store,
        document=document,
        graph=graph,
        sources=[] if corruption == "foreign_page" else [source],
    )
    assert read(store).nodes == []


def test_evidence_sort_dedup_and_cap_is_deterministic(store):
    document = UUID(int=5)
    entity = Entity("Single")
    sources = [evidence(document, f"Excerpt {i}", page=i) for i in [5, 3, 2, 4, 1]]
    graph = build_document_graph(
        document, [], mentions=[(entity, item) for item in sources]
    )
    add_document(store, document=document, graph=graph, sources=sources)
    assert [item.page_number for item in read(store).nodes[0].evidence] == [1, 2, 3]


def test_nonpositive_stored_physical_page_is_never_evidence(store):
    document = uuid4()
    source = evidence(document)
    graph = build_document_graph(document, [], mentions=[(Entity("Single"), source)])
    add_document(store, document=document, graph=graph)
    insert(
        store,
        "document_pages",
        id=source.span.page_id,
        document_id=document,
        page_number=0,
    )
    assert read(store).nodes == []


def test_page_membership_queries_are_bounded_batches(store):
    document = uuid4()
    sources = [evidence(document, page=i + 1) for i in range(501)]
    graph = build_document_graph(
        document, [], mentions=[(Entity("Single"), item) for item in sources]
    )
    add_document(store, document=document, graph=graph, sources=sources)
    sizes = []

    def record(_connection, _cursor, statement, parameters, _context, _many):
        if statement.startswith("SELECT document_pages.id"):
            sizes.append(len(parameters) - 2)

    event.listen(store.connection, "before_cursor_execute", record)
    result = read(store)
    assert len(result.nodes) == 1
    assert sizes == [500, 1]


def test_corrupt_approved_schema_keeps_metadata_and_warns(store):
    active = approve(store, schema_json={"classes": []})
    result = read(store)
    assert result.ontology_id == active and result.ontology_number == 7
    assert result.ontology_nodes == result.ontology_edges == []
    assert result.warnings == ["invalid_approved_ontology"]


def test_exact_namespace_and_asserted_reification_are_required(store):
    _document, fact, _source, graph = add_fact_document(store)
    # Schema/inferred edges have no assertion statement and must never appear.
    graph.add((fact.object.uri, KG.uses, fact.subject.uri))
    graph.add((KG.Entity, RDFS.subClassOf, KG.Concept))
    graph.set(
        (fact.uri, RDF.predicate, URIRef(f"{KG}collection/{uuid4()}/ontology#partOf"))
    )
    store.connection.execute(
        store.tables["document_knowledge_graphs"]
        .update()
        .values(asserted_turtle=graph.serialize(format="turtle"))
    )
    assert read(store).edges == []
    # Foreign URI with the right tail is not a supported instance namespace.
    foreign = URIRef("https://foreign.example/entity/" + "a" * 64)
    for predicate, target in list(graph.predicate_objects(fact.subject.uri)):
        graph.add((foreign, predicate, target))
    graph.set((fact.uri, RDF.subject, foreign))
    graph.set((fact.uri, RDF.predicate, KG.partOf))
    graph.add((foreign, KG.partOf, fact.object.uri))
    store.connection.execute(
        store.tables["document_knowledge_graphs"]
        .update()
        .values(asserted_turtle=graph.serialize(format="turtle"))
    )
    assert read(store).nodes == []


def test_ontology_labels_descriptions_hierarchy_and_declarations_have_no_provenance(
    store,
):
    active = approve(store)
    result = read(store)
    vocabulary = DomainVocabulary(schema(), store.collection)
    nodes = {item.id: item for item in result.ontology_nodes}
    assert nodes[str(vocabulary.class_uri("Bicycle"))].label == "Bicicletta"
    assert nodes[str(vocabulary.class_uri("Bicycle"))].description == "A bicycle"
    assert str(KG.Entity) in nodes
    child = next(
        edge
        for edge in result.ontology_edges
        if edge.source == str(vocabulary.class_uri("Bicycle"))
    )
    assert (
        child.target == str(vocabulary.class_uri("Vehicle"))
        and child.kind == "subclass"
    )
    declared = next(
        edge for edge in result.ontology_edges if edge.kind == "schema_relation"
    )
    assert (declared.label, declared.description) == ("Alimenta", "Provides power")
    assert declared.source == str(
        vocabulary.class_uri("Vehicle")
    ) and declared.target == str(vocabulary.class_uri("Bicycle"))
    assert all(
        not item.evidence and not item.document_ids
        for item in [*result.ontology_nodes, *result.ontology_edges]
    )
    assert result.nodes == result.edges == [] and result.ontology_version == str(active)


def test_ontology_view_returns_only_verified_proposal_quotes_across_document_filters(
    store,
):
    store.connection.execute(text("ALTER TABLE document_pages ADD COLUMN text TEXT"))
    document = add_document(store, name="Manuale")
    filtered_document = add_document(store, name="Altro PDF")
    outside = add_document(store, collection=uuid4())
    quote = "A motor supplies power to a bicycle."

    def add_page(document_id):
        page = uuid4()
        store.connection.execute(
            text(
                "INSERT INTO document_pages (id, document_id, page_number, text) "
                "VALUES (:page, :doc, 4, :text)"
            ),
            {"page": page.hex, "doc": document_id.hex, "text": quote},
        )
        return str(page)

    page, outside_page = add_page(document), add_page(outside)
    data = schema().model_dump(mode="json")
    source = {"document_id": str(document), "page_id": page, "quote": quote}
    data["relations"][0]["evidence"] = [
        source,
        source,
        {**source, "quote": "Changed text"},
        {**source, "document_id": str(filtered_document)},
        {**source, "document_id": str(outside), "page_id": outside_page},
    ]
    data["classes"][1]["evidence"] = [source]
    approve(store, schema_json=data)
    result = read(store, filtered_document)
    relation = next(
        edge for edge in result.ontology_edges if edge.kind == "schema_relation"
    )
    assert relation.document_ids == [document]
    assert [item.model_dump() for item in relation.evidence] == [
        {
            "document_id": document,
            "document_name": "Manuale",
            "page_number": 4,
            "quote": quote,
        }
    ]
    bicycle = next(node for node in result.ontology_nodes if node.label == "Bicicletta")
    assert bicycle.evidence == relation.evidence
    assert all(
        not edge.evidence for edge in result.ontology_edges if edge.kind == "subclass"
    )


def test_approved_domain_assertions_use_schema_labels_and_exact_current_namespace(
    store,
):
    active = approve(store)
    vocabulary = DomainVocabulary(schema(), store.collection)
    document = uuid4()
    source = evidence(document)
    fact = Fact(
        Entity("Motor", "Vehicle", collection_id=store.collection),
        "powers",
        Entity("Bike", "Bicycle", collection_id=store.collection),
    )
    graph = build_document_graph(document, [(fact, source)], vocabulary=vocabulary)
    add_document(
        store, document=document, graph=graph, version=str(active), sources=[source]
    )
    result = read(store)
    assert result.edges[0].label == "Alimenta"
    assert result.edges[0].description == "Provides power"
    assert result.edges[0].kind == "relation" and result.edges[0].evidence
    assert all(node.kind == "entity" for node in result.nodes)


def test_caps_admit_endpoints_together_with_stable_order_and_keep_isolated(store):
    document = uuid4()
    source = evidence(document)
    entities = [Entity(f"E{i}") for i in range(220)]
    facts = [
        (Fact(entities[i], Predicate.RELATED_TO, entities[(i + offset) % 220]), source)
        for offset in [1, 2]
        for i in range(220)
    ]
    graph = build_document_graph(
        document, facts, mentions=[(Entity("Isolated"), source)]
    )
    add_document(store, document=document, graph=graph, sources=[source])
    first, second = read(store), read(store)
    assert first == second and first.truncated
    assert len(first.nodes) == 200 and len(first.edges) == 300
    identifiers = {node.id for node in first.nodes}
    assert all(
        edge.source in identifiers and edge.target in identifiers
        for edge in first.edges
    )
    assert [node.id for node in first.nodes] == sorted(identifiers)
    assert [edge.id for edge in first.edges] == sorted(edge.id for edge in first.edges)


def test_shared_malformed_long_literals_do_not_multiply_response(store):
    document = uuid4()
    source = evidence(document, "x" * 2001)
    entities = [Entity("x" * 400 + str(i), description="d" * 4000) for i in range(10)]
    graph = build_document_graph(
        document, [], mentions=[(entity, source) for entity in entities]
    )
    add_document(store, document=document, graph=graph, sources=[source])
    assert read(store).nodes == []
    metadata = view._assertions(
        graph,
        GraphDocument(
            id=document, name="Test", status="ready", snapshot_available=True
        ),
        {source.page_uri: 1},
        None,
    )[0]
    assert metadata == {}
    assert view._text(graph, entities[0].uri, RDFS.label) == "x" * 200
    assert len(view._text(graph, entities[0].uri, RDFS.comment)) == 2000


def test_connection_local_readonly_repeatable_read_precedes_any_select(monkeypatch):
    events = []
    engine, connection = MagicMock(), MagicMock()
    engine.connect.return_value.__enter__.return_value = connection
    connection.execution_options.side_effect = lambda **options: (
        events.append(("options", options)) or connection
    )
    connection.begin.side_effect = lambda: events.append(("begin", None)) or MagicMock()
    expected = object()

    def load(*args):
        events.append(("select", None))
        assert args[0] is connection
        return expected

    monkeypatch.setattr(view, "_read_visualization", load)
    assert (
        view.get_collection_visualization(engine, SimpleNamespace(), uuid4())
        is expected
    )
    assert events == [
        (
            "options",
            {"isolation_level": "REPEATABLE READ", "postgresql_readonly": True},
        ),
        ("begin", None),
        ("select", None),
    ]
    engine.execution_options.assert_not_called()
    connection.commit.assert_not_called()


def test_api_auth_operation_and_exact_required_contract(monkeypatch, store):
    app = FastAPI()
    app.include_router(
        api.router, prefix="/knowledge-graph", dependencies=[Depends(require_user)]
    )
    settings = SimpleNamespace(
        auth_username="admin", auth_session_secret=SecretStr("test")
    )
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_engine] = lambda: "injected_engine"
    client = TestClient(app)
    path = f"/knowledge-graph/collections/{store.collection}/visualization"
    assert client.get(path).status_code == 401
    app.dependency_overrides[require_user] = lambda: "admin"
    calls = []
    response_model = read(store)

    def load(*args):
        calls.append(args)
        return response_model

    monkeypatch.setattr(api, "get_collection_visualization", load)
    selected = uuid4()
    response = client.get(path, params={"document_id": str(selected)})
    assert response.status_code == 200
    assert calls == [("injected_engine", settings, store.collection, selected)]
    operation = app.openapi()["paths"][
        "/knowledge-graph/collections/{collection_id}/visualization"
    ]["get"]
    assert operation["operationId"] == "get_collection_graph_visualization"
    expected = {
        "collection_id",
        "ontology_id",
        "ontology_number",
        "ontology_version",
        "documents",
        "total_documents",
        "documents_truncated",
        "nodes",
        "edges",
        "ontology_nodes",
        "ontology_edges",
        "truncated",
        "warnings",
    }
    assert set(response.json()) == expected
    assert (
        set(
            app.openapi()["components"]["schemas"]["CollectionGraphVisualization"][
                "required"
            ]
        )
        == expected
    )
    assert client.get(path, params={"document_id": "bad-uuid"}).status_code == 422


@pytest.mark.parametrize(
    "code,status,detail",
    [
        ("collection_not_found", 404, "Collection not found"),
        ("document_not_found", 404, "Document not found"),
        ("graph_incompatible", 409, "Collection ontology is unavailable"),
    ],
)
def test_visualization_api_translates_scope_errors(monkeypatch, code, status, detail):
    app = FastAPI()
    app.include_router(api.router)
    app.dependency_overrides[get_engine] = lambda: None
    app.dependency_overrides[get_settings] = lambda: None

    def unavailable(*args):
        raise GraphScopeUnavailable(code)

    monkeypatch.setattr(api, "get_collection_visualization", unavailable)
    with TestClient(app) as client:
        response = client.get(f"/collections/{uuid4()}/visualization")
    assert response.status_code == status
    assert response.json() == {"detail": detail}
