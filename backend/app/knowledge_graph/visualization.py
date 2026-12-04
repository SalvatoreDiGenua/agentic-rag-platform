# La vista del grafo applica limiti di dimensione e controlla la provenienza delle
# citazioni prima di esporle.

"""Bounded persisted assertions; no inference, indexing or provider calls."""

import json
import re
from datetime import UTC, datetime
from hashlib import sha256
from itertools import batched
from uuid import UUID

from rdflib import RDF, RDFS, Graph, Literal, URIRef
from sqlalchemy import Connection, Engine, Text, Uuid, column, func, select, values

from ..config import Settings
from ..database.collection import CollectionModel, CollectionOntologyModel
from ..database.document import DocumentModel, DocumentPageModel
from ..database.graph_checkpoint import DocumentGraphWorkModel as Work
from ..database.knowledge_graph import DocumentKnowledgeGraphModel as Snapshot
from ..database.knowledge_graph import GraphIndexAttemptModel as Attempt
from ..models.graph_visualization import (
    CollectionGraphVisualization,
    GraphDocument,
    GraphEdge,
    GraphEvidence,
    GraphNode,
)
from ..models.ontology import OntologyEvidence, OntologySchema
from .domain_ontology import DomainVocabulary
from .index_status import resolve_index_status
from .rdf import KG, ONTOLOGY_VERSION, Predicate
from .repository import GraphScopeUnavailable, select_approved_ontology

MAX_DOCUMENTS = 200
MAX_BYTES = 4 * 1024 * 1024
MAX_NODES = 200
MAX_EDGES = 300
PAGE_BATCH = 500
ENTITY_URI = re.compile(re.escape(str(KG)) + r"entity/[0-9a-f]{64}\Z")


def edge_id(source: str, predicate: str, target: str) -> str:
    return sha256(json.dumps([source, predicate, target]).encode()).hexdigest()


def _text(graph: Graph, subject, predicate, fallback: str = "") -> str:
    value = next(
        iter(
            sorted(
                str(v)
                for v in graph.objects(subject, predicate)
                if isinstance(v, Literal)
            )
        ),
        fallback,
    )
    return value[: 200 if predicate == RDFS.label else 2000]


def _evidence_order(item: GraphEvidence):
    return str(item.document_id), item.page_number, item.quote


def _merge_evidence(first, second):
    unique = {_evidence_order(item): item for item in [*first, *second]}
    return [unique[key] for key in sorted(unique)[:3]]


def _status(row, version: str, now: datetime) -> GraphDocument:
    status, available = resolve_index_status(
        version,
        row.snapshot_version or None,
        now=now,
        attempt_version=row.attempt_version,
        attempt_status=row.attempt_status,
        started_at=row.started_at,
        work_version=row.work_version,
        extraction_format=row.extraction_format,
    )
    return GraphDocument(
        id=row.id, name=row.name, status=status, snapshot_available=available
    )


def _catalog(connection: Connection, collection_id: UUID, document_id: UUID | None):
    columns = (
        DocumentModel.id,
        DocumentModel.name,
        Snapshot.ontology_version.label("snapshot_version"),
        func.octet_length(Snapshot.asserted_turtle).label("size"),
        Attempt.ontology_version.label("attempt_version"),
        Attempt.status.label("attempt_status"),
        Attempt.started_at,
        Work.ontology_version.label("work_version"),
        Work.extraction_format,
    )
    query = (
        select(*columns)
        .outerjoin(Snapshot, Snapshot.document_id == DocumentModel.id)
        .outerjoin(Attempt, Attempt.document_id == DocumentModel.id)
        .outerjoin(Work, Work.document_id == DocumentModel.id)
        .where(DocumentModel.collection_id == collection_id)
    )
    total = connection.scalar(
        select(func.count())
        .select_from(DocumentModel)
        .where(DocumentModel.collection_id == collection_id)
    )
    rows = list(
        connection.execute(
            query.order_by(DocumentModel.name, DocumentModel.id).limit(MAX_DOCUMENTS)
        )
    )
    if document_id is not None and all(row.id != document_id for row in rows):
        selected = connection.execute(
            query.where(DocumentModel.id == document_id)
        ).first()
        if selected is None:
            raise GraphScopeUnavailable("document_not_found")
        rows = sorted(
            [*rows[: MAX_DOCUMENTS - 1], selected], key=lambda row: (row.name, row.id)
        )
    return rows, total


def _validated_pages(connection: Connection, graph: Graph, document_id: UUID):
    ids = set()
    for page in graph.objects(None, KG.sourcePage):
        if not isinstance(page, URIRef) or not str(page).startswith(str(KG) + "page/"):
            continue
        try:
            ids.add(UUID(str(page)[len(str(KG) + "page/") :]))
        except ValueError:
            continue
    ordered = sorted(ids)
    pages = {}
    for start in range(0, len(ordered), PAGE_BATCH):
        rows = connection.execute(
            select(DocumentPageModel.id, DocumentPageModel.page_number).where(
                DocumentPageModel.document_id == document_id,
                DocumentPageModel.id.in_(ordered[start : start + PAGE_BATCH]),
                DocumentPageModel.page_number > 0,
            )
        )
        pages.update((KG[f"page/{row.id}"], row.page_number) for row in rows)
    return pages


def _direct_evidence(graph: Graph, subject, document: GraphDocument, pages):
    result = []
    document_uri = KG[f"document/{document.id}"]
    for source in graph.objects(subject, KG.hasEvidence):
        if set(graph.objects(source, KG.sourceDocument)) != {document_uri}:
            continue
        for page in graph.objects(source, KG.sourcePage):
            number = pages.get(page)
            if number is None or (document_uri, KG.hasPage, page) not in graph:
                continue
            if Literal(number) not in graph.objects(page, KG.pageNumber):
                continue
            for quote in graph.objects(source, KG.quote):
                if (
                    isinstance(quote, Literal)
                    and str(quote).strip()
                    and len(str(quote)) <= 2000
                ):
                    result.append(
                        GraphEvidence(
                            document_id=document.id,
                            document_name=document.name,
                            page_number=number,
                            quote=str(quote),
                        )
                    )
    return _merge_evidence([], result)


def _proposal_sources(
    connection: Connection, collection_id: UUID, schema: OntologySchema
):
    references = {
        (source.document_id, source.page_id, source.quote)
        for item in [*schema.classes, *schema.relations]
        for source in item.evidence
    }
    verified = {}
    for batch in batched(sorted(references), PAGE_BATCH):
        cited = (
            values(
                column("document_id", Uuid),
                column("page_id", Uuid),
                column("quote", Text),
            )
            .data(list(batch))
            .cte("cited")
        )
        page = DocumentPageModel
        document = DocumentModel
        statement = (
            select(document.id, document.name, page.id, page.page_number, cited.c.quote)
            .select_from(cited)
            .join(
                page,
                (page.id == cited.c.page_id)
                & (page.document_id == cited.c.document_id),
            )
            .join(document, document.id == page.document_id)
            .where(
                document.collection_id == collection_id,
                page.page_number > 0,
                func.strpos(page.text, cited.c.quote) > 0,
            )
        )
        for document_id, name, page_id, number, quote in connection.execute(statement):
            verified[(document_id, page_id, quote)] = GraphEvidence(
                document_id=document_id,
                document_name=name,
                page_number=number,
                quote=quote,
            )
    return verified


def _ontology_view(connection: Connection, vocabulary: DomainVocabulary | None):
    if vocabulary is None:
        return [], []
    verified = _proposal_sources(
        connection, vocabulary.collection_id, vocabulary.schema
    )

    def sources_for(references: list[OntologyEvidence]) -> list[GraphEvidence]:
        return _merge_evidence(
            [],
            [
                verified[key]
                for source in references
                if (key := (source.document_id, source.page_id, source.quote))
                in verified
            ],
        )

    nodes = {
        str(KG.Entity): GraphNode(
            id=str(KG.Entity),
            label="Entity",
            description="",
            kind="class",
            class_ids=[],
            document_ids=[],
            evidence=[],
        )
    }
    edges = []
    for item in vocabulary.schema.classes:
        source = str(vocabulary.class_uri(item.id))
        target = str(vocabulary.class_uri(item.parent_id or "Entity"))
        evidence = sources_for(item.evidence)
        nodes[source] = GraphNode(
            id=source,
            label=item.label,
            description=item.description,
            kind="class",
            class_ids=[],
            document_ids=sorted({citation.document_id for citation in evidence}),
            evidence=evidence,
        )
        edges.append(
            GraphEdge(
                id=edge_id(source, str(RDFS.subClassOf), target),
                source=source,
                target=target,
                label="subClassOf",
                description="",
                kind="subclass",
                predicate=str(RDFS.subClassOf),
                document_ids=[],
                evidence=[],
            )
        )
    for item in vocabulary.schema.relations:
        source, target = (
            str(vocabulary.class_uri(item.domain)),
            str(vocabulary.class_uri(item.range)),
        )
        predicate = str(vocabulary.predicate_uri(item.id))
        evidence = sources_for(item.evidence)
        edges.append(
            GraphEdge(
                id=edge_id(source, predicate, target),
                source=source,
                target=target,
                label=item.label,
                description=item.description,
                kind="schema_relation",
                predicate=predicate,
                document_ids=sorted({citation.document_id for citation in evidence}),
                evidence=evidence,
            )
        )
    return sorted(nodes.values(), key=lambda item: item.id), sorted(
        edges, key=lambda item: item.id
    )


def _assertions(
    graph: Graph, document: GraphDocument, pages, vocabulary: DomainVocabulary | None
):
    classes = {KG.Entity, KG.Concept}
    predicates = {KG[str(predicate)] for predicate in Predicate}
    labels = {predicate: str(predicate).rsplit("/", 1)[-1] for predicate in predicates}
    descriptions = {predicate: "" for predicate in predicates}
    if vocabulary:
        classes.update(
            vocabulary.class_uri(item.id) for item in vocabulary.schema.classes
        )
        for item in vocabulary.schema.relations:
            predicate = vocabulary.predicate_uri(item.id)
            predicates.add(predicate)
            labels[predicate], descriptions[predicate] = item.label, item.description
    nodes = {}
    for subject in set(graph.subjects(RDF.type, None)):
        if not isinstance(subject, URIRef) or not ENTITY_URI.fullmatch(str(subject)):
            continue
        types = sorted(
            str(value) for value in graph.objects(subject, RDF.type) if value in classes
        )
        if not types:
            continue
        evidence = _direct_evidence(graph, subject, document, pages)
        nodes[str(subject)] = GraphNode(
            id=str(subject),
            label=_text(graph, subject, RDFS.label, str(subject)),
            description=_text(graph, subject, RDFS.comment),
            kind="concept" if str(KG.Concept) in types else "entity",
            class_ids=types,
            document_ids=[document.id] if evidence else [],
            evidence=evidence,
        )
    edges = {}
    for statement in graph.subjects(RDF.type, KG.Relation):
        sources = list(graph.objects(statement, RDF.subject))
        targets = list(graph.objects(statement, RDF.object))
        properties = list(graph.objects(statement, RDF.predicate))
        if len(sources) != 1 or len(targets) != 1 or len(properties) != 1:
            continue
        source, target, predicate = sources[0], targets[0], properties[0]
        if (
            str(source) not in nodes
            or str(target) not in nodes
            or predicate not in predicates
            or (source, predicate, target) not in graph
        ):
            continue
        evidence = _direct_evidence(graph, statement, document, pages)
        if not evidence:
            continue
        identity = edge_id(str(source), str(predicate), str(target))
        edges[identity] = GraphEdge(
            id=identity,
            source=str(source),
            target=str(target),
            label=labels[predicate],
            description=descriptions[predicate],
            kind="relation",
            predicate=str(predicate),
            document_ids=[document.id],
            evidence=_merge_evidence(
                edges[identity].evidence if identity in edges else [], evidence
            ),
        )
        for endpoint in (str(source), str(target)):
            nodes[endpoint].document_ids = [document.id]
    return {key: node for key, node in nodes.items() if node.document_ids}, edges


def _merge(items, incoming):
    for key, item in incoming.items():
        if key not in items:
            items[key] = item
            continue
        existing = items[key]
        existing.document_ids = sorted(set(existing.document_ids + item.document_ids))
        existing.evidence = _merge_evidence(existing.evidence, item.evidence)
        if isinstance(existing, GraphNode):
            existing.class_ids = sorted(set(existing.class_ids + item.class_ids))


def _bounded_graph(nodes, edges):
    admitted_nodes, admitted_edges = set(), []
    # Gli archi hanno priorità sui nodi isolati e sono ammessi con entrambi gli estremi.
    for edge in sorted(edges.values(), key=lambda item: item.id):
        endpoints = {edge.source, edge.target}
        if (
            len(admitted_edges) < MAX_EDGES
            and len(admitted_nodes | endpoints) <= MAX_NODES
        ):
            admitted_nodes.update(endpoints)
            admitted_edges.append(edge)
    for identity in sorted(nodes):
        if len(admitted_nodes) >= MAX_NODES:
            break
        admitted_nodes.add(identity)
    return (
        [nodes[identity] for identity in sorted(admitted_nodes)],
        admitted_edges,
        len(admitted_nodes) < len(nodes) or len(admitted_edges) < len(edges),
    )


def _read_visualization(
    connection: Connection,
    settings: Settings,
    collection_id: UUID,
    document_id: UUID | None,
):
    collection = connection.execute(
        select(CollectionModel.active_ontology_id).where(
            CollectionModel.id == collection_id
        )
    ).first()
    if collection is None:
        raise GraphScopeUnavailable("collection_not_found")
    ontology_id, ontology_number, vocabulary = None, None, None
    warnings = []
    if collection.active_ontology_id is not None:
        ontology = connection.execute(
            select_approved_ontology(
                collection_id, collection.active_ontology_id
            ).with_only_columns(
                CollectionOntologyModel.id,
                CollectionOntologyModel.version,
                CollectionOntologyModel.schema_json,
            )
        ).first()
        if ontology is None:
            raise GraphScopeUnavailable("graph_incompatible")
        ontology_id, ontology_number = ontology.id, ontology.version
        try:
            vocabulary = DomainVocabulary(
                OntologySchema.model_validate(ontology.schema_json), collection_id
            )
        except ValueError:
            warnings.append("invalid_approved_ontology")
    version = str(ontology_id) if ontology_id else ONTOLOGY_VERSION
    rows, total = _catalog(connection, collection_id, document_id)
    now = datetime.now(UTC)
    documents = [_status(row, version, now) for row in rows]
    nodes, edges = {}, {}
    budget = max(0, min(MAX_BYTES, settings.graph_retrieval_max_bytes))
    used, truncated = 0, False
    for row, document in zip(rows, documents, strict=True):
        if document_id is not None and document.id != document_id:
            continue
        if not document.snapshot_available:
            continue
        if row.size > budget:
            document.status, document.snapshot_available = "too_large", False
            warnings.append(f"snapshot_too_large:{document.id}")
            truncated = True
            continue
        if used + row.size > budget:
            warnings.append(f"snapshot_budget_exhausted:{document.id}")
            truncated = True
            continue
        turtle = connection.scalar(
            select(Snapshot.asserted_turtle)
            .join(DocumentModel, DocumentModel.id == Snapshot.document_id)
            .where(
                Snapshot.document_id == document.id,
                DocumentModel.collection_id == collection_id,
                Snapshot.ontology_version == version,
            )
        )
        used += row.size
        try:
            graph = Graph().parse(data=turtle, format="turtle")
        except Exception:  # noqa: BLE001 - malformed persisted RDF must not hide siblings.
            document.status, document.snapshot_available = "invalid", False
            warnings.append(f"invalid_snapshot:{document.id}")
            truncated = True
            continue
        pages = _validated_pages(connection, graph, document.id)
        doc_nodes, doc_edges = _assertions(graph, document, pages, vocabulary)
        _merge(nodes, doc_nodes)
        _merge(edges, doc_edges)
    observed_nodes, observed_edges, capped = _bounded_graph(nodes, edges)
    ontology_nodes, ontology_edges = _ontology_view(connection, vocabulary)
    if capped:
        warnings.append("graph_limit_reached")
    return CollectionGraphVisualization(
        collection_id=collection_id,
        ontology_id=ontology_id,
        ontology_number=ontology_number,
        ontology_version=version,
        documents=documents,
        total_documents=total,
        documents_truncated=total > len(documents),
        nodes=observed_nodes,
        edges=observed_edges,
        ontology_nodes=ontology_nodes,
        ontology_edges=ontology_edges,
        truncated=truncated or capped,
        warnings=warnings,
    )


def get_collection_visualization(
    engine: Engine,
    settings: Settings,
    collection_id: UUID,
    document_id: UUID | None = None,
) -> CollectionGraphVisualization:
    # Connection-local options precede autobegin and never alter the shared engine.
    with engine.connect() as connection:
        connection = connection.execution_options(
            isolation_level="REPEATABLE READ", postgresql_readonly=True
        )
        with connection.begin():
            return _read_visualization(connection, settings, collection_id, document_id)
