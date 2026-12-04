# Il modello simulato può insistere o riscrivere la bozza. I test verificano quali
# tentativi vengono ancora ammessi e quale testo verificato viene restituito.

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableLambda

from app.agents.langchaing_rag import build_langchain_conversation_agent
from app.agents.middleware.grounding_guard import (
    GUARD_SOURCE,
    evaluate_final_answer,
    guard_final_answer,
    is_guard_message,
)
from app.models.validation import GroundingVerdict, RelevanceGrade, SupportedClaim
from app.services.validation import ValidationService
from tests.helpers import (
    FakeRetrievalService,
    ScriptedChatModel,
    make_chunk,
    make_context,
    make_validation_service,
    tool_call_message,
)

SEARCH = tool_call_message(
    "search_knowledge_base", {"query": "preavviso", "depth_search": "normal"}, "s1"
)
GRADED_SEARCH = [
    SEARCH,
    tool_call_message(
        "grade_retrieved_chunks", {"question": "Qual è il preavviso?"}, "grade1"
    ),
]


def _check(draft: str, call_id: str = "g1") -> AIMessage:
    return tool_call_message("check_answer_grounding", {"draft_answer": draft}, call_id)


def _run(script, context, question="Qual è il preavviso?"):
    model = ScriptedChatModel(responses=script)
    agent = build_langchain_conversation_agent(model)
    result = agent.invoke({"messages": [HumanMessage(question)]}, context=context)
    return result, model


def _context(**kwargs):
    return make_context(
        FakeRetrievalService([make_chunk("Il preavviso è di trenta giorni.", 0.9)]),
        **kwargs,
    )


def _guards(result):
    return [m for m in result["messages"] if is_guard_message(m)]


def _final(result) -> str:
    return result["messages"][-1].content


# ---------- il guard rimanda al modello ----------


def test_answer_without_any_check_is_sent_back_and_then_verified():
    result, model = _run(
        [
            *GRADED_SEARCH,
            AIMessage(content="Trenta giorni."),
            _check("Trenta giorni."),
            AIMessage(content="Trenta giorni."),
        ],
        _context(),
    )

    guards = _guards(result)
    assert len(guards) == 1 and "verificare la bozza" in guards[0].text
    assert guards[0].additional_kwargs["source"] == GUARD_SOURCE
    assert _final(result) == "Trenta giorni."
    assert len(model.seen_calls) == 4


def test_rewrite_after_failed_check_must_be_rechecked():
    failing = make_validation_service(
        verdict=GroundingVerdict(grounded=False, unsupported_claims=["(2008)"])
    )
    result, _ = _run(
        [
            *GRADED_SEARCH,
            _check("Trenta giorni (2008).", "g1"),
            AIMessage(content="Trenta giorni."),  # riscritta ma non riverificata
            _check("Trenta giorni.", "g2"),
            AIMessage(content="Trenta giorni."),
        ],
        _context(validation=failing),
    )

    assert len(_guards(result)) == 1
    assert "non è stata riverificata" in _guards(result)[0].text


def test_final_answer_that_differs_from_verified_draft_is_restored_without_new_model_call():
    result, model = _run(
        [
            *GRADED_SEARCH,
            _check("Trenta giorni."),
            AIMessage(
                content="Trenta giorni, più una penale del dieci per cento e il foro di Napoli."
            ),
        ],
        _context(),
    )

    assert _guards(result) == []
    assert _final(result) == "Trenta giorni."
    assert len(model.seen_calls) == 3


def test_guard_retries_only_once_when_the_model_insists():
    result, model = _run(
        [
            *GRADED_SEARCH,
            AIMessage(content="Prima risposta."),
            AIMessage(content="Seconda risposta."),
        ],
        _context(),
    )

    assert len(_guards(result)) == 1
    assert _final(result) == "Seconda risposta."
    assert len(model.seen_calls) == 4


# ---------- il guard non scatta ----------


def test_verified_answer_passes_without_interruptions():
    result, model = _run(
        [*GRADED_SEARCH, _check("Trenta giorni."), AIMessage(content="Trenta giorni.")],
        _context(),
    )
    assert _guards(result) == []
    assert len(model.seen_calls) == 3


def test_even_small_additions_are_not_returned_unverified():
    draft = "Il preavviso è di trenta giorni lavorativi come previsto dal contratto sottoscritto dalle parti."
    result, model = _run(
        [
            *GRADED_SEARCH,
            _check(draft),
            AIMessage(content=draft + " Fonte: manuale.pdf"),
        ],
        _context(),
    )
    assert _guards(result) == []
    assert _final(result) == draft
    assert len(model.seen_calls) == 3


def test_negative_grounding_returns_the_latest_submitted_draft():
    from app.models.validation import GroundingVerdict

    bad_judge = make_validation_service(
        verdict=GroundingVerdict(
            grounded=False, unsupported_claims=["una penale inesistente"]
        )
    )
    result, model = _run(
        [
            *GRADED_SEARCH,
            _check("Il preavviso è trenta giorni, con penale inesistente."),
            AIMessage(content="Il preavviso è di trenta giorni."),
            _check("Il preavviso è di trenta giorni.", "g2"),
            AIMessage(content="Il preavviso è di trenta giorni."),
        ],
        _context(validation=bad_judge),
    )
    assert len(_guards(result)) == 1
    assert model.seen_calls
    assert _final(result) == "Il preavviso è di trenta giorni."


def test_no_guard_when_nothing_was_retrieved():
    result, _ = _run(
        [AIMessage(content="Ciao! Come posso aiutarti?")], _context(), question="ciao"
    )
    assert _guards(result) == []


def test_no_guard_when_every_chunk_was_rejected_by_the_grader():
    context = _context()
    script = [SEARCH, AIMessage(content="Non ho trovato informazioni sufficienti.")]
    # dopo la ricerca il giudice (simulato) scarta tutto
    original_register = context.register

    def register_and_reject(chunks):
        result = original_register(chunks)
        context.rejected_chunk_ids.update(c.chunk_id for c in chunks)
        return result

    context.register = register_and_reject  # type: ignore[method-assign]
    result, _ = _run(script, context)

    assert _guards(result) == []


def test_no_retry_when_the_automatic_check_is_unavailable():
    broken = make_validation_service(verdict=RuntimeError("provider down"))
    result, model = _run(
        [*GRADED_SEARCH, _check("Trenta giorni."), AIMessage(content="Trenta giorni.")],
        _context(validation=broken),
    )
    assert _guards(result) == []
    assert len(model.seen_calls) == 3
    assert _final(result) == "Trenta giorni."


def test_language_reminder_ignores_the_guard_message():
    result, model = _run(
        [
            *GRADED_SEARCH,
            AIMessage(content="Thirty days."),
            _check("Thirty days."),
            AIMessage(content="Thirty days."),
        ],
        _context(),
        question="What is the notice period?",
    )
    assert len(_guards(result)) == 1
    # anche nella chiamata successiva al guard la lingua resta ancorata alla domanda vera
    after_guard_system = model.seen_calls[3][0].text
    assert "«What is the notice period?»" in after_guard_system
    assert "Prima di rispondere devi verificare" not in after_guard_system


# ---------- evaluate_final_answer (unit) ----------


def test_evaluate_final_answer_cases():
    context = _context()
    draft = "bozza di prova"
    assert evaluate_final_answer(context, draft) == "missing"
    context.mark_verification_failed("missing_evidence")
    assert evaluate_final_answer(context, draft) == "missing"
    context.mark_verification_failed("grounding_failed")
    assert evaluate_final_answer(context, draft) == "failed"
    context.mark_verification_failed("unavailable")
    assert evaluate_final_answer(context, draft) == "unavailable"
    chunks = context.retrieval_service.chunks
    context.register(chunks)
    context.mark_verified(draft, chunks)
    assert evaluate_final_answer(context, draft) == "ok"


def test_positive_tool_text_does_not_count_as_verification():
    draft = "bozza di prova"
    context = _context()
    context.register(context.retrieval_service.chunks)
    messages = [
        HumanMessage("q"),
        _check(draft),
        ToolMessage(
            content="Bozza VERIFICATA: ok",
            tool_call_id="g1",
            name="check_answer_grounding",
        ),
        AIMessage(content=draft),
    ]

    update = guard_final_answer(messages, context)

    assert isinstance(update, HumanMessage)
    assert is_guard_message(update)


def test_guard_restores_exact_reduced_answer_after_successful_recovery():
    draft = "Trenta giorni, con penale di cento euro."
    reduced = "Trenta giorni."
    verdicts = iter(
        [
            GroundingVerdict(
                grounded=False,
                unsupported_claims=["penale di cento euro"],
                supported_answer=reduced,
            ),
            GroundingVerdict(
                grounded=True,
                supported_claims=[SupportedClaim(claim=reduced, evidence_numbers=[1])],
            ),
        ]
    )
    validation = ValidationService(
        RunnableLambda(
            lambda _: RelevanceGrade(relevant_chunk_numbers=[1], covers_question=False)
        ),
        RunnableLambda(lambda _: next(verdicts)),
    )
    context = _context(validation=validation)
    result, _ = _run([*GRADED_SEARCH, _check(draft)], context)
    assert _final(result) == reduced
    assert context.grounding_submissions == 1
    assert context.grounding_checks == 2
    assert context.verification_status == "partial_verified"
    check_message = result["messages"][-2]
    assert isinstance(check_message, ToolMessage)
    assert check_message.text.startswith("Bozza VERIFICATA (ridotta)")

    changed = AIMessage(content=draft, id="final-1")
    update = guard_final_answer([*result["messages"][:-1], changed], context)

    assert isinstance(update, AIMessage)
    assert update.text == reduced
    assert update.id == changed.id


# ---------- regressione sul log reale: pagina letta + refuso + limite ----------


def test_real_log_scenario_page_read_is_visible_to_the_verifier():
    """Come nel log: chunk troncato -> read_page -> bozza con informazioni presenti
    solo nella pagina intera. Prima della correzione il verificatore non vedeva la
    pagina e la bozza risultava 'non verificata'."""
    from uuid import uuid4

    from tests.helpers import page_details

    page_id = uuid4()
    truncated_chunk = make_chunk(
        "Abstract. La catena più lunga è la prova... nodes that are not cooperating to",
        0.65,
        page_id=page_id,
    )
    full_page = "Abstract. ... The network itself requires minimal structure. Messages are broadcast on a best effort basis."
    retrieval = FakeRetrievalService(
        [truncated_chunk], pages={page_id: page_details(page_id, full_page)}
    )

    def checker(messages):
        ok = "minimal structure" in messages[1][1]
        return GroundingVerdict(
            grounded=ok, unsupported_claims=[] if ok else ["struttura della rete"]
        )

    validation = ValidationService(
        RunnableLambda(
            lambda _: RelevanceGrade(
                relevant_chunk_numbers=[1], covers_question=True, missing_aspects=[]
            )
        ),
        RunnableLambda(checker),
    )
    context = make_context(retrieval, validation)
    context.tool_reuse_enabled = True
    draft = "La rete ha una struttura minima e i messaggi viaggiano best effort."
    result, _ = _run(
        [
            *GRADED_SEARCH,
            tool_call_message("read_page", {"page_id": str(page_id)}, "r1"),
            tool_call_message("read_page", {"page_id": str(page_id).upper()}, "r2"),
            tool_call_message(
                "check_answer_grounding",
                {"draft_answer": draft, "chunk_ids": [str(truncated_chunk.chunk_id)]},
                "g1",
            ),
            AIMessage(content=draft),
        ],
        context,
    )

    tool_outputs = [m.content for m in result["messages"] if isinstance(m, ToolMessage)]
    assert tool_outputs[-1].startswith("Bozza VERIFICATA")
    assert _guards(result) == []
    assert (
        context.page_reads == context.page_reuse_hits == context.grounding_checks == 1
    )
    assert context.page_reuse_eligible == 0


def test_guard_does_not_retry_once_the_check_tool_is_out_of_calls():
    failing = make_validation_service(
        verdict=GroundingVerdict(grounded=False, unsupported_claims=["x"])
    )
    context = _context(validation=failing)
    checks = [_check(f"bozza {i}", f"g{i}") for i in range(4)]

    result, model = _run(
        [*GRADED_SEARCH, *checks, AIMessage(content="risposta")], context
    )

    outputs = [m.content for m in result["messages"] if isinstance(m, ToolMessage)]
    assert (
        len(
            [
                m
                for m in result["messages"]
                if isinstance(m, ToolMessage) and m.name == "check_answer_grounding"
            ]
        )
        == 2
    )
    assert outputs[-1].startswith("Bozza NON verificata")
    assert context.verification_status == "grounding_failed"
    assert len(model.seen_calls) == 4  # includes mandatory relevance grade
    assert _final(result) == "bozza 1"


def test_guard_rejects_modified_numbers_even_when_word_overlap_is_high():
    draft = "La durata del preavviso contrattuale è di trenta giorni lavorativi."
    changed = "La durata del preavviso contrattuale è di sessanta giorni lavorativi."
    context = _context()
    chunks = context.retrieval_service.chunks
    context.register(chunks)
    context.mark_verified(draft, chunks)
    assert evaluate_final_answer(context, changed) == "changed"
