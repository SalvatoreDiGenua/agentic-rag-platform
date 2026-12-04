import os
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from langchain_core.runnables import RunnableLambda
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from tokenizers import Tokenizer
from tokenizers.models import WordLevel
from tokenizers.pre_tokenizers import WhitespaceSplit

from app.database import connection
from app.database.collection import CollectionModel
from app.dependencies import reranker
from app.knowledge_graph.extraction import KnowledgeExtractor
from app.models.document import (
    Document,
    DocumentChunk,
    DocumentPage,
    DocumentSourceSpan,
)
from app.models.ontology import OntologySchema
from app.repositories.document.postgres import PostgresDocumentRepository
from app.services import embedding
from benchmarks import docling_adoption, graph_build

DATABASE_URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    not DATABASE_URL, reason="isolated TEST_DATABASE_URL not set"
)


@pytest.fixture
def qualification_db():
    allowed = {
        f"postgresql+psycopg://usability_test:usability_local_test@{host}:55434/usability_ingestion_test"
        for host in ("127.0.0.1", "host.docker.internal")
    }
    assert DATABASE_URL in allowed
    engine = create_engine(DATABASE_URL)
    collections = []

    def create_collection(name):
        collection_id = uuid4()
        with Session(engine) as session:
            session.add(
                CollectionModel(id=collection_id, name=f"{name} {collection_id}")
            )
            session.commit()
        collections.append(collection_id)
        return collection_id

    try:
        yield engine, create_collection
    finally:
        with Session(engine) as session:
            for collection_id in collections:
                session.delete(session.get(CollectionModel, collection_id))
            session.commit()
        engine.dispose()


def test_smoke_scores_the_published_pdf_and_its_original_page(
    monkeypatch, qualification_db
):
    engine, create_collection = qualification_db
    monkeypatch.setattr(connection, "get_engine", lambda: engine)
    monkeypatch.setattr(docling_adoption, "_qualification_database", lambda _: engine)
    tokenizer = Tokenizer(WordLevel({"[UNK]": 0}, unk_token="[UNK]"))
    tokenizer.pre_tokenizer = WhitespaceSplit()
    monkeypatch.setattr(embedding, "get_embedding_tokenizer", lambda: tokenizer)
    vector = [1.0, *([0.0] * 767)]
    other = [0.0, 1.0, *([0.0] * 766)]
    monkeypatch.setattr(
        embedding,
        "get_embedding_service",
        lambda: SimpleNamespace(
            embed=lambda _: vector,
            embed_many=lambda texts: [
                vector if "Ken Thompson" in text else other for text in texts
            ],
        ),
    )
    monkeypatch.setattr(reranker, "get_reranker_service", lambda: None)
    manifest = Path(__file__).parents[2] / "benchmarks/rag_quality_smoke.json"
    collection_id = create_collection("RAG smoke")
    report = docling_adoption.qualify("pypdf", manifest, "test", [collection_id], 1)
    attempt = report["passes"][0]
    assert attempt["cases"][0]["status"] == "ready"
    assert attempt["cases"][0]["source_spans_valid"]
    assert attempt["canonical_evidence"][0]["anchorable"] == 1
    assert attempt["retrieval"]["collection_size"] == 1
    assert attempt["retrieval"]["summary"]["recall"] == {"value": 1.0, "n": 1}


def test_ontology_uses_frozen_samples_and_sources_for_both_policies(
    monkeypatch, qualification_db
):
    engine, create_collection = qualification_db
    dev_id, test_id = (
        create_collection("Ontology dev"),
        create_collection("Ontology test"),
    )
    dev_text = "Development excerpt. A team operates a research facility."
    test_text = "Held-out excerpt. A team operates a different research facility."

    def publish(collection_id, source):
        document = Document(
            name=f"fixture-{uuid4()}.pdf",
            collection_id=collection_id,
            content=source.encode(),
            uploaded_at=None,
        )
        page = DocumentPage(document_id=document.id, page_number=1, text=source)
        chunks = []
        if collection_id == test_id:
            chunks.append(
                DocumentChunk(
                    id=uuid4(),
                    page_id=page.id,
                    chunk_index=0,
                    text=page.text,
                    embedding=[1.0, *([0.0] * 767)],
                    source_spans=[
                        DocumentSourceSpan(
                            page_id=page.id,
                            page_number=1,
                            start_offset=0,
                            end_offset=len(source),
                            text=source,
                        )
                    ],
                )
            )
        with Session(engine) as session:
            PostgresDocumentRepository(session).insert(document, [page], chunks)
        return document, page

    dev, dev_page = publish(dev_id, dev_text)
    heldout, _ = publish(test_id, test_text)
    calls = []

    def propose(_, samples, *, require_evidence):
        assert require_evidence
        assert {sample["document_id"] for sample in samples} == {str(dev.id)}
        assert all(test_text not in sample["text"] for sample in samples)
        calls.append(samples)
        if len(calls) == 1:
            publish(dev_id, test_text)
        return OntologySchema.model_validate(
            {
                "domain_name": "Research",
                "classes": [
                    {
                        "id": "Team",
                        "label": "Team",
                        "evidence": [
                            {
                                "document_id": dev.id,
                                "page_id": dev_page.id,
                                "quote": "research facility",
                            }
                        ],
                    }
                ],
            }
        )

    extracted = []

    def extract(messages):
        assert messages[-1][1] == f'["{test_text}"]'
        extracted.append(test_text)
        return {
            "entities": [
                {"id": "team", "name": "team", "kind": "Team", "quote": test_text}
            ],
            "relations": [],
        }

    def extractor_module():
        instance = KnowledgeExtractor(RunnableLambda(extract))
        instance.resolve_document_acronyms = True
        return instance

    monkeypatch.setattr(graph_build, "generate", propose)
    monkeypatch.setattr(
        graph_build,
        "_make_extractor",
        extractor_module,
    )
    monkeypatch.setattr(
        graph_build, "validate_candidate_graph", lambda *args: (True, {})
    )
    dev_hash, test_hash = (
        sha256(dev.content).hexdigest(),
        sha256(heldout.content).hexdigest(),
    )
    gold = graph_build.OntologyGold(
        classes=("Team",),
        dev_documents={dev_hash: "research-dev"},
        test_documents={test_hash: "research-test"},
        facts=(
            graph_build.OntologyFact(
                document_sha256=test_hash,
                page_number=1,
                quote=test_text,
                subject="research team",
                predicate="operates",
                object_name="research facility",
                subject_type="Team",
                object_type="Facility",
            ),
        ),
    )
    reports = graph_build.qualify_ontology(engine, gold, dev_id, test_id)
    assert len(calls) == len(reports) == 2
    assert extracted == [test_text, test_text]
    assert all(report["proposal_evidence_violations"] == 0 for report in reports)
    assert all(
        report["entity_review"]
        == {"considered": 1, "omitted": 0, "cross_document_candidates": 0}
        for report in reports
    )
