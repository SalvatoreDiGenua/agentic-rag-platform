# I test seguono i dati dall'estrazione alla pubblicazione RDF, verificando il perimetro
# della collezione, le prove testuali e la validità dell'ontologia attiva.

from types import SimpleNamespace
from unittest.mock import MagicMock, Mock
from uuid import uuid4

import pytest
from pydantic import ValidationError
from rdflib import OWL, RDF, RDFS, SKOS, Graph, Literal

from app.knowledge_graph.domain_ontology import DomainVocabulary, compile_ontology
from app.knowledge_graph.extraction import KnowledgeExtractor
from app.knowledge_graph.rdf import KG, Entity, Fact, build_document_graph, infer
from app.models.document import DocumentChunk, DocumentPage
from app.models.ontology import OntologySchema


def vocabulary(collection_id=None):
    return DomainVocabulary(
        OntologySchema.model_validate(
            {
                "domain_name": "Machine workshop",
                "classes": [
                    {"id": "Machine", "label": "Machine", "synonyms": ["Equipment"]},
                    {"id": "Press", "label": "Press", "parent_id": "Machine"},
                    {"id": "Operator", "label": "Operator"},
                ],
                "relations": [
                    {
                        "id": "operates",
                        "label": "operates",
                        "domain": "Operator",
                        "range": "Machine",
                    }
                ],
            }
        ),
        collection_id or uuid4(),
    )


def test_provider_parsed_domain_model_uses_the_same_validation_schema():
    vocab = vocabulary()
    document = uuid4()
    page = DocumentPage(document_id=document, page_number=1, text="Nimbus Press.")
    chunk = DocumentChunk(
        id=uuid4(), page_id=page.id, chunk_index=0, text=page.text, embedding=None
    )
    provider = Mock()

    def structured(schema, **kwargs):
        parsed = schema(
            entities=[
                {"id": "p", "name": "Nimbus Press", "kind": "Press", "quote": page.text}
            ],
            relations=[],
        )
        return Mock(
            invoke=Mock(
                return_value={"raw": None, "parsed": parsed, "parsing_error": None}
            )
        )

    provider.with_structured_output.side_effect = structured
    extractor = KnowledgeExtractor(Mock())
    extractor.model = provider
    scoped = extractor.for_collection(vocab.collection_id, vocab)
    graph = scoped.extract(document, [page], [chunk])
    assert any(graph.triples((None, RDF.type, vocab.class_uri("Press"))))
    provider.with_structured_output.assert_called_once_with(
        scoped.schema, method="function_calling", include_raw=True
    )


def extract(
    vocab,
    *,
    document_id=None,
    predicate="operates",
    reverse=False,
    description=None,
    quote=None,
):
    document_id = document_id or uuid4()
    text = (
        "Alex Smith operates the Nimbus Press. Alex Smith is the operator of serial 42."
    )
    page = DocumentPage(document_id=document_id, page_number=1, text=text)
    chunk = DocumentChunk(
        id=uuid4(), page_id=page.id, chunk_index=0, text=text, embedding=None
    )
    model = Mock()
    model.invoke.return_value = {
        "entities": [
            {
                "id": "a",
                "name": "Alex Smith",
                "kind": "Operator",
                "quote": text,
                "description": description,
            },
            {"id": "b", "name": "Nimbus Press", "kind": "Press", "quote": text},
        ],
        "relations": [
            {
                "subject": "b" if reverse else "a",
                "predicate": predicate,
                "object": "a" if reverse else "b",
                "quote": quote or text,
            }
        ],
    }
    graph = (
        KnowledgeExtractor(model)
        .for_collection(vocab.collection_id, vocab)
        .extract(document_id, [page], [chunk])
    )
    return graph, model, page, chunk


def test_domain_predicate_inherits_range_and_keeps_exact_document_sources():
    vocab = vocabulary()
    graph, model, page, chunk = extract(vocab)
    (statement,) = graph.subjects(RDF.type, KG.Relation)
    assert graph.value(statement, RDF.predicate) == vocab.namespace.operates
    source = graph.value(statement, KG.hasEvidence)
    assert graph.value(source, KG.quote) == Literal(page.text)
    assert graph.value(source, KG.sourcePage) == KG[f"page/{page.id}"]
    assert graph.value(source, KG.sourceChunk) == KG[f"chunk/{chunk.id}"]
    assert "Machine" in model.invoke.call_args.args[0][0][1]
    assert "operates" in model.invoke.call_args.args[0][0][1]
    ontology = Graph().parse(
        data=compile_ontology(vocab.schema, vocab.collection_id), format="turtle"
    )
    inferred = infer(graph, ontology=ontology)
    press = graph.value(predicate=RDF.type, object=vocab.namespace.Press)
    assert (press, RDF.type, vocab.namespace.Machine) in inferred
    assert not list(inferred.triples((None, KG.hasEvidence, None)))


@pytest.mark.parametrize(
    "predicate", ["invented", "https://evil.invalid/property", "../operates"]
)
def test_unknown_predicates_cannot_reach_rdf(predicate):
    with pytest.raises(ValidationError):
        extract(vocabulary(), predicate=predicate)


def test_domain_range_and_ungrounded_quotes_are_rejected_per_statement():
    vocab = vocabulary()
    wrong, *_ = extract(vocab, reverse=True)
    unsupported, *_ = extract(
        vocab, quote="Alex Smith never operates the Nimbus Press."
    )
    assert not list(wrong.subjects(RDF.type, KG.Relation))
    assert not list(unsupported.subjects(RDF.type, KG.Relation))
    # Valid entity mentions remain usable after rejecting a relation.
    assert set(wrong.objects(None, RDFS.label)) == {
        Literal("Alex Smith"),
        Literal("Nimbus Press"),
    }


def test_compiler_uses_literals_and_server_owned_collection_namespace():
    vocab = vocabulary()
    vocab.schema.classes[
        0
    ].label = 'Machine " ; <https://evil.invalid/p> <https://evil.invalid/o> .'
    graph = Graph().parse(
        data=compile_ontology(vocab.schema, vocab.collection_id), format="turtle"
    )
    assert (vocab.namespace.Machine, RDF.type, OWL.Class) in graph
    assert (
        vocab.namespace.Machine,
        RDFS.label,
        Literal(vocab.schema.classes[0].label),
    ) in graph
    assert all("evil.invalid" not in str(predicate) for _, predicate, _ in graph)
    assert (vocab.namespace.Machine, RDFS.subClassOf, KG.Entity) in graph


def test_compiler_revalidates_mutated_models_before_building_uris():
    vocab = vocabulary()
    vocab.schema.classes[0].id = "https://evil.invalid/class"
    with pytest.raises(ValidationError):
        compile_ontology(vocab.schema, vocab.collection_id)


def test_compiler_distinguishes_preferred_labels_and_synonyms():
    vocab = vocabulary()
    vocab.schema.classes[0].synonyms.append("Machine")
    vocab.schema.relations[0].synonyms = ["Equipment"]
    graph = Graph().parse(
        data=compile_ontology(vocab.schema, vocab.collection_id), format="turtle"
    )
    for node, preferred in (
        (vocab.namespace.Machine, "Machine"),
        (vocab.namespace.operates, "operates"),
    ):
        assert set(graph.objects(node, SKOS.prefLabel)) == {Literal(preferred)}
        assert set(graph.objects(node, SKOS.altLabel)) == {Literal("Equipment")}
        assert set(graph.objects(node, RDFS.label)) == {
            Literal(preferred),
            Literal("Equipment"),
        }


def test_compiler_preserves_definition_quote_without_asserted_instance_evidence():
    from app.models.ontology import OntologyEvidence

    vocab = vocabulary()
    document_id, page_id = uuid4(), uuid4()
    quote = "A Machine transforms mechanical energy."
    vocab.schema.classes[0].evidence = [
        OntologyEvidence(document_id=document_id, page_id=page_id, quote=quote)
    ]
    graph = Graph().parse(
        data=compile_ontology(vocab.schema, vocab.collection_id), format="turtle"
    )
    evidence = graph.value(vocab.namespace.Machine, KG.definitionEvidence)
    assert graph.value(evidence, KG.quote) == Literal(quote)
    assert graph.value(evidence, KG.sourceDocument) == KG[f"document/{document_id}"]
    assert graph.value(evidence, KG.sourcePage) == KG[f"page/{page_id}"]
    assert not list(graph.triples((None, KG.hasEvidence, None)))


def test_collection_identity_bridges_supported_definitions_but_not_homonyms():
    vocab = vocabulary()
    first, *_ = extract(vocab)
    second, *_ = extract(vocab)
    label = Literal("Alex Smith")
    assert first.value(predicate=RDFS.label, object=label) != second.value(
        predicate=RDFS.label, object=label
    )
    description = "Alex Smith is the operator of serial 42."
    first, *_ = extract(vocab, description=description)
    second, *_ = extract(vocab, description=description)
    assert first.value(predicate=RDFS.label, object=label) == second.value(
        predicate=RDFS.label, object=label
    )
    foreign, *_ = extract(vocabulary(), description=description)
    assert first.value(predicate=RDFS.label, object=label) != foreign.value(
        predicate=RDFS.label, object=label
    )


def test_one_word_concept_homonyms_stay_document_local_but_compound_concepts_bridge():
    collection_id = uuid4()
    runnable = Mock()
    extractor = KnowledgeExtractor(runnable).for_collection(collection_id, None)

    def concept(name):
        document_id = uuid4()
        page = DocumentPage(
            document_id=document_id, page_number=1, text=f"{name} is documented."
        )
        chunk = DocumentChunk(
            id=uuid4(), page_id=page.id, chunk_index=0, text=page.text, embedding=None
        )
        runnable.invoke.return_value = {
            "entities": [
                {"id": "a", "name": name, "kind": "Concept", "quote": page.text}
            ],
            "relations": [],
        }
        graph = extractor.extract(document_id, [page], [chunk])
        return graph.value(predicate=RDFS.label, object=Literal(name))

    assert concept("Spring") != concept("Spring")
    assert concept("Brake System") == concept("Brake System")


def test_rdf_writer_also_rejects_foreign_types_predicates_and_scope():
    vocab = vocabulary()
    with pytest.raises(ValueError, match="different collection"):
        build_document_graph(
            uuid4(),
            [],
            mentions=[(Entity("Alice", "Operator"), Mock())],
            vocabulary=vocab,
        )
    with pytest.raises(ValueError, match="domain/range"):
        build_document_graph(
            uuid4(),
            [
                (
                    Fact(
                        Entity("Machine", "Machine"),
                        "operates",
                        Entity("Operator", "Operator"),
                    ),
                    Mock(),
                )
            ],
            vocabulary=vocab,
        )


@pytest.mark.parametrize(
    "active_changed,membership_changed,expected",
    [(False, False, True), (True, False, False), (False, True, False)],
)
def test_commit_guard_rechecks_active_ontology_and_document_membership(
    active_changed, membership_changed, expected
):
    from app.knowledge_graph.indexing import IndexScope, _scope_is_current

    collection_id, ontology_id = uuid4(), uuid4()
    scope = IndexScope(collection_id, str(ontology_id))
    session = Mock()
    session.scalar.side_effect = [
        SimpleNamespace(active_ontology_id=uuid4() if active_changed else ontology_id),
        SimpleNamespace(collection_id=uuid4() if membership_changed else collection_id),
    ]
    assert _scope_is_current(session, uuid4(), scope) is expected


@pytest.mark.parametrize("current,attempt", [(False, uuid4()), (True, None)])
def test_stale_or_superseded_index_attempt_cannot_replace_snapshot(
    monkeypatch, current, attempt
):
    from app.knowledge_graph import indexing

    collection_id = uuid4()
    session = MagicMock()
    session.__enter__.return_value = session
    session.scalar.return_value = attempt
    monkeypatch.setattr(indexing, "Session", Mock(return_value=session))
    monkeypatch.setattr(
        indexing,
        "_resolve_scope",
        Mock(return_value=indexing.IndexScope(collection_id, str(uuid4()))),
    )
    monkeypatch.setattr(indexing, "_extract_document", Mock(return_value=Graph()))
    monkeypatch.setattr(
        indexing, "_scope_is_current", Mock(side_effect=[True, current])
    )
    repository = Mock()
    monkeypatch.setattr(indexing, "GraphRepository", repository)
    with pytest.raises(indexing.GraphWorkStopped):
        indexing.index_document(Mock(), KnowledgeExtractor(Mock()), uuid4())
    repository.assert_not_called()


def test_scope_change_before_initial_attempt_is_published_stops_extraction(monkeypatch):
    from app.knowledge_graph import indexing

    session = MagicMock()
    session.__enter__.return_value = session
    monkeypatch.setattr(indexing, "Session", Mock(return_value=session))
    scope = indexing.IndexScope(uuid4(), str(uuid4()))
    monkeypatch.setattr(indexing, "_resolve_scope", Mock(return_value=scope))
    guard = Mock(return_value=False)
    monkeypatch.setattr(indexing, "_scope_is_current", guard)
    extraction = Mock()
    monkeypatch.setattr(indexing, "_extract_document", extraction)
    document_id = uuid4()
    with pytest.raises(indexing.StaleGraphIndex, match="before execution"):
        indexing.index_document(Mock(), KnowledgeExtractor(Mock()), document_id)
    guard.assert_called_once_with(session, document_id, scope)
    session.execute.assert_not_called()
    extraction.assert_not_called()


def test_extraction_vocabulary_omits_definition_evidence_and_bounds_descriptors():
    from app.models.ontology import OntologyEvidence

    vocab = vocabulary()
    vocab.schema.classes[0].evidence = [
        OntologyEvidence(
            document_id=uuid4(), page_id=uuid4(), quote="SECRET_REFERENCE_QUOTE"
        )
    ]
    vocab.schema.classes[0].description = "DESCRIPTION_WORD " * 100
    vocab.schema.classes[0].synonyms = [f"Synonym {index}" for index in range(30)]
    prompt = vocab.prompt()
    assert "SECRET_REFERENCE_QUOTE" not in prompt
    assert '"evidence"' not in prompt
    assert '"domain":"Operator"' in prompt and '"range":"Machine"' in prompt
    assert "Synonym 2" in prompt and "Synonym 3" not in prompt
    assert prompt.count("DESCRIPTION_WORD") <= 10


def test_automatic_indexing_skips_independent_documents(monkeypatch):
    from app.knowledge_graph import indexing

    session = MagicMock()
    session.__enter__.return_value = session
    session.scalar.return_value = None
    monkeypatch.setattr(indexing, "Session", Mock(return_value=session))
    monkeypatch.setattr(indexing, "get_engine", Mock())
    model = Mock()
    monkeypatch.setattr(indexing, "_make_extractor", model)
    indexing.index_in_background(uuid4())
    model.assert_not_called()


def test_reindex_collection_only_chooses_incompatible_snapshots_in_its_scope(
    monkeypatch,
):
    from app.knowledge_graph import indexing

    collection_id, ontology_id, document_id = uuid4(), uuid4(), uuid4()
    session = MagicMock()
    session.__enter__.return_value = session
    session.get.return_value = SimpleNamespace(active_ontology_id=ontology_id)
    session.execute.return_value.all.return_value = [
        (document_id, None, None, None, None, None, None, None)
    ]
    monkeypatch.setattr(indexing, "Session", Mock(return_value=session))
    index = Mock()
    monkeypatch.setattr(indexing, "index_document", index)
    engine, extractor = Mock(), KnowledgeExtractor(Mock())
    assert indexing.reindex_collection(engine, collection_id, extractor) == [
        document_id
    ]
    index.assert_called_once_with(
        engine,
        extractor,
        document_id,
        expected_collection_id=collection_id,
        job_fence=None,
        stop_event=None,
    )
    sql = session.execute.call_args.args[0].compile()
    assert collection_id in sql.params.values()
    assert "document_graph_work" in str(sql)


def test_reindex_refuses_document_that_has_moved_before_job_execution(monkeypatch):
    from app.knowledge_graph import indexing

    session = MagicMock()
    session.__enter__.return_value = session
    monkeypatch.setattr(indexing, "Session", Mock(return_value=session))
    monkeypatch.setattr(
        indexing, "_resolve_scope", Mock(return_value=indexing.IndexScope(uuid4(), "1"))
    )
    with pytest.raises(indexing.StaleGraphIndex, match="no longer belongs"):
        indexing.index_document(
            Mock(), KnowledgeExtractor(Mock()), uuid4(), expected_collection_id=uuid4()
        )
    session.execute.assert_not_called()
