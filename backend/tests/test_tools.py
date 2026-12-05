# I tool vengono chiamati con un contesto controllato per verificare come registrano le
# fonti, applicano i limiti e trasformano il risultato in un evento.

from importlib import import_module
from unittest.mock import Mock
from uuid import uuid4

import pytest
from langchain_core.runnables import RunnableLambda
from rdflib import RDF, RDFS, Graph, Literal, URIRef
from sqlalchemy import create_engine

from app.agents.tool_activity import finish_tool_step, start_tool_step
from app.agents.tools.check_answer_grounding import check_answer_grounding
from app.agents.tools.grade_retrieved_chunks import grade_retrieved_chunks
from app.agents.tools.list_documents import list_documents
from app.agents.tools.read_page import MAX_PAGE_CHARS, read_page
from app.agents.tools.search_knowledge_base import (
    get_search_config,
    search_knowledge_base,
)
from app.knowledge_graph.graph_retrieval import GraphRetrieval, GraphRetrievalResult
from app.knowledge_graph.repository import GraphRepository
from app.models.query_understanding import QueryInterpretation, QueryVariant
from app.models.retrieval import RetrievalMode
from app.models.validation import GroundingVerdict, RelevanceGrade
from app.services.retrieval import RetrievalOutcome, RetrievalService
from app.services.validation import ValidationService
from tests.helpers import (
    FakeRetrievalService,
    graph_corpus,
    make_chunk,
    make_context,
    make_validation_service,
    page_details,
    runtime_for,
    summary,
)

# ---------- search_knowledge_base ----------


@pytest.mark.parametrize(
    "mode,effective_mode,graph_status",
    [
        (RetrievalMode.GRAPH, RetrievalMode.GRAPH, "no_graph_evidence"),
        (RetrievalMode.GRAPH, RetrievalMode.GRAPH, "entity_mentions"),
        (RetrievalMode.HYBRID, RetrievalMode.VECTOR, "graph_unavailable"),
    ],
)
def test_retrieval_event_reports_graph_status_without_source_text(
    monkeypatch, mode, effective_mode, graph_status
):
    module = import_module("app.agents.tools.search_knowledge_base")
    event_logger = Mock()
    monkeypatch.setattr(module, "logger", event_logger)
    query = "private query wording"
    chunk = make_chunk("private document passage", document_name="private source.pdf")
    retrieval = Mock()
    retrieval.retrieve_mode.return_value = RetrievalOutcome(
        [chunk], effective_mode, graph_status
    )
    retrieval.graph_seed_ids.return_value = ()
    context = make_context(retrieval)
    context.retrieval_mode = mode
    context.original_question = "private original question"

    module._retrieve_chunks(query, "normal", context, variant=QueryVariant(query=query))

    event_logger.bind.return_value.info.assert_called_once_with(
        "query_understanding_retrieval"
    )
    fields = event_logger.bind.call_args.kwargs
    assert fields["mode"] == mode.value
    assert fields["effective_mode"] == effective_mode.value
    assert fields["graph_status"] == graph_status
    assert fields["returned_count"] == 1
    for private_text in (
        query,
        chunk.text,
        chunk.document_name,
        context.original_question,
    ):
        assert private_text not in str(fields)


@pytest.mark.parametrize(
    ("query", "indexed", "expected_seeds", "resolutions"),
    [
        ("Bicycle", True, ("urn:bicycle",), 1),
        ("Unrelated", True, (), 1),
        ("Bicycle", False, (), 0),
    ],
)
def test_search_reuses_resolved_graph_seeds(
    monkeypatch, query, indexed, expected_seeds, resolutions
):
    rdf_graph = Graph()
    if indexed:
        entity = URIRef("urn:bicycle")
        rdf_graph.add((entity, RDFS.label, Literal("Bicycle")))
        rdf_graph.add((URIRef("urn:fact"), RDF.subject, entity))
    monkeypatch.setattr(
        GraphRepository,
        "load_corpus_with_coverage",
        lambda _, **kwargs: graph_corpus(rdf_graph),
    )
    graph = GraphRetrieval(create_engine("sqlite://"), max_bytes=1000, hops=1)
    resolve = Mock(wraps=graph.resolve_seed_ids)
    monkeypatch.setattr(graph, "resolve_seed_ids", resolve)
    context = make_context(RetrievalService(None, Mock(), graph_retrieval=graph))
    context.query_understanding_enabled = True
    context.retrieval_mode = RetrievalMode.GRAPH
    context.interpretation = QueryInterpretation(
        standalone_question=query,
        primary=QueryVariant(query=query, entity_ids=["urn:foreign"]),
    )

    content, _ = search_knowledge_base.func(
        query=query, depth_search="normal", runtime=runtime_for(context)
    )

    assert resolve.call_count == resolutions
    assert context.search_attempts[0].entity_ids == expected_seeds
    assert ("Entità: Bicycle" in content) == bool(expected_seeds)


@pytest.mark.parametrize("detailed", [False, True])
def test_search_resolves_graph_seeds_when_adapter_omits_them(detailed):
    class LegacyGraph:
        def retrieve(self, query, top_k):
            return [], "no_graph_evidence"

        def resolve_seed_ids(self, query, entity_ids):
            return ("urn:resolved",)

    class DetailedGraph(LegacyGraph):
        def retrieve_detailed(self, query, top_k, *, entity_ids, intent):
            return GraphRetrievalResult([], "no_graph_evidence")

    graph = DetailedGraph() if detailed else LegacyGraph()
    context = make_context(RetrievalService(None, Mock(), graph_retrieval=graph))
    context.query_understanding_enabled = True
    context.retrieval_mode = RetrievalMode.GRAPH

    search_knowledge_base.func(
        query="Bicycle", depth_search="normal", runtime=runtime_for(context)
    )

    assert context.search_attempts[0].entity_ids == ("urn:resolved",)


def test_hybrid_tool_plans_and_resolves_against_partial_graph():
    from types import SimpleNamespace

    from app.models.query_understanding import EntityCandidate

    candidate = EntityCandidate(uri="urn:bicycle", labels=["Bicycle"])
    chunk = make_chunk("Bicycle graph evidence")

    class PartialGraph:
        def candidate_entities(self, query):
            return [candidate]

        def resolve_seed_ids(self, query, entity_ids):
            return tuple(value for value in entity_ids if value == candidate.uri)

        def retrieve_detailed(self, query, top_k, *, entity_ids, intent):
            assert entity_ids == [candidate.uri]
            return GraphRetrievalResult([chunk], "partial_coverage")

    repository = Mock()
    repository.search.return_value = []
    service = RetrievalService(
        SimpleNamespace(embed=lambda _: [1.0]),
        repository,
        partial_graph_retrieval=PartialGraph(),
    )
    context = make_context(service)
    context.query_understanding_enabled = True
    context.retrieval_mode = RetrievalMode.HYBRID

    def interpret(question, history, query, candidates, *, config):
        assert candidates == [candidate]
        return QueryInterpretation(
            standalone_question=question,
            primary=QueryVariant(query=query, entity_ids=[candidates[0].uri]),
        )

    context.planner = SimpleNamespace(interpret=interpret)
    content, _ = search_knowledge_base.func(
        query="Bicycle", depth_search="normal", runtime=runtime_for(context)
    )

    assert "partial_coverage" in content
    assert "Entità: Bicycle" in content
    assert context.search_attempts[0].entity_ids == (candidate.uri,)
    assert context.search_attempts[0].chunk_ids == (chunk.chunk_id,)


def test_search_config_rejects_unknown_mode():
    with pytest.raises(ValueError):
        get_search_config("boh")  # type: ignore[arg-type]


def test_search_returns_chunk_ids_dedupes_and_registers():
    a = make_chunk("Il preavviso è di trenta giorni lavorativi.", 0.9)
    a_dup = make_chunk("Il preavviso è di trenta giorni lavorativi.", 0.85)
    b = make_chunk("Il foro competente è quello di Napoli.", 0.7)
    context = make_context(FakeRetrievalService([a, a_dup, b]))

    content, artifact = search_knowledge_base.func(
        query="preavviso", depth_search="normal", runtime=runtime_for(context)
    )

    assert artifact == [a, b]
    assert f"chunk_id: {a.chunk_id}" in content
    assert f"chunk_id: {b.chunk_id}" in content
    assert str(a_dup.chunk_id) not in content
    assert set(context.retrieved) == {a.chunk_id, b.chunk_id}


def test_search_requests_rerank_and_uses_mode_config():
    retrieval = FakeRetrievalService([make_chunk("testo", 0.95)])
    context = make_context(retrieval)

    search_knowledge_base.func(
        query="q", depth_search="strict", runtime=runtime_for(context)
    )

    assert retrieval.calls == [
        dict(query="q", top_k=5, score_threshold=0.7, rerank=True)
    ]


def test_second_search_does_not_repeat_known_chunks():
    a = make_chunk("Primo passaggio sul preavviso.", 0.9)
    b = make_chunk("Secondo passaggio sulle penali contrattuali.", 0.6)
    retrieval = FakeRetrievalService([a, b])
    context = make_context(retrieval)
    rt = runtime_for(context)

    search_knowledge_base.func(query="q1", depth_search="strict", runtime=rt)  # solo a
    content, artifact = search_knowledge_base.func(
        query="q2", depth_search="relaxed", runtime=rt
    )

    assert artifact == [b]
    assert str(a.chunk_id) not in content.split("(Omessi")[0]
    assert "Omessi 1 chunk già restituiti" in content


def test_search_with_only_known_chunks_tells_agent_nothing_new():
    a = make_chunk("Unico passaggio.", 0.9)
    context = make_context(FakeRetrievalService([a]))
    rt = runtime_for(context)

    search_knowledge_base.func(query="q1", depth_search="normal", runtime=rt)
    content, artifact = search_knowledge_base.func(
        query="q2", depth_search="normal", runtime=rt
    )

    assert artifact == []
    assert "già visti" in content


def test_identical_search_skips_retrieval_and_leaves_budget_for_different_depth():
    retrieval = FakeRetrievalService([make_chunk("Primo passaggio", 0.9)])
    runtime = runtime_for(make_context(retrieval))

    search_knowledge_base.func(
        query="preavviso", depth_search="normal", runtime=runtime
    )
    _, repeated = search_knowledge_base.func(
        query="preavviso", depth_search="normal", runtime=runtime
    )
    search_knowledge_base.func(
        query="preavviso", depth_search="relaxed", runtime=runtime
    )

    assert repeated == []
    assert [call["top_k"] for call in retrieval.calls] == [10, 15]


def test_search_without_results():
    context = make_context(FakeRetrievalService([]))
    content, artifact = search_knowledge_base.func(
        query="q", depth_search="relaxed", runtime=runtime_for(context)
    )
    assert artifact == []
    assert "Nessun risultato" in content


# ---------- grade_retrieved_chunks ----------


def _context_with_chunks(validation, *chunks):
    context = make_context(FakeRetrievalService(list(chunks)), validation)
    context.register(list(chunks))
    return context


def test_grade_marks_rejected_chunks_and_suggests_next_step():
    good = make_chunk("Preavviso di 30 giorni.", 0.9)
    bad = make_chunk("Menù della mensa aziendale.", 0.5)
    validation = make_validation_service(
        grade=RelevanceGrade(
            relevant_chunk_numbers=[1],
            covers_question=False,
            missing_aspects=["penali"],
        )
    )
    context = _context_with_chunks(validation, good, bad)

    message = grade_retrieved_chunks.func(
        question="Quali sono preavviso e penali?", runtime=runtime_for(context)
    )

    assert context.rejected_chunk_ids == {bad.chunk_id}
    assert f"Chunk rilevanti: {good.chunk_id}" in message
    assert "INSUFFICIENTE" in message
    assert "penali" in message
    assert "nuova ricerca mirata" in message


def test_grade_with_sufficient_coverage_points_to_grounding_check():
    chunk = make_chunk("Preavviso di 30 giorni.", 0.9)
    context = _context_with_chunks(make_validation_service(), chunk)

    message = grade_retrieved_chunks.func(
        question="Preavviso?", runtime=runtime_for(context)
    )

    assert "SUFFICIENTE" in message
    assert "check_answer_grounding" in message
    assert context.rejected_chunk_ids == set()


def test_grade_regrading_can_rehabilitate_a_chunk():
    chunk = make_chunk("Preavviso di 30 giorni.", 0.9)
    context = _context_with_chunks(make_validation_service(), chunk)
    context.rejected_chunk_ids.add(chunk.chunk_id)

    grade_retrieved_chunks.func(
        question="Preavviso?",
        chunk_ids=[str(chunk.chunk_id)],
        runtime=runtime_for(context),
    )

    assert context.rejected_chunk_ids == set()


def test_grade_without_chunks_asks_to_search_first():
    message = grade_retrieved_chunks.func(
        question="Preavviso?", runtime=runtime_for(make_context())
    )
    assert "esegui prima search_knowledge_base" in message


def test_grade_reports_invalid_ids():
    chunk = make_chunk("Preavviso di 30 giorni.", 0.9)
    context = _context_with_chunks(make_validation_service(), chunk)

    message = grade_retrieved_chunks.func(
        question="Preavviso?",
        chunk_ids=[str(chunk.chunk_id), "non-un-uuid", str(uuid4())],
        runtime=runtime_for(context),
    )

    assert "ignorati identificatori non presenti" in message
    assert "non-un-uuid" in message


def test_grade_survives_judge_failure():
    chunk = make_chunk("Preavviso di 30 giorni.", 0.9)
    context = _context_with_chunks(
        make_validation_service(grade=RuntimeError("provider senza structured output")),
        chunk,
    )

    message = grade_retrieved_chunks.func(
        question="Preavviso?", runtime=runtime_for(context)
    )

    assert "non è disponibile" in message
    assert context.rejected_chunk_ids == set()


# ---------- check_answer_grounding ----------


@pytest.mark.parametrize(
    ("elapsed", "timeouts", "status"),
    [(6, [15, 9], "verified"), (15, [15], "unavailable")],
)
def test_grounding_recovery_uses_remaining_time(monkeypatch, elapsed, timeouts, status):
    clock = 100.0
    calls = []

    def judge(_messages, *, timeout=None):
        nonlocal clock
        calls.append(timeout)
        if len(calls) == 1:
            clock += elapsed
            return GroundingVerdict(
                grounded=False, supported_answer="Passaggio documentato."
            )
        return GroundingVerdict(grounded=True)

    module = import_module("app.agents.tools.check_answer_grounding")
    monkeypatch.setattr(module, "monotonic", lambda: clock, raising=False)
    validation = ValidationService(
        RunnableLambda(lambda _: None), RunnableLambda(judge)
    )
    context = _context_with_chunks(validation, make_chunk("Passaggio documentato."))
    context.grounding_timeout_seconds = 15

    check_answer_grounding.func(
        draft_answer="Bozza con errori.", runtime=runtime_for(context)
    )

    assert calls == timeouts
    assert context.grounding_checks == len(timeouts)
    assert context.verification_status == status


def test_grounding_verified():
    chunk = make_chunk("Preavviso di 30 giorni.", 0.9)
    context = _context_with_chunks(make_validation_service(), chunk)

    message = check_answer_grounding.func(
        draft_answer="Il preavviso è di 30 giorni.", runtime=runtime_for(context)
    )

    assert "VERIFICATA" in message


def test_grounding_not_verified_lists_claims():
    chunk = make_chunk("Preavviso di 30 giorni.", 0.9)
    validation = make_validation_service(
        verdict=GroundingVerdict(grounded=False, unsupported_claims=["Penale del 10%"])
    )
    context = _context_with_chunks(validation, chunk)

    message = check_answer_grounding.func(
        draft_answer="Preavviso 30 giorni e penale del 10%.",
        runtime=runtime_for(context),
    )

    assert "NON verificata" in message
    assert "Penale del 10%" in message
    step = start_tool_step("check_answer_grounding", "check-1", {})
    assert finish_tool_step(step, message).result == (
        "Bozza non verificata.\n\n"
        "Affermazioni non supportate dalle fonti:\n- Penale del 10%"
    )


def test_grounding_ignores_rejected_chunks_by_default():
    good = make_chunk("Preavviso di 30 giorni.", 0.9)
    bad = make_chunk("Menù della mensa.", 0.4)
    seen: list[str] = []

    from langchain_core.runnables import RunnableLambda
    from app.services.validation import ValidationService

    def checker(messages):
        seen.append(messages[1][1])
        return GroundingVerdict(grounded=True, unsupported_claims=[])

    validation = ValidationService(
        RunnableLambda(lambda m: None), RunnableLambda(checker)
    )
    context = _context_with_chunks(validation, good, bad)
    context.rejected_chunk_ids.add(bad.chunk_id)

    check_answer_grounding.func(draft_answer="bozza", runtime=runtime_for(context))

    assert "Preavviso" in seen[0]
    assert "mensa" not in seen[0]


def test_grounding_without_chunks_is_not_verifiable():
    message = check_answer_grounding.func(
        draft_answer="bozza", runtime=runtime_for(make_context())
    )
    assert "non è verificabile" in message


# ---------- read_page / list_documents ----------


def test_read_page_returns_text_and_truncates():
    page_id = uuid4()
    long_text = "x" * (MAX_PAGE_CHARS + 500)
    retrieval = FakeRetrievalService(
        pages={page_id: page_details(page_id, long_text, 3)}
    )
    context = make_context(retrieval)

    message = read_page.func(page_id=str(page_id), runtime=runtime_for(context))

    assert "pagina n. 3" in message
    assert "manuale.pdf" in message
    assert "troncata" in message
    assert len(message) < MAX_PAGE_CHARS + 300


def test_read_page_invalid_and_unknown_ids():
    context = make_context()
    assert "non valido" in read_page.func(page_id="abc", runtime=runtime_for(context))
    assert "Nessuna pagina" in read_page.func(
        page_id=str(uuid4()), runtime=runtime_for(context)
    )


def test_list_documents():
    context = make_context(
        FakeRetrievalService(documents=[summary("a.pdf", 10), summary("b.pdf", 2)])
    )
    message = list_documents.func(runtime=runtime_for(context))
    assert "a.pdf (10 pagine)" in message and "b.pdf (2 pagine)" in message


def test_list_documents_empty():
    assert "vuota" in list_documents.func(runtime=runtime_for(make_context()))


# ---------- chunk troncati ----------


def test_looks_truncated_heuristic():
    from app.services.chunk_utils import looks_truncated

    assert looks_truncated(
        "...as long as a majority of CPU power is controlled by nodes that are not cooperating to"
    )
    assert looks_truncated("elenco di voci,")
    assert not looks_truncated("Frase completa.")
    assert not looks_truncated("Domanda finale?")
    assert not looks_truncated(
        "[8] W. Feller, An introduction to probability theory, 1957.\n9"
    )
    assert not looks_truncated("Titolo con SIGLA")
    assert not looks_truncated("   ")


def test_search_flags_truncated_chunks_and_suggests_read_page():
    cut = make_chunk(
        "I nodi onesti, finché controllano la maggioranza della potenza, superano gli attaccanti e non cooperano per",
        0.9,
    )
    whole = make_chunk("La sede legale è a Milano.", 0.8)
    context = make_context(FakeRetrievalService([cut, whole]))

    content, _ = search_knowledge_base.func(
        query="q", depth_search="normal", runtime=runtime_for(context)
    )

    cut_header = next(
        line for line in content.splitlines() if str(cut.chunk_id) in line
    )
    whole_header = next(
        line for line in content.splitlines() if str(whole.chunk_id) in line
    )
    assert cut_header.endswith("| TRONCATO]")
    assert "TRONCATO" not in whole_header
    assert "read_page" in content


def test_search_without_truncated_chunks_has_no_warning():
    context = make_context(
        FakeRetrievalService([make_chunk("Frase completa e conclusa.", 0.9)])
    )
    content, _ = search_knowledge_base.func(
        query="q", depth_search="normal", runtime=runtime_for(context)
    )
    assert "TRONCATO" not in content and "read_page" not in content


# ---------- id ignorati nella verifica ----------


def test_grounding_accepts_known_retrieved_page_ids():
    chunk = make_chunk("Preavviso di 30 giorni.", 0.9)
    context = _context_with_chunks(make_validation_service(), chunk)
    page_id = str(chunk.page_id)

    message = check_answer_grounding.func(
        draft_answer="Preavviso di 30 giorni.",
        chunk_ids=[str(chunk.chunk_id), page_id],
        runtime=runtime_for(context),
    )

    assert "VERIFICATA" in message
    assert "ignorati" not in message


def test_grounding_failure_message_also_carries_the_ignored_ids_note():
    chunk = make_chunk("Preavviso di 30 giorni.", 0.9)
    validation = make_validation_service(
        verdict=GroundingVerdict(grounded=False, unsupported_claims=["Penale del 10%"])
    )
    context = _context_with_chunks(validation, chunk)

    message = check_answer_grounding.func(
        draft_answer="bozza",
        chunk_ids=[str(chunk.chunk_id), "id-inventato"],
        runtime=runtime_for(context),
    )

    assert "NON verificata" in message and "id-inventato" in message


# ---------- evidenza: pagine lette e fallback sugli id ----------


def _recording_validation(grounded_if_contains: str | None = None):
    """Validatore che registra le evidenze viste dal verificatore."""
    from langchain_core.runnables import RunnableLambda
    from app.services.validation import ValidationService

    seen: list[str] = []

    def checker(messages):
        seen.append(messages[1][1])
        grounded = (
            grounded_if_contains is None or grounded_if_contains in messages[1][1]
        )
        return GroundingVerdict(
            grounded=grounded, unsupported_claims=[] if grounded else ["x"]
        )

    return ValidationService(
        RunnableLambda(lambda m: None), RunnableLambda(checker)
    ), seen


def test_read_page_registers_the_page_as_grounding_evidence():
    page_id = uuid4()
    retrieval = FakeRetrievalService(
        pages={
            page_id: page_details(
                page_id, "Testo completo PAGINA-INTERA-XYZ del network."
            )
        }
    )
    validation, seen = _recording_validation()
    chunk = make_chunk("Abstract troncato che finisce con to", 0.9, page_id=page_id)
    context = make_context(retrieval, validation)
    context.register([chunk])

    read_page.func(page_id=str(page_id), runtime=runtime_for(context))
    message = check_answer_grounding.func(
        draft_answer="Il network ha una struttura minima.",
        chunk_ids=[str(chunk.chunk_id)],  # solo il chunk, non la pagina
        runtime=runtime_for(context),
    )

    assert "VERIFICATA" in message
    assert (
        "PAGINA-INTERA-XYZ" in seen[0]
    )  # il verificatore ha visto anche la pagina letta


def test_grounding_accepts_a_read_page_id_without_flagging_it():
    page_id = uuid4()
    retrieval = FakeRetrievalService(
        pages={page_id: page_details(page_id, "Testo della pagina.")}
    )
    context = make_context(retrieval)
    read_page.func(page_id=str(page_id), runtime=runtime_for(context))

    message = check_answer_grounding.func(
        draft_answer="Testo della pagina.",
        chunk_ids=[str(page_id)],
        runtime=runtime_for(context),
    )

    assert "VERIFICATA" in message
    assert "ignorati" not in message


@pytest.mark.parametrize(
    "invalid_id",
    [
        "cb764a-7910-45c0-bcf7-0847c466c440",
        "1ecb764a-7910-45c0-bcf7-0847c466c440",
    ],
)
def test_grounding_with_only_invalid_ids_falls_back_to_all_chunks(invalid_id):
    chunk = make_chunk("Preavviso di 30 giorni.", 0.9)
    validation, seen = _recording_validation(grounded_if_contains="Preavviso")
    context = _context_with_chunks(validation, chunk)

    message = check_answer_grounding.func(
        draft_answer="Il preavviso è di 30 giorni.",
        chunk_ids=[invalid_id],
        runtime=runtime_for(context),
    )

    assert "VERIFICATA" in message  # non "Nessun chunk con cui confrontare"
    assert invalid_id in message and "ho usato tutti i chunk recuperati" in message
    assert "Preavviso" in seen[0]


def test_grade_with_only_invalid_ids_falls_back_to_all_chunks():
    chunk = make_chunk("Preavviso di 30 giorni.", 0.9)
    context = _context_with_chunks(make_validation_service(), chunk)

    message = grade_retrieved_chunks.func(
        question="Preavviso?", chunk_ids=["id-sbagliato"], runtime=runtime_for(context)
    )

    assert f"Chunk rilevanti: {chunk.chunk_id}" in message
    assert "id-sbagliato" in message


def test_rejected_draft_may_be_salvaged_only_after_second_positive_check():
    from langchain_core.runnables import RunnableLambda
    from app.services.validation import ValidationService

    chunk = make_chunk("UNIX has a hierarchical file system.", 0.91)
    submitted = "UNIX ha directory gerarchiche e fa cose inventate."
    reduced = "UNIX ha directory gerarchiche."
    calls = []

    def check(messages):
        answer = messages[1][1]
        calls.append(answer)
        return (
            GroundingVerdict(
                grounded=False,
                unsupported_claims=["fa cose inventate"],
                supported_answer=reduced,
            )
            if submitted in answer
            else GroundingVerdict(grounded=True, unsupported_claims=[])
        )

    validation = ValidationService(
        RunnableLambda(lambda _: None), RunnableLambda(check)
    )
    context = _context_with_chunks(validation, chunk)
    context.record_coverage(covers_question=False, missing_aspects=["altro"])

    message = check_answer_grounding.func(
        draft_answer=submitted, runtime=runtime_for(context)
    )

    assert len(calls) == 2
    assert "VERIFICATA (ridotta)" in message
    assert context.verification_status == "partial_verified"
    assert context.verified_draft == reduced
    assert context.grounding_checks == 2
    step = start_tool_step("check_answer_grounding", "check-2", {})
    assert finish_tool_step(step, message).result == (
        "Bozza ridotta verificata.\n\n"
        "Affermazioni non supportate dalle fonti:\n- fa cose inventate"
    )


def test_unverified_supported_answer_is_never_exposed_as_verified():
    from langchain_core.runnables import RunnableLambda
    from app.services.validation import ValidationService

    chunk = make_chunk("UNIX uses hierarchical directories.", 0.9)
    submitted = "The Unix filesystem has imaginary unicorn files."
    proposed = "UNIX has other undocumented details."
    runs = []

    def always_fail(messages):
        runs.append(messages)
        return GroundingVerdict(
            grounded=False,
            unsupported_claims=["not supported"],
            supported_answer=proposed,
        )

    context = _context_with_chunks(
        ValidationService(RunnableLambda(lambda _: None), RunnableLambda(always_fail)),
        chunk,
    )
    message = check_answer_grounding.func(
        draft_answer=submitted, runtime=runtime_for(context)
    )

    assert len(runs) == 2
    assert context.verified_draft is None
    assert context.verification_status == "grounding_failed"
    assert "NON verificata" in message
    assert "UN SOLO invio di bozza rimasto" in message


def test_page_read_is_not_allowed_after_grounding_has_started():
    page_id = uuid4()
    retrieval = FakeRetrievalService(
        pages={
            page_id: page_details(page_id, "Testo che potrebbe cambiare il giudizio.")
        }
    )
    context = make_context(retrieval)
    context.grounding_checks = 1

    answer = read_page.func(page_id=str(page_id), runtime=runtime_for(context))

    assert "fase di verifica" in answer
    assert context.pages_read == {}


def test_grade_resolves_known_page_ids_to_all_retrieved_chunks():
    from langchain_core.runnables import RunnableLambda
    from app.services.validation import ValidationService

    first_page = uuid4()
    second_page = uuid4()
    first = make_chunk("Directory names reference i-numbers.", 0.9, page_id=first_page)
    sibling = make_chunk("The i-list stores file metadata.", 0.8, page_id=first_page)
    other = make_chunk(
        "mount connects removable file systems.", 0.7, page_id=second_page
    )
    captured = []

    def grade(messages):
        captured.append(messages[1][1])
        return RelevanceGrade(
            relevant_chunk_numbers=[1, 2, 3],
            covers_question=True,
            missing_aspects=[],
        )

    validation = ValidationService(
        RunnableLambda(grade),
        RunnableLambda(lambda _: GroundingVerdict(grounded=True)),
    )
    context = _context_with_chunks(validation, first, sibling, other)
    result = grade_retrieved_chunks.func(
        question="Come funziona il filesystem di Unix?",
        chunk_ids=[str(first_page), str(second_page)],
        runtime=runtime_for(context),
    )

    assert "SUFFICIENTE" in result
    assert "ignorati" not in result
    assert "Directory names" in captured[0]
    assert "i-list stores" in captured[0]
    assert "mount connects" in captured[0]
    assert context.covers_question is True


def test_grounding_resolves_page_id_from_search_results_without_read_page():
    from langchain_core.runnables import RunnableLambda
    from app.services.validation import ValidationService

    page_id = uuid4()
    chunk = make_chunk(
        "The Unix filesystem has a root directory.", 0.9, page_id=page_id
    )
    seen = []
    context = _context_with_chunks(
        ValidationService(
            RunnableLambda(lambda _: None),
            RunnableLambda(
                lambda messages: (
                    seen.append(messages[1][1])
                    or GroundingVerdict(grounded=True, unsupported_claims=[])
                )
            ),
        ),
        chunk,
    )

    result = check_answer_grounding.func(
        draft_answer="Unix ha una directory radice.",
        chunk_ids=[str(page_id)],
        runtime=runtime_for(context),
    )
    assert "VERIFICATA" in result
    assert "ignorati" not in result
    assert "root directory" in seen[0]


@pytest.mark.parametrize("reuse", [True, False])
def test_repeat_page_uses_one_read_and_preserves_exact_evidence(reuse):
    page_id = uuid4()
    text = "A" * (MAX_PAGE_CHARS + 5)
    retrieval = FakeRetrievalService(pages={page_id: page_details(page_id, text)})
    context = make_context(retrieval)
    context.tool_reuse_enabled = reuse
    context.turn_metrics_enabled = True

    first = read_page.func(page_id=str(page_id), runtime=runtime_for(context))
    second = read_page.func(
        page_id=f" {{{str(page_id).upper()}}} ", runtime=runtime_for(context)
    )
    assert first == second
    assert context.pages_read[page_id].text == text[:MAX_PAGE_CHARS]
    assert context.page_reads == (1 if reuse else 2)
    assert context.page_reuse_eligible == 1
    assert context.page_reuse_hits == int(reuse)

    context.grounding_checks = 1
    assert "già iniziata" in read_page.func(
        page_id=str(page_id), runtime=runtime_for(context)
    )
    assert context.page_reads == (1 if reuse else 2)

    next_turn = make_context(retrieval)
    next_turn.tool_reuse_enabled = reuse
    assert read_page.func(page_id=str(page_id), runtime=runtime_for(next_turn)) == first
    assert next_turn.page_reads == 1
    assert next_turn.page_reuse_hits == 0


@pytest.mark.parametrize("reuse", [True, False])
def test_grade_reuses_only_identical_successful_full_evidence(reuse):
    results = [
        RelevanceGrade(relevant_chunk_numbers=[1], covers_question=True),
        RelevanceGrade(relevant_chunk_numbers=[1, 2], covers_question=True),
    ]

    def judge(messages):
        if "Fail here" in messages[-1][1]:
            raise RuntimeError("unavailable")
        return results[1] if "nuovo" in messages[-1][1] else results[0]

    context = make_context(
        validation=ValidationService(
            RunnableLambda(judge), RunnableLambda(lambda _: None)
        )
    )
    context.tool_reuse_enabled = reuse
    context.turn_metrics_enabled = True
    first = make_chunk("utile", 0.9)
    context.register([first])
    context.require_grading([first])
    runtime = runtime_for(context)

    def evaluate(question="Domanda", chunk_ids=None):
        return grade_retrieved_chunks.func(
            question=question, chunk_ids=chunk_ids, runtime=runtime
        )

    first_message = evaluate()
    assert first_message == evaluate()
    assert context.grading_calls == (1 if reuse else 2)
    assert context.grade_reuse_hits == int(reuse)
    assert context.grade_reuse_eligible == 1

    calls = context.grading_calls
    evaluate("Domanda diversa")
    evaluate("Domanda diversa", [str(first.chunk_id)])
    evaluate("Fail here")
    evaluate("Fail here")
    new = make_chunk("nuovo", 0.8)
    context.register([new])
    context.require_grading([new])
    evaluate()
    assert context.grading_calls == calls + 5
    assert not context.has_pending_grading
    assert [chunk.chunk_id for chunk in context.resolve_evidence(None)[0]] == [
        first.chunk_id,
        new.chunk_id,
    ]


def test_grade_cache_observes_changed_paths_even_with_same_passage_numbers():
    from app.knowledge_graph.graph_retrieval import (
        GraphEvidence,
        GraphPath,
        GraphPremise,
    )
    from app.models.document import DocumentSourceSpan

    chunk = make_chunk("La regola si applica.")
    context = _context_with_chunks(make_validation_service(), chunk)
    context.tool_reuse_enabled = True
    support = GraphEvidence(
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
    runtime = runtime_for(context)
    context.graph_paths = [GraphPath((GraphPremise("original", (support,)),))]
    grade_retrieved_chunks.func(question="Domanda", runtime=runtime)
    context.graph_paths = [GraphPath((GraphPremise("new", (support,)),))]
    grade_retrieved_chunks.func(question="Domanda", runtime=runtime)
    assert context.grading_calls == 2
    assert context.grade_reuse_hits == 0


def test_page_reuse_does_not_cross_collection_scope():
    from unittest.mock import MagicMock

    from app.repositories.document.postgres import PostgresDocumentRepository

    page_id = uuid4()
    page = page_details(page_id, "Pagina riservata")
    owner_session = MagicMock()
    owner_session.execute.return_value.mappings.return_value.one_or_none.return_value = page.model_dump()
    owner_repository = PostgresDocumentRepository(
        owner_session, collection_id=uuid4(), scoped=True
    )
    owner = make_context(RetrievalService(None, owner_repository))
    owner.tool_reuse_enabled = True
    assert "Pagina riservata" in read_page.func(
        page_id=str(page_id), runtime=runtime_for(owner)
    )

    other_session = MagicMock()
    other_session.execute.return_value.mappings.return_value.one_or_none.return_value = None
    other_repository = PostgresDocumentRepository(
        other_session, collection_id=uuid4(), scoped=True
    )
    outsider = make_context(RetrievalService(None, other_repository))
    outsider.tool_reuse_enabled = True
    assert "Nessuna pagina" in read_page.func(
        page_id=str(page_id), runtime=runtime_for(outsider)
    )
    assert outsider.read_page_outputs == outsider.pages_read == {}
    assert outsider.page_reads == 1
    assert "documents.collection_id" in str(other_session.execute.call_args.args[0])
