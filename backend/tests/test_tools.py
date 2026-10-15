from uuid import uuid4

import pytest

from app.agents.tools.check_answer_grounding import check_answer_grounding
from app.agents.tools.grade_retrieved_chunks import grade_retrieved_chunks
from app.agents.tools.list_documents import list_documents
from app.agents.tools.read_page import MAX_PAGE_CHARS, read_page
from app.agents.tools.search_knowledge_base import (
    get_search_config,
    search_knowledge_base,
)
from app.models.validation import GroundingVerdict, RelevanceGrade
from tests.helpers import (
    FakeRetrievalService,
    make_chunk,
    make_context,
    make_validation_service,
    page_details,
    runtime_for,
    summary,
)


# ---------- search_knowledge_base ----------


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
    content, artifact = search_knowledge_base.func(query="q2", depth_search="normal", runtime=rt)

    assert artifact == []
    assert "già visti" in content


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
            relevant_chunk_numbers=[1], covers_question=False, missing_aspects=["penali"]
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

    assert "id ignorati" in message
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


def test_grounding_ignores_rejected_chunks_by_default():
    good = make_chunk("Preavviso di 30 giorni.", 0.9)
    bad = make_chunk("Menù della mensa.", 0.4)
    seen: list[str] = []

    from langchain_core.runnables import RunnableLambda
    from app.services.validation import ValidationService

    def checker(messages):
        seen.append(messages[1][1])
        return GroundingVerdict(grounded=True, unsupported_claims=[])

    validation = ValidationService(RunnableLambda(lambda m: None), RunnableLambda(checker))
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
    retrieval = FakeRetrievalService(pages={page_id: page_details(page_id, long_text, 3)})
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
