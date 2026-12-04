# I casi esplicitano quando una domanda pianificata o riformulata può consumare un
# tentativo e quando la valutazione dei risultati deve precedere una nuova ricerca.

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Lock

import pytest

from app.agents.search_policy import prepare_search
from app.agents.tools.search_knowledge_base import retrieve_chunks
from app.models.query_understanding import QueryInterpretation, QueryVariant
from app.models.retrieval import RetrievalMode
from tests.helpers import QueryAwareRetrievalService, make_chunk, make_context


def setup_policy(mode, primary="primary", recovery=None, seeds=None):
    service = QueryAwareRetrievalService(seeds=seeds)
    context = make_context(retrieval=service)
    context.query_understanding_enabled = True
    context.retrieval_mode = mode
    context.interpretation = QueryInterpretation(
        standalone_question="question",
        primary=QueryVariant(query=primary),
        recovery=QueryVariant(query=recovery) if recovery else None,
    )
    return context, service


def test_first_search_uses_planned_query():
    context, _ = setup_policy(RetrievalMode.VECTOR)
    assert prepare_search("proposed", "normal", context).variant.query == "primary"


def test_experimental_search_uses_original_question_without_planner():
    context, service = setup_policy(RetrievalMode.VECTOR)
    context.single_query_plan = True
    context.interpretation = None
    context.original_question = "What does Article 6 require?"
    context.routed_standalone_question = "A different topic"

    retrieve_chunks("Conflicting tool query", "normal", context)

    assert service.calls == [(RetrievalMode.VECTOR, context.original_question, ())]
    assert (
        context.evidence_question("Conflicting tool query") == context.original_question
    )


def test_experimental_retry_waits_for_grade_without_consuming_budget():
    context, service = setup_policy(RetrievalMode.VECTOR, recovery="missing article")
    context.single_query_plan = True
    chunk = make_chunk("evidence")
    service.results[(RetrievalMode.VECTOR, "primary")] = [chunk]
    retrieve_chunks("x", "normal", context)

    pending = prepare_search("x", "relaxed", context)
    assert pending.stop_reason == "grading_required"
    assert context.policy_stop_reason is None
    assert context.search_count == 1

    context.mark_graded([chunk])
    context.record_coverage(covers_question=False, missing_aspects=[])
    retrieve_chunks("x", "relaxed", context)
    assert [call[1] for call in service.calls] == ["primary", "missing article"]


def test_experimental_retry_rejects_depth_only_change():
    context, service = setup_policy(RetrievalMode.VECTOR)
    context.single_query_plan = True
    retrieve_chunks("x", "normal", context)
    retrieve_chunks("x", "relaxed", context)
    assert [call[1] for call in service.calls] == ["primary"]
    assert context.policy_stop_reason == "duplicate"


def test_graph_depth_only_retry_stops_without_backend_call():
    context, service = setup_policy(RetrievalMode.GRAPH, seeds={"primary": ("a",)})
    retrieve_chunks("anything", "normal", context)
    retrieve_chunks("anything else", "relaxed", context)
    assert service.calls == [(RetrievalMode.GRAPH, "primary", ())]
    assert context.policy_stop_reason == "duplicate" and context.search_count == 1


def test_graph_recovery_changes_query_or_seeds():
    context, service = setup_policy(
        RetrievalMode.GRAPH,
        recovery="recovery",
        seeds={"primary": ("a",), "recovery": ("b",)},
    )
    retrieve_chunks("x", "normal", context)
    retrieve_chunks("x", "normal", context)
    assert [c[1] for c in service.calls] == ["primary", "recovery"]
    assert context.search_count == 2


def test_graph_paraphrase_with_identical_resolved_seeds_is_not_progress():
    context, service = setup_policy(
        RetrievalMode.GRAPH,
        recovery="paraphrase",
        seeds={"primary": ("a",), "paraphrase": ("a",)},
    )
    retrieve_chunks("x", "normal", context)
    retrieve_chunks("x", "normal", context)
    assert len(service.calls) == context.search_count == 1


def test_partial_retry_targets_missing_definition():
    context, service = setup_policy(RetrievalMode.GRAPH, recovery="definition")
    retrieve_chunks("x", "normal", context)
    context.missing_aspects = ["definition of term"]
    retrieve_chunks("x", "normal", context)
    assert [c[1] for c in service.calls] == ["primary", "definition definition of term"]
    assert context.search_count == 2


def test_vector_depth_retry_still_executes():
    context, service = setup_policy(RetrievalMode.VECTOR)
    retrieve_chunks("x", "normal", context)
    retrieve_chunks("x", "relaxed", context)
    assert [c[1] for c in service.calls] == ["primary", "primary"]
    assert context.search_count == 2


@pytest.mark.parametrize(
    "status", ["not_indexed", "graph_incompatible", "graph_unavailable", "corpus_limit"]
)
def test_unavailable_graph_stops_without_rewording(status):
    context, service = setup_policy(RetrievalMode.GRAPH, recovery="recovery")
    service.statuses[(RetrievalMode.GRAPH, "primary")] = status
    retrieve_chunks("x", "normal", context)
    retrieve_chunks("x", "relaxed", context)
    assert len(service.calls) == context.search_count == 1
    assert context.policy_stop_reason == status


def test_grounding_blocks_planner_and_search():
    context, service = setup_policy(RetrievalMode.GRAPH)
    context.interpretation = None
    context.grounding_checks = 1
    retrieve_chunks("x", "normal", context)
    assert not service.calls and context.planner_call_count == context.search_count == 0


def test_duplicate_results_remain_quarantined_until_graded():
    context, service = setup_policy(RetrievalMode.VECTOR)
    chunk = make_chunk("evidence")
    service.results[(RetrievalMode.VECTOR, "primary")] = [chunk]
    retrieve_chunks("x", "normal", context)
    _, artifact = retrieve_chunks("x", "relaxed", context)
    assert not artifact and chunk.chunk_id in context.pending_grade_ids
    assert context.resolve_evidence(None)[0] == []


def test_two_parallel_searches_plan_once_and_share_budget():
    context, service = setup_policy(RetrievalMode.VECTOR, recovery="recovery")
    interpretation = context.interpretation
    context.interpretation = None
    barrier = Barrier(2)
    lock = Lock()
    calls = []

    class Planner:
        def interpret(self, *args, **kwargs):
            with lock:
                calls.append(1)
            return interpretation

    context.planner = Planner()

    def run():
        barrier.wait(timeout=5)
        return retrieve_chunks("x", "normal", context)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: run(), range(2)))
    assert len(results) == 2 and len(calls) == context.planner_call_count == 1
    assert [c[1] for c in service.calls] == ["primary", "recovery"]
    assert context.search_count == 2


def test_hybrid_fallback_records_actual_mode():
    from app.services.retrieval import RetrievalOutcome

    context, service = setup_policy(RetrievalMode.HYBRID)

    def fallback(query, mode, **kwargs):
        service.calls.append((mode, query, ()))
        return RetrievalOutcome([], RetrievalMode.VECTOR, "graph_unavailable")

    service.retrieve_mode = fallback
    retrieve_chunks("x", "normal", context)
    assert context.search_attempts[0].effective_mode == RetrievalMode.VECTOR
    assert context.search_attempts[0].graph_status == "graph_unavailable"
    assert context.policy_stop_reason is None


def test_parallel_retry_and_grounding_have_atomic_order():
    from threading import Event

    from app.agents.tools.check_answer_grounding import verify_draft

    context, service = setup_policy(RetrievalMode.VECTOR, recovery="recovery")
    chunk = make_chunk("evidence")
    service.results[(RetrievalMode.VECTOR, "recovery")] = [chunk]
    retrieve_chunks("x", "normal", context)
    entered, release = Event(), Event()
    original = service.retrieve

    def blocking(query, **kwargs):
        entered.set()
        assert release.wait(5)
        return original(query, **kwargs)

    service.retrieve = blocking
    with ThreadPoolExecutor(max_workers=2) as pool:
        search = pool.submit(retrieve_chunks, "x", "normal", context)
        assert entered.wait(5)
        grounding = pool.submit(verify_draft, "draft", context)
        release.set()
        search.result(timeout=5)
        assert "BLOCCATO" in grounding.result(timeout=5)
    assert chunk.chunk_id in context.pending_grade_ids and context.grounding_checks == 0

    context2, service2 = setup_policy(RetrievalMode.VECTOR)
    context2.grounding_checks = 1
    assert retrieve_chunks("x", "normal", context2)[1] == []
    assert not service2.calls


def test_page_read_waits_for_grounding_and_does_not_register_stale_evidence():
    from threading import Event

    from app.agents.tools.read_page import read_document_page
    from tests.helpers import page_details

    context, service = setup_policy(RetrievalMode.VECTOR)
    page = page_details(make_chunk("x").page_id, "page")
    service.pages[page.page_id] = page
    acquired, release = Event(), Event()

    def grounding_phase():
        with context.grounding_lock:
            acquired.set()
            assert release.wait(5)
            context.grounding_checks = 1

    with ThreadPoolExecutor(max_workers=2) as pool:
        phase = pool.submit(grounding_phase)
        assert acquired.wait(5)
        read = pool.submit(read_document_page, str(page.page_id), context)
        release.set()
        phase.result(timeout=5)
        assert "non è consentita" in read.result(timeout=5)
    assert not context.pages_read


def test_late_grade_does_not_change_verified_evidence():
    from app.agents.tools.grade_retrieved_chunks import grade_retrieval

    context, _ = setup_policy(RetrievalMode.VECTOR)
    chunk = make_chunk("evidence")
    context.register([chunk])
    context.mark_verified("draft", [chunk])
    context.grounding_checks = 1
    before = (
        context.verified_draft,
        context.verified_evidence_ids.copy(),
        context.verification_status,
        context.covers_question,
    )
    assert "non è consentita" in grade_retrieval("different question", context)
    assert (
        context.verified_draft,
        context.verified_evidence_ids,
        context.verification_status,
        context.covers_question,
    ) == before


def test_grounding_first_blocks_concurrent_retry():
    from threading import Event

    from app.agents.tools.check_answer_grounding import verify_draft
    from app.models.validation import GroundingVerdict

    context, service = setup_policy(RetrievalMode.VECTOR, recovery="recovery")
    chunk = make_chunk("evidence")
    context.register([chunk])
    entered, release = Event(), Event()

    def check(*args, **kwargs):
        entered.set()
        assert release.wait(5)
        return GroundingVerdict(grounded=True, unsupported_claims=[])

    context.validation_service.check_grounding = check
    with ThreadPoolExecutor(max_workers=2) as pool:
        grounding = pool.submit(verify_draft, "draft", context)
        assert entered.wait(5)
        search = pool.submit(retrieve_chunks, "x", "normal", context)
        release.set()
        grounding.result(timeout=5)
        assert search.result(timeout=5)[1] == []
    assert not service.calls and context.search_count == 0


def test_hybrid_retry_with_changed_seeds_executes():
    context, service = setup_policy(RetrievalMode.HYBRID)
    context.interpretation.primary = QueryVariant(query="same", entity_ids=["a"])
    context.interpretation.recovery = QueryVariant(query="same", entity_ids=["b"])
    retrieve_chunks("x", "normal", context)
    retrieve_chunks("x", "normal", context)
    assert service.calls == [
        (RetrievalMode.HYBRID, "same", ("a",)),
        (RetrievalMode.HYBRID, "same", ("b",)),
    ]
    assert context.search_count == 2


def test_hybrid_retry_with_changed_intent_executes():
    context, service = setup_policy(RetrievalMode.HYBRID)
    context.interpretation.primary = QueryVariant(query="same", entity_ids=["a"])
    context.interpretation.recovery = QueryVariant(
        query="same", entity_ids=["a"], intent="definition"
    )
    retrieve_chunks("x", "normal", context)
    retrieve_chunks("x", "normal", context)
    assert len(service.calls) == context.search_count == 2
    assert [attempt.intent for attempt in context.search_attempts] == [
        "search",
        "definition",
    ]


def test_hybrid_unchanged_retry_is_duplicate():
    context, service = setup_policy(RetrievalMode.HYBRID)
    context.interpretation.primary = QueryVariant(query="same", entity_ids=["a"])
    context.interpretation.recovery = QueryVariant(query="same", entity_ids=["a"])
    retrieve_chunks("x", "normal", context)
    retrieve_chunks("x", "normal", context)
    assert len(service.calls) == context.search_count == 1
    assert context.policy_stop_reason == "duplicate"


def test_graph_reordered_seeds_are_duplicate():
    context, service = setup_policy(RetrievalMode.GRAPH)
    context.interpretation.primary = QueryVariant(query="same", entity_ids=["a", "b"])
    context.interpretation.recovery = QueryVariant(query="same", entity_ids=["b", "a"])
    retrieve_chunks("x", "normal", context)
    retrieve_chunks("x", "normal", context)
    assert service.calls == [(RetrievalMode.GRAPH, "same", ("a", "b"))]
    assert context.search_count == 1 and context.policy_stop_reason == "duplicate"


def test_page_read_first_registers_page_before_actual_grounding():
    from threading import Event

    from app.agents.tools.check_answer_grounding import verify_draft
    from app.agents.tools.read_page import read_document_page
    from app.models.validation import GroundingVerdict
    from tests.helpers import page_details

    context, service = setup_policy(RetrievalMode.VECTOR)
    chunk = make_chunk("graded chunk")
    context.register([chunk])
    page = page_details(chunk.page_id, "complete page evidence")
    service.pages[page.page_id] = page
    entered, release = Event(), Event()
    original = service.get_page

    def blocking(page_id):
        entered.set()
        assert release.wait(5)
        return original(page_id)

    service.get_page = blocking
    seen = []

    def check(draft, evidence, **kwargs):
        seen.extend(evidence)
        return GroundingVerdict(grounded=True, unsupported_claims=[])

    context.validation_service.check_grounding = check
    with ThreadPoolExecutor(max_workers=2) as pool:
        read = pool.submit(read_document_page, str(page.page_id), context)
        assert entered.wait(5)
        grounding = pool.submit(verify_draft, "draft", context)
        release.set()
        assert "complete page evidence" in read.result(timeout=5)
        grounding.result(timeout=5)
    assert any(item.page_id == page.page_id and item.text == page.text for item in seen)
    assert context.grounding_checks == 1
