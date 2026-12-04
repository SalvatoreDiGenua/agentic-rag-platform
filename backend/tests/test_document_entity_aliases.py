from unittest.mock import Mock
from uuid import uuid4

import pytest
from rdflib import RDF, RDFS, Literal

from app.knowledge_graph.entity_aliases import resolve_document_aliases
from app.knowledge_graph.extraction import KnowledgeExtractor
from app.knowledge_graph.rdf import KG, Entity, Evidence, Fact
from app.models.document import DocumentChunk, DocumentPage, DocumentSourceSpan

LONG = "Autorità di Protezione Dati"
DECLARATION = f"{LONG} (APD)"
RELATION = "APD usa Registro."


def mention(name, quote=None, *, kind="Entity", identifier=None, description=None):
    return {
        "id": identifier or name,
        "name": name,
        "kind": kind,
        "quote": quote or name,
        "description": description,
    }


def response(*entities, subject=None, object_="Registro", quote=RELATION):
    return {
        "entities": list(entities),
        "relations": [
            {"subject": subject, "predicate": "uses", "object": object_, "quote": quote}
        ]
        if subject
        else [],
    }


def document_source(document, *texts):
    pages = [
        DocumentPage(document_id=document, page_number=index, text=text)
        for index, text in enumerate(texts, 1)
    ]
    chunks = [
        DocumentChunk(
            id=uuid4(), page_id=page.id, chunk_index=0, text=page.text, embedding=None
        )
        for page in pages
    ]
    return pages, chunks


@pytest.mark.parametrize("witness", ["long", "short"])
@pytest.mark.parametrize("acronym", ["APD", "ADPD"])
def test_document_alias_preserves_verified_name_and_relation_evidence(witness, acronym):
    document, collection = uuid4(), uuid4()
    declaration = f"{LONG} ({acronym})"
    relation = f"{acronym} usa Registro."
    pages, chunks = document_source(
        document, f"Normativa. {declaration}.", f"Sintesi. {relation}"
    )
    provider = Mock()
    name_quote = declaration if witness == "long" else LONG
    provider.invoke.side_effect = [
        response(mention(LONG, name_quote), mention(acronym, declaration))
        if witness == "short"
        else response(mention(LONG, name_quote)),
        response(
            mention(acronym), mention("Registro"), subject=acronym, quote=relation
        ),
    ]

    graph = (
        KnowledgeExtractor(provider, resolve_document_acronyms=True)
        .for_collection(collection, None)
        .extract(document, pages, chunks)
    )

    canonical = Entity(LONG, scope=document, collection_id=collection).uri
    assert set(graph.subjects(RDFS.label, Literal(acronym))) == {canonical}
    (statement,) = graph.subjects(RDF.subject, canonical)
    (evidence,) = graph.objects(statement, KG.hasEvidence)
    assert graph.value(evidence, KG.sourceDocument) == KG[f"document/{document}"]
    assert graph.value(evidence, KG.sourcePage) == KG[f"page/{pages[1].id}"]
    assert graph.value(evidence, KG.sourceChunk) == KG[f"chunk/{chunks[1].id}"]
    assert graph.value(evidence, KG.quote) == Literal(relation)
    assert graph.value(evidence, KG.startOffset) == Literal(len("Sintesi. "))
    assert graph.value(evidence, KG.endOffset) == Literal(len(pages[1].text))
    assert any(
        graph.value(source, KG.sourcePage) == KG[f"page/{pages[0].id}"]
        and graph.value(source, KG.quote) == Literal(name_quote)
        and graph.value(source, KG.startOffset) == Literal(len("Normativa. "))
        and graph.value(source, KG.endOffset)
        == Literal(len("Normativa. " + name_quote))
        for source in graph.objects(canonical, KG.hasEvidence)
    )


def test_competing_document_declarations_leave_bare_acronym_as_its_own_node():
    document, collection = uuid4(), uuid4()
    names = ["Archivio Pubblico Digitale", "Agenzia Protezione Dati"]
    declarations = [f"{name} (APD)" for name in names]
    pages, chunks = document_source(document, *declarations, RELATION)
    provider = Mock()
    provider.invoke.side_effect = [
        *(
            response(mention(name), mention("APD", declaration))
            for name, declaration in zip(names, declarations, strict=True)
        ),
        response(mention("APD"), mention("Registro"), subject="APD"),
    ]

    graph = KnowledgeExtractor(
        provider, collection_id=collection, resolve_document_acronyms=True
    ).extract(document, pages, chunks)

    bare = Entity("APD", scope=document, collection_id=collection).uri
    assert len(set(graph.subjects(RDFS.label, Literal("APD")))) == 3
    for name in names:
        canonical = Entity(name, scope=document, collection_id=collection).uri
        assert (canonical, RDFS.label, Literal("APD")) in graph
    assert list(graph.objects(bare, KG.uses))


@pytest.mark.parametrize(
    ("name", "declaration", "long_kind", "extract_long"),
    [
        ("Autorità Privacy", "Autorità Privacy (APD)", "Entity", True),
        (LONG, f"Super{DECLARATION}", "Entity", True),
        (LONG, DECLARATION, "Concept", True),
        (LONG, DECLARATION, "Entity", False),
    ],
    ids=["initials", "word-boundary", "type", "missing-canonical"],
)
def test_acronym_requires_a_matching_extracted_canonical(
    name, declaration, long_kind, extract_long
):
    document, collection = uuid4(), uuid4()
    pages, chunks = document_source(document, name, declaration, RELATION)
    provider = Mock()
    provider.invoke.side_effect = [
        response(mention(name, kind=long_kind)) if extract_long else response(),
        response(mention("APD", declaration)),
        response(mention("APD"), mention("Registro"), subject="APD"),
    ]

    graph = KnowledgeExtractor(
        provider, collection_id=collection, resolve_document_acronyms=True
    ).extract(document, pages, chunks)

    bare = Entity("APD", scope=document, collection_id=collection).uri
    assert set(graph.subjects(RDFS.label, Literal("APD"))) == {bare}
    assert list(graph.objects(bare, KG.uses))


def test_declaration_from_another_pdf_cannot_link_a_bare_acronym():
    document, other_document, collection = uuid4(), uuid4(), uuid4()
    pages, chunks = document_source(document, LONG, RELATION)
    other_pages, other_chunks = document_source(other_document, DECLARATION)
    provider = Mock()
    provider.invoke.side_effect = [
        response(mention(LONG)),
        response(mention("APD"), mention("Registro"), subject="APD"),
    ]
    extractor = KnowledgeExtractor(
        provider,
        collection_id=collection,
        resolve_document_acronyms=True,
        checkpoints={other_chunks[0].id: response(mention("APD", DECLARATION))},
    )

    graph = extractor.extract(document, pages + other_pages, chunks + other_chunks)

    bare = Entity("APD", scope=document, collection_id=collection).uri
    assert set(graph.subjects(RDFS.label, Literal("APD"))) == {bare}
    assert list(graph.objects(bare, KG.uses))


def test_drops_relation_that_becomes_a_self_loop():
    document, collection = uuid4(), uuid4()
    relation = f"APD usa {LONG}."
    pages, chunks = document_source(document, DECLARATION, relation)
    provider = Mock()
    provider.invoke.side_effect = [
        response(mention(LONG, DECLARATION)),
        response(
            mention("APD"), mention(LONG), subject="APD", object_=LONG, quote=relation
        ),
    ]

    graph = KnowledgeExtractor(
        provider, collection_id=collection, resolve_document_acronyms=True
    ).extract(document, pages, chunks)

    canonical = Entity(LONG, scope=document, collection_id=collection).uri
    assert set(graph.subjects(RDFS.label, Literal("APD"))) == {canonical}
    assert not list(graph.subjects(RDF.type, KG.Relation))
    assert not list(graph.triples((None, KG.uses, None)))


def test_checkpoint_replay_can_enable_aliases_then_restore_control_graph():
    document, collection = uuid4(), uuid4()
    pages, chunks = document_source(document, DECLARATION, RELATION)
    checkpoints = {}
    provider = Mock()
    provider.invoke.side_effect = [
        response(mention(LONG, DECLARATION)),
        response(mention("APD"), mention("Registro"), subject="APD"),
    ]
    control = KnowledgeExtractor(
        provider,
        collection_id=collection,
        on_validated=lambda key, payload, _usage: checkpoints.update({key: payload}),
    ).extract(document, pages, chunks)
    bare = Entity("APD", scope=document, collection_id=collection).uri
    assert set(control.subjects(RDFS.label, Literal("APD"))) == {bare}

    replay_provider = Mock()
    canonical = Entity(LONG, scope=document, collection_id=collection).uri
    linked = KnowledgeExtractor(
        replay_provider,
        collection_id=collection,
        checkpoints=checkpoints,
        resolve_document_acronyms=True,
    ).extract(document, pages, chunks)
    restored = KnowledgeExtractor(
        replay_provider,
        collection_id=collection,
        checkpoints=checkpoints,
        resolve_document_acronyms=False,
    ).extract(document, pages, chunks)

    assert set(linked.subjects(RDFS.label, Literal("APD"))) == {canonical}
    assert set(restored) == set(control)
    replay_provider.invoke.assert_not_called()


def test_flag_has_no_effect_outside_collection():
    document = uuid4()
    pages, chunks = document_source(document, DECLARATION, RELATION)
    checkpoints = {
        chunks[0].id: response(mention(LONG, DECLARATION)),
        chunks[1].id: response(mention("APD"), mention("Registro"), subject="APD"),
    }

    graph = KnowledgeExtractor(
        Mock(), checkpoints=checkpoints, resolve_document_acronyms=True
    ).extract(document, pages, chunks)

    bare = Entity("APD", scope=document).uri
    assert set(graph.subjects(RDFS.label, Literal("APD"))) == {bare}


def test_resolution_reuses_existing_identity_and_merges_aliases_without_copying_evidence():
    document, collection, page = uuid4(), uuid4(), uuid4()
    canonical = Entity(
        LONG, collection_id=collection, identity="identificata", aliases=("Autorità",)
    )
    short = Entity(
        "APD", scope=document, collection_id=collection, aliases=("APD", "Autorità")
    )
    identified_short = Entity(
        "APD", scope=document, collection_id=collection, identity="altra definizione"
    )
    other_collection_short = Entity("APD", scope=document, collection_id=uuid4())
    other_alias = Entity("ADPD", scope=document, collection_id=collection)
    registry = Entity("Registro", scope=document, collection_id=collection)

    def evidence(quote):
        return Evidence(
            document,
            uuid4(),
            DocumentSourceSpan(
                page_id=page,
                page_number=1,
                start_offset=0,
                end_offset=len(quote),
                text=quote,
            ),
        )

    mentions = [
        (canonical, evidence(LONG)),
        (short, evidence(DECLARATION)),
        (other_alias, evidence(f"{LONG} (ADPD)")),
        (identified_short, evidence("APD")),
        (other_collection_short, evidence("APD")),
    ]
    source = evidence(RELATION)

    resolved, [(fact, fact_source)] = resolve_document_aliases(
        document, mentions, [(Fact(short, "uses", registry), source)], mentions
    )

    assert [entity.uri for entity, _ in resolved] == [
        canonical.uri,
        canonical.uri,
        canonical.uri,
        identified_short.uri,
        other_collection_short.uri,
    ]
    assert fact.subject.uri == canonical.uri
    assert fact.subject.aliases == ("ADPD", "APD", "Autorità")
    assert fact_source is source
    assert all(
        retained is original
        for (_, retained), (_, original) in zip(resolved, mentions, strict=True)
    )
