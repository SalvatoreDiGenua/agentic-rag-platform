# La fixture dimostrativa genera grafo e ontologia con riferimenti agli stessi documenti
# importati dal dump.
"""Compile the hand-authored AI Act fixture for the demo restore script."""

import json
from collections import defaultdict
from pathlib import Path
from uuid import UUID, uuid4

from app.knowledge_graph.domain_ontology import DomainVocabulary, compile_ontology
from app.knowledge_graph.rdf import Entity, Evidence, Fact, build_document_graph
from app.models.document import DocumentSourceSpan
from app.models.ontology import OntologySchema


def graph_seed_sql(seed: Path) -> bytes:
    fixture = json.loads(seed.read_text(encoding="utf-8"))
    # This is the source identifier inside the frozen archive, not the imported UUID.
    archive_collection_id = UUID(fixture["archive_collection_id"])
    collection_id, ontology_id = uuid4(), uuid4()
    ids = {archive_collection_id: collection_id}
    schema_payload = {
        "domain_name": fixture["domain_name"],
        "domain_description": fixture["domain_description"],
        "classes": [{"id": key, "label": label} for key, label in fixture["classes"]],
        "relations": [
            {"id": key, "label": label, "domain": domain, "range": range_}
            for key, label, domain, range_ in fixture["relations"]
        ],
    }
    entities = {
        key: Entity(
            name,
            kind,
            aliases=tuple(extra[0]) if extra else (),
            collection_id=collection_id,
        )
        for key, (kind, name, *extra) in fixture["entities"].items()
    }
    # Usa la stessa mappa di ID per le evidenze RDF e per le righe importate in PostgreSQL.
    statements = defaultdict(list)
    class_evidence = {}
    relation_evidence = {}
    for source, subject, predicate, object_ in fixture["facts"]:
        old_ids = [UUID(source[key]) for key in ("document_id", "page_id", "chunk_id")]
        for old_id in old_ids:
            if old_id not in ids:
                ids[old_id] = uuid4()
        document_id, page_id, chunk_id = (ids[old_id] for old_id in old_ids)
        span = DocumentSourceSpan(
            page_id=page_id,
            **{
                key: source[key]
                for key in ("page_number", "start_offset", "end_offset", "text")
            },
        )
        fact = Fact(entities[subject], predicate, entities[object_])
        evidence = Evidence(document_id, chunk_id, span)
        statements[document_id].append((fact, evidence))
        quote = {"document_id": document_id, "page_id": page_id, "quote": span.text}
        class_evidence.setdefault(fact.subject.kind, quote)
        class_evidence.setdefault(fact.object.kind, quote)
        relation_evidence.setdefault(predicate, quote)

    for item in schema_payload["classes"]:
        item["evidence"] = [class_evidence[item["id"]]]
    for item in schema_payload["relations"]:
        item["evidence"] = [relation_evidence[item["id"]]]
    schema = OntologySchema.model_validate(schema_payload)
    vocabulary = DomainVocabulary(schema, collection_id)
    snapshots = []
    for document_id, facts in statements.items():
        graph = build_document_graph(
            document_id,
            facts,
            vocabulary=vocabulary,
            mentions=[
                (entity, evidence)
                for fact, evidence in facts
                for entity in (fact.subject, fact.object)
            ],
        )
        snapshots.append({"document_id": document_id, "turtle": graph.serialize()})

    # ASCII-safe transport for RDF literals extracted from multilingual PDFs.
    payload = json.dumps(
        {
            "ids": [{"old_id": old, "new_id": new} for old, new in ids.items()],
            "ontology": {
                "id": ontology_id,
                "collection_id": collection_id,
                "schema_json": schema.model_dump(mode="json"),
                "turtle": compile_ontology(schema, collection_id),
            },
            "snapshots": snapshots,
        },
        default=str,
        ensure_ascii=True,
    )
    return (
        "\nINSERT INTO pg_temp.demo_graph_fixture VALUES ("
        f"convert_from(decode('{payload.encode().hex()}', 'hex'), 'UTF8')::jsonb);\n"
    ).encode()
