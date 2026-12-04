# Il modello segue una sequenza prestabilita di messaggi. Gli agenti e gli strumenti
# restano reali, così si può verificare quando ripetono la ricerca o fermano una
# risposta.

"""Test del flusso completo con il VERO grafo dell'agent (create_agent + middleware
+ tool), ma con un modello finto che recita una sequenza di tool call."""

from unittest.mock import Mock

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.agents.langchaing_rag import build_langchain_conversation_agent
from app.agents.langgraph_rag import _DRAFT_PROMPT, build_langgraph_conversation_agent
from app.agents.prompts import CONVERSATION_SYSTEM_PROMPT
from app.models.document import DocumentSourceSpan
from app.models.query_understanding import QueryInterpretation, QueryVariant
from app.models.retrieval import RetrievalMode
from app.models.validation import GroundingVerdict, RelevanceGrade, SupportedClaim
from app.services.query_understanding import QueryUnderstandingService
from tests.helpers import (
    FakeRetrievalService,
    QueryAwareRetrievalService,
    ScriptedChatModel,
    make_chunk,
    make_context,
    make_validation_service,
    question_route_message,
    tool_call_message,
)


@pytest.mark.parametrize("agent_type", ["langchain", "langgraph"])
@pytest.mark.parametrize("mode", list(RetrievalMode))
@pytest.mark.parametrize(
    "question", ["che cos'è un Sistema automatizzato AI", "What is an AI system?"]
)
def test_planned_query_uses_defining_source_across_agents_and_modes(
    agent_type, mode, question
):
    query = "AI system definition"
    intro = make_chunk("AI systems are addressed in this regulation.")
    definition = make_chunk(
        "An AI system is a machine-based system designed to operate with varying levels of autonomy."
    )
    answer = (
        "Un sistema di IA è automatizzato e opera con diversi livelli di autonomia."
        if question.startswith("che ")
        else "An AI system is machine-based and operates with varying levels of autonomy."
    )
    for chunk, number in [(intro, 1), (definition, 7)]:
        chunk.source_spans = [
            DocumentSourceSpan(
                page_id=chunk.page_id,
                page_number=number,
                start_offset=0,
                end_offset=len(chunk.text),
                text=chunk.text,
            )
        ]
    retrieval = QueryAwareRetrievalService({(mode, query): [intro, definition]})
    validation = make_validation_service(
        grade=RelevanceGrade(relevant_chunk_numbers=[2], covers_question=True),
        verdict=GroundingVerdict(
            grounded=True,
            supported_claims=[SupportedClaim(claim=answer, evidence_numbers=[1])],
        ),
    )
    context = make_context(retrieval, validation)
    context.query_understanding_enabled = True
    context.original_question = question
    context.retrieval_mode = mode
    interpretation = QueryInterpretation(
        standalone_question=question, primary=QueryVariant(query=query)
    )
    interpretation._planner_status = "success"
    context.planner = Mock()
    context.planner.interpret.return_value = interpretation
    if agent_type == "langgraph":
        model = ScriptedChatModel(
            responses=[question_route_message(), AIMessage(answer)]
        )
        agent = build_langgraph_conversation_agent(model)
    else:
        model = ScriptedChatModel(
            responses=[
                tool_call_message(
                    "search_knowledge_base",
                    {"query": question, "depth_search": "normal"},
                    "s",
                ),
                tool_call_message(
                    "grade_retrieved_chunks", {"question": question}, "g"
                ),
                tool_call_message(
                    "check_answer_grounding", {"draft_answer": answer}, "v"
                ),
                AIMessage(answer),
            ]
        )
        agent = build_langchain_conversation_agent(model)
    result = agent.invoke({"messages": [HumanMessage(question)]}, context=context)
    assert result["messages"][-1].text == answer
    assert context.verified_retrieved_chunks() == [definition]
    assert definition.source_spans[0].page_number == 7
    assert retrieval.calls[0][1] == query


@pytest.mark.parametrize("prompt", [_DRAFT_PROMPT, CONVERSATION_SYSTEM_PROMPT])
def test_draft_prompts_preserve_source_logic_and_hide_markers(prompt):
    assert "quantificatori" in prompt
    assert "opzionalità" in prompt
    assert "esempi o esclusioni" in prompt
    assert "indicatori interni" in prompt


@pytest.mark.parametrize("agent_type", ["langchain", "langgraph"])
@pytest.mark.parametrize("streaming", [False, True])
def test_experimental_followup_uses_one_plan_and_keeps_citations(agent_type, streaming):
    history = HumanMessage("What does the AI Act say about prohibited systems?")
    question = "Which ones are excluded?"
    query = "AI Act excluded systems"
    answer = "Military systems are excluded."
    chunk = make_chunk(answer)
    retrieval = QueryAwareRetrievalService({(RetrievalMode.VECTOR, query): [chunk]})
    context = make_context(
        retrieval,
        make_validation_service(
            verdict=GroundingVerdict(
                grounded=True,
                supported_claims=[SupportedClaim(claim=answer, evidence_numbers=[1])],
            )
        ),
    )
    context.query_understanding_enabled = True
    context.single_query_plan = True
    context.original_question = question
    context.prior_messages = [history]
    context.planner = Mock()
    interpretation = QueryInterpretation(
        standalone_question="Which AI systems are excluded from the AI Act?",
        primary=QueryVariant(query=query),
    )
    interpretation._planner_status = "success"
    context.planner.interpret.return_value = interpretation
    if agent_type == "langgraph":
        agent = build_langgraph_conversation_agent(
            ScriptedChatModel(
                responses=[
                    question_route_message("direct", direct_reason="clarification"),
                    AIMessage(answer),
                ]
            )
        )
    else:
        agent = build_langchain_conversation_agent(
            ScriptedChatModel(
                responses=[
                    tool_call_message(
                        "search_knowledge_base",
                        {"query": "Wrong guessed topic", "depth_search": "normal"},
                        "s",
                    ),
                    tool_call_message(
                        "grade_retrieved_chunks", {"question": question}, "g"
                    ),
                    tool_call_message(
                        "check_answer_grounding", {"draft_answer": answer}, "v"
                    ),
                    AIMessage(answer),
                ]
            )
        )
    messages = {
        "messages": [history, AIMessage("Let's check."), HumanMessage(question)]
    }
    if streaming:
        result = list(agent.stream(messages, context=context, stream_mode="values"))[-1]
    else:
        result = agent.invoke(messages, context=context)

    assert result["messages"][-1].text == answer
    assert context.verified_retrieved_chunks() == [chunk]
    assert retrieval.calls == [(RetrievalMode.VECTOR, query, ())]
    assert context.planner_call_count == context.planner.interpret.call_count == 1
    assert context.planner.interpret.call_args.args[:3] == (
        question,
        [history],
        question,
    )
    assert context.routing_calls == (1 if agent_type == "langgraph" else 0)
    assert context.grading_calls == context.grounding_checks == 1


@pytest.mark.parametrize("agent_type", ["langchain", "langgraph"])
@pytest.mark.parametrize("intent", ["direct", "catalog"])
def test_direct_and_catalog_do_not_initialize_planner(agent_type, intent):
    factory = Mock(side_effect=AssertionError("planner should remain lazy"))
    context = make_context(FakeRetrievalService())
    context.query_understanding_enabled = True
    context.planner = QueryUnderstandingService(factory)
    if agent_type == "langgraph":
        route = question_route_message(
            intent, direct_reason="social" if intent == "direct" else None
        )
        responses = [route] + ([AIMessage("Ciao!")] if intent == "direct" else [])
        agent = build_langgraph_conversation_agent(
            ScriptedChatModel(responses=responses)
        )
    else:
        responses = (
            [AIMessage("Ciao!")]
            if intent == "direct"
            else [
                tool_call_message("list_documents", {}, "catalog"),
                AIMessage("Nessun documento."),
            ]
        )
        agent = build_langchain_conversation_agent(
            ScriptedChatModel(responses=responses)
        )
    agent.invoke(
        {
            "messages": [
                HumanMessage("Ciao" if intent == "direct" else "Elenca i documenti")
            ]
        },
        context=context,
    )
    factory.assert_not_called()
    assert context.planner_call_count == 0


def _run(script, context, question="Qual è il preavviso?"):
    agent = build_langchain_conversation_agent(ScriptedChatModel(responses=script))
    return agent.invoke({"messages": [HumanMessage(question)]}, context=context)


def _tool_names(result):
    return [
        call["name"]
        for message in result["messages"]
        if isinstance(message, AIMessage)
        for call in message.tool_calls
    ]


def test_full_flow_search_grade_ground_answer():
    chunk = make_chunk("Il preavviso è di trenta giorni.", 0.9)
    context = make_context(FakeRetrievalService([chunk]))
    script = [
        tool_call_message(
            "search_knowledge_base",
            {"query": "preavviso", "depth_search": "normal"},
            "c1",
        ),
        tool_call_message(
            "grade_retrieved_chunks", {"question": "Qual è il preavviso?"}, "c2"
        ),
        tool_call_message(
            "check_answer_grounding",
            {"draft_answer": "Il preavviso è di trenta giorni."},
            "c3",
        ),
        AIMessage(content="Il preavviso è di trenta giorni."),
    ]

    result = _run(script, context)

    assert _tool_names(result) == [
        "search_knowledge_base",
        "grade_retrieved_chunks",
        "check_answer_grounding",
    ]
    assert result["messages"][-1].content == "Il preavviso è di trenta giorni."
    # il contesto mutato dai tool è lo stesso oggetto passato all'invoke
    assert set(context.retrieved) == {chunk.chunk_id}
    tool_outputs = [m.content for m in result["messages"] if isinstance(m, ToolMessage)]
    assert f"chunk_id: {chunk.chunk_id}" in tool_outputs[0]
    assert "SUFFICIENTE" in tool_outputs[1]
    assert "VERIFICATA" in tool_outputs[2]


def test_insufficient_coverage_leads_to_second_search_and_rejections_are_kept():
    useful = make_chunk("Il preavviso è di trenta giorni.", 0.9)
    noise = make_chunk("Menù della mensa aziendale.", 0.55)
    penalties = make_chunk("La penale è del dieci per cento.", 0.4)
    retrieval = FakeRetrievalService([useful, noise, penalties])
    validation = make_validation_service(
        grade=RelevanceGrade(
            relevant_chunk_numbers=[1],
            covers_question=False,
            missing_aspects=["penali"],
        )
    )
    context = make_context(retrieval, validation)
    script = [
        tool_call_message(
            "search_knowledge_base",
            {"query": "preavviso", "depth_search": "normal"},
            "c1",
        ),
        tool_call_message(
            "grade_retrieved_chunks", {"question": "preavviso e penali?"}, "c2"
        ),
        tool_call_message(
            "search_knowledge_base",
            {"query": "penali contratto", "depth_search": "relaxed"},
            "c3",
        ),
        tool_call_message(
            "grade_retrieved_chunks", {"question": "preavviso e penali?"}, "c3g"
        ),
        tool_call_message(
            "check_answer_grounding", {"draft_answer": "Risposta parziale."}, "c4"
        ),
        AIMessage(content="Risposta parziale."),
    ]

    result = _run(script, context)

    assert _tool_names(result).count("search_knowledge_base") == 2
    assert [call["rerank"] for call in retrieval.calls] == [True, True]
    assert noise.chunk_id in context.rejected_chunk_ids
    assert useful.chunk_id not in context.rejected_chunk_ids
    # la seconda ricerca non ripete i chunk già visti
    second_search_output = [
        m for m in result["messages"] if isinstance(m, ToolMessage)
    ][2].content
    assert str(useful.chunk_id) not in second_search_output.split("(Omessi")[0]
    assert str(penalties.chunk_id) in second_search_output


def test_search_tool_call_limit_blocks_extra_searches_but_run_continues():
    chunk = make_chunk("Testo.", 0.9)
    context = make_context(FakeRetrievalService([chunk]))
    searches = [
        tool_call_message(
            "search_knowledge_base",
            {"query": f"q{i}", "depth_search": "normal"},
            f"c{i}",
        )
        for i in range(5)
    ]
    graded = tool_call_message("grade_retrieved_chunks", {"question": "testo?"}, "gg")
    checked = tool_call_message(
        "check_answer_grounding", {"draft_answer": "fine"}, "cg"
    )
    result = _run([*searches, graded, checked, AIMessage(content="fine")], context)

    outputs = [m.content for m in result["messages"] if isinstance(m, ToolMessage)]
    assert len(outputs) == 7
    # le prime 3 chiamate vengono eseguite, le successive respinte dal middleware
    assert "chunk_id" in outputs[0]
    assert all("chunk_id" not in out for out in outputs[3:5])
    assert result["messages"][-1].content == "fine"


def test_same_compiled_agent_keeps_requests_isolated():
    agent = build_langchain_conversation_agent(
        ScriptedChatModel(
            responses=[
                tool_call_message(
                    "search_knowledge_base",
                    {"query": "a", "depth_search": "normal"},
                    "c1",
                ),
                AIMessage(content="ok"),
            ]
        )
    )
    chunk_a = make_chunk("Documento della richiesta A.", 0.9)
    ctx_a = make_context(FakeRetrievalService([chunk_a]))
    ctx_b = make_context(FakeRetrievalService([]))

    agent.invoke({"messages": [HumanMessage("a")]}, context=ctx_a)

    assert set(ctx_a.retrieved) == {chunk_a.chunk_id}
    assert ctx_b.retrieved == {}


def test_failed_grounding_is_revised_into_supported_partial_answer():
    """A broad draft with unsupported claims can be salvaged and verified."""
    from langchain_core.runnables import RunnableLambda

    from app.models.validation import GroundingVerdict
    from app.services.validation import ValidationService

    chunk = make_chunk("UNIX is an interactive multi-user operating system.", 0.9)
    draft = "Unix e multiutente e il kernel usa una tecnologia non documentata."
    corrected = "Unix e un sistema operativo interattivo e multiutente."
    verified_drafts = []

    def check(messages):
        answer = (
            messages[1][1]
            .split("Bozza di risposta:\n", 1)[1]
            .split("\n\nPassaggi:", 1)[0]
        )
        verified_drafts.append(answer)
        if answer == draft:
            return GroundingVerdict(
                grounded=False, unsupported_claims=["tecnologia non documentata"]
            )
        if answer == corrected:
            return GroundingVerdict(grounded=True, unsupported_claims=[])
        return GroundingVerdict(grounded=False, unsupported_claims=["altro"])

    validation = ValidationService(
        RunnableLambda(
            lambda messages: RelevanceGrade(
                relevant_chunk_numbers=[1], covers_question=True, missing_aspects=[]
            )
        ),
        RunnableLambda(check),
    )
    context = make_context(FakeRetrievalService([chunk]), validation)
    script = [
        tool_call_message(
            "search_knowledge_base", {"query": "unix", "depth_search": "normal"}, "sr1"
        ),
        tool_call_message(
            "grade_retrieved_chunks", {"question": "Descrivi Unix"}, "gr1"
        ),
        tool_call_message("check_answer_grounding", {"draft_answer": draft}, "ck1"),
        tool_call_message("check_answer_grounding", {"draft_answer": corrected}, "ck2"),
        AIMessage(content=corrected),
    ]

    result = _run(script, context, question="Descrivi Unix")

    checks = [
        message.content
        for message in result["messages"]
        if isinstance(message, ToolMessage) and message.name == "check_answer_grounding"
    ]
    assert len(checks) == 2
    assert checks[0].startswith("Bozza NON verificata")
    assert "risposta PARZIALE" in checks[0]
    assert checks[1].startswith("Bozza VERIFICATA")
    assert verified_drafts == [draft, corrected]
    assert result["messages"][-1].content == corrected
    assert context.verification_status == "verified"
    assert context.verified_draft == corrected


def test_unix_filesystem_log_auto_recovers_supported_partial_answer():
    """Regression for the 2026-11-03 filesystem log: relevant evidence is
    present, coverage is partial, the first draft includes an unsupported
    assertion, but a shorter answer is independently verified and returned.
    """
    from langchain_core.runnables import RunnableLambda

    from app.models.validation import GroundingVerdict, SupportedClaim
    from app.services.validation import ValidationService

    chunks = [
        make_chunk(
            "UNIX files are organized as a rooted hierarchy of directories. "
            "Each directory associates a file name with its i-number.",
            0.83,
        ),
        make_chunk(
            "An i-number identifies an i-node in the i-list. The /dev directory "
            "contains special files; mount attaches removable file systems.",
            0.74,
        ),
    ]
    drafted = (
        "UNIX usa directory gerarchiche, inode e mount. "
        "Le directory sono file speciali."
    )
    partial = (
        "UNIX organizza i file in cartelle gerarchiche. "
        "Ogni nome di file è collegato a un inode; mount collega altri filesystem."
    )
    seen_drafts = []

    def verify(messages):
        answer = (
            messages[1][1]
            .split("Bozza di risposta:\n", 1)[1]
            .split("\n\nPassaggi:", 1)[0]
        )
        seen_drafts.append(answer)
        if answer == drafted:
            return GroundingVerdict(
                grounded=False,
                unsupported_claims=["Le directory sono file speciali."],
                supported_answer=partial,
            )
        return GroundingVerdict(
            grounded=answer == partial,
            unsupported_claims=[],
            supported_claims=[
                SupportedClaim(
                    claim="Unix usa directory e mount.",
                    evidence_numbers=[1, 2],
                )
            ]
            if answer == partial
            else [],
        )

    validation = ValidationService(
        RunnableLambda(
            lambda _: RelevanceGrade(
                relevant_chunk_numbers=[1, 2],
                covers_question=False,
                missing_aspects=["gestione completa dei permessi"],
            )
        ),
        RunnableLambda(verify),
    )
    context = make_context(FakeRetrievalService(chunks), validation)
    scripted = ScriptedChatModel(
        responses=[
            tool_call_message(
                "search_knowledge_base",
                {"query": "unix filesystem", "depth_search": "normal"},
                "sr1",
            ),
            tool_call_message(
                "grade_retrieved_chunks",
                {"question": "come funziona il filesystem di unix"},
                "g1",
            ),
            tool_call_message(
                "search_knowledge_base",
                {"query": "unix inode mount", "depth_search": "relaxed"},
                "sr2",
            ),
            tool_call_message(
                "grade_retrieved_chunks",
                {"question": "come funziona il filesystem di unix"},
                "g2",
            ),
            tool_call_message(
                "check_answer_grounding", {"draft_answer": drafted}, "c1"
            ),
        ]
    )
    agent = build_langchain_conversation_agent(scripted)
    result = agent.invoke(
        {"messages": [HumanMessage("come funziona il filesystem di unix")]},
        context=context,
    )

    assert seen_drafts == [drafted, partial]
    assert result["messages"][-1].content == partial
    assert context.verification_status == "partial_verified"
    assert context.verified_draft == partial
    assert context.grounding_checks == 2
    assert context.search_count == 2
    assert len(scripted.seen_calls) == 5
    assert len(context.verified_retrieved_chunks()) == 2


def test_after_failed_check_search_is_blocked_and_final_attempt_remains():
    from langchain_core.runnables import RunnableLambda

    from app.models.validation import GroundingVerdict
    from app.services.validation import ValidationService

    chunk = make_chunk("Il filesystem ha una directory radice.", 0.9)
    initial = "La directory radice è speciale e contiene dati inventati."
    corrected = "Il filesystem ha una directory radice."
    queries = []

    def check(messages):
        draft = (
            messages[1][1]
            .split("Bozza di risposta:\n", 1)[1]
            .split("\n\nPassaggi:", 1)[0]
        )
        queries.append(draft)
        return GroundingVerdict(
            grounded=draft == corrected,
            unsupported_claims=[] if draft == corrected else ["dati inventati"],
        )

    context = make_context(
        FakeRetrievalService([chunk]),
        ValidationService(
            RunnableLambda(
                lambda _: RelevanceGrade(
                    relevant_chunk_numbers=[1], covers_question=True, missing_aspects=[]
                )
            ),
            RunnableLambda(check),
        ),
    )
    script = [
        tool_call_message(
            "search_knowledge_base",
            {"query": "filesystem", "depth_search": "normal"},
            "s1",
        ),
        tool_call_message(
            "grade_retrieved_chunks", {"question": "Come funziona il filesystem?"}, "g1"
        ),
        tool_call_message("check_answer_grounding", {"draft_answer": initial}, "c1"),
        tool_call_message(
            "search_knowledge_base",
            {"query": "another query", "depth_search": "relaxed"},
            "s2",
        ),
        tool_call_message("check_answer_grounding", {"draft_answer": corrected}, "c2"),
    ]
    result = _run(script, context, question="Come funziona il filesystem?")

    search_outputs = [
        m.content
        for m in result["messages"]
        if isinstance(m, ToolMessage) and m.name == "search_knowledge_base"
    ]
    assert len(search_outputs) == 2
    assert "fase di grounding" in search_outputs[-1]
    assert len(context.retrieval_service.calls) == 1
    assert context.grounding_checks == 2
    assert context.verified_draft == corrected
    assert result["messages"][-1].content == corrected


def test_two_failed_grounding_checks_end_agent_without_more_model_calls():
    from app.models.validation import GroundingVerdict

    chunk = make_chunk("Solo fatti supportati.", 0.9)
    context = make_context(
        FakeRetrievalService([chunk]),
        make_validation_service(
            verdict=GroundingVerdict(
                grounded=False, unsupported_claims=["non documentato"]
            )
        ),
    )
    scripted = ScriptedChatModel(
        responses=[
            tool_call_message(
                "search_knowledge_base", {"query": "x", "depth_search": "normal"}, "s1"
            ),
            tool_call_message("grade_retrieved_chunks", {"question": "domanda"}, "g1"),
            tool_call_message(
                "check_answer_grounding", {"draft_answer": "bozza scorretta 1"}, "c1"
            ),
            tool_call_message(
                "check_answer_grounding", {"draft_answer": "bozza scorretta 2"}, "c2"
            ),
        ]
    )
    result = build_langchain_conversation_agent(scripted).invoke(
        {"messages": [HumanMessage("domanda")]},
        context=context,
    )

    assert context.verification_status == "grounding_failed"
    assert context.grounding_checks == 2
    assert context.verified_draft is None
    assert len(scripted.seen_calls) == 4
    assert result["messages"][-1].content == "bozza scorretta 2"


def test_two_premature_grounding_calls_leave_budget_for_the_graded_draft():
    chunk = make_chunk("UNIX is a multi-user operating system.", 0.9)
    context = make_context(FakeRetrievalService([chunk]))
    question = "Avrei bisogno di una relazione su Unix."
    draft = "## Unix\n\nUnix è un sistema operativo multiutente."
    scripted = ScriptedChatModel(
        responses=[
            tool_call_message(
                "search_knowledge_base",
                {"query": "unix", "depth_search": "normal"},
                "s1",
            ),
            tool_call_message(
                "check_answer_grounding",
                {"draft_answer": "prima della valutazione"},
                "c1",
            ),
            tool_call_message(
                "check_answer_grounding", {"draft_answer": "ancora prematura"}, "c2"
            ),
            tool_call_message("grade_retrieved_chunks", {"question": question}, "g1"),
            tool_call_message("check_answer_grounding", {"draft_answer": draft}, "c3"),
        ]
    )
    result = build_langchain_conversation_agent(scripted).invoke(
        {"messages": [HumanMessage(question)]}, context=context
    )

    assert context.grounding_checks == 1
    assert context.verification_status == "verified"
    assert result["messages"][-1].text == draft


def test_missing_evidence_ends_without_invoking_model_again():
    context = make_context(FakeRetrievalService([]))
    scripted = ScriptedChatModel(
        responses=[
            tool_call_message(
                "search_knowledge_base",
                {"query": "unknown", "depth_search": "normal"},
                "s1",
            ),
            tool_call_message(
                "check_answer_grounding", {"draft_answer": "fatto inventato"}, "c1"
            ),
        ]
    )
    result = build_langchain_conversation_agent(scripted).invoke(
        {"messages": [HumanMessage("domanda non documentata")]}, context=context
    )

    assert context.verification_status == "insufficient_evidence"
    assert len(scripted.seen_calls) == 2
    assert "Non ho trovato passaggi sufficienti" in result["messages"][-1].content


def test_grounding_verifier_unavailable_stops_without_false_success():
    chunk = make_chunk("Il testo è documentato.", 0.9)
    context = make_context(
        FakeRetrievalService([chunk]),
        make_validation_service(verdict=RuntimeError("upstream unavailable")),
    )
    scripted = ScriptedChatModel(
        responses=[
            tool_call_message(
                "search_knowledge_base",
                {"query": "testo", "depth_search": "normal"},
                "s1",
            ),
            tool_call_message(
                "grade_retrieved_chunks", {"question": "Cosa dice il testo?"}, "g1"
            ),
            tool_call_message(
                "check_answer_grounding",
                {"draft_answer": "Il testo è documentato."},
                "c1",
            ),
        ]
    )
    result = build_langchain_conversation_agent(scripted).invoke(
        {"messages": [HumanMessage("Cosa dice il testo?")]}, context=context
    )

    assert context.verification_status == "unavailable"
    assert context.verified_draft is None
    assert len(scripted.seen_calls) == 3
    assert result["messages"][-1].content == "Il testo è documentato."


def test_last_negative_draft_supported_answer_uses_reserved_third_verification():
    """Real failure regression: the second failed draft finally proposes
    supported_answer. The server must check it before abandoning the turn.
    """
    from langchain_core.runnables import RunnableLambda

    from app.models.validation import GroundingVerdict, SupportedClaim
    from app.services.validation import ValidationService

    page_id = make_chunk(
        "Unix directory contains file names and i-numbers.", 0.91
    ).page_id
    chunk = make_chunk(
        "A directory entry associates a name and an i-number. Mount joins "
        "the removable file hierarchy to the root tree.",
        0.9,
        page_id=page_id,
    )
    first = "Le directory Unix hanno inode. Ogni directory è un file speciale."
    second = (
        "La directory associa nomi e i-number in una tabella gestita dal kernel. "
        "Mount rende visibile una gerarchia rimovibile."
    )
    proposed = (
        "Le directory Unix associano nomi e i-number. "
        "Mount integra i file dei volumi rimovibili nella gerarchia."
    )
    seen = []

    def judge(messages):
        draft = (
            messages[1][1]
            .split("Bozza di risposta:\n", 1)[1]
            .split("\n\nPassaggi:", 1)[0]
        )
        seen.append(draft)
        if draft == first:
            return GroundingVerdict(
                grounded=False, unsupported_claims=["file speciale"]
            )
        if draft == second:
            return GroundingVerdict(
                grounded=False,
                unsupported_claims=["tabella gestita dal kernel"],
                supported_answer=proposed,
            )
        return GroundingVerdict(
            grounded=draft == proposed,
            unsupported_claims=[] if draft == proposed else ["unexpected draft"],
            supported_claims=[
                SupportedClaim(
                    claim="Unix usa directory e mount.", evidence_numbers=[1]
                )
            ]
            if draft == proposed
            else [],
        )

    validation = ValidationService(
        RunnableLambda(
            lambda _: RelevanceGrade(
                relevant_chunk_numbers=[1],
                covers_question=False,
                missing_aspects=["protezione"],
            )
        ),
        RunnableLambda(judge),
    )
    context = make_context(FakeRetrievalService([chunk]), validation)
    model = ScriptedChatModel(
        responses=[
            tool_call_message(
                "search_knowledge_base",
                {"query": "Unix filesystem", "depth_search": "normal"},
                "s1",
            ),
            tool_call_message(
                "grade_retrieved_chunks",
                {
                    "question": "Come funziona il filesystem di Unix?",
                    "chunk_ids": [str(page_id)],
                },
                "g1",
            ),
            tool_call_message("check_answer_grounding", {"draft_answer": first}, "c1"),
            tool_call_message("check_answer_grounding", {"draft_answer": second}, "c2"),
        ]
    )
    result = build_langchain_conversation_agent(model).invoke(
        {"messages": [HumanMessage("come funziona il filesystem di unix")]},
        context=context,
    )

    assert seen == [first, second, proposed]
    assert len(model.seen_calls) == 4
    assert context.grounding_submissions == 2
    assert context.grounding_checks == 3
    assert context.verification_status == "partial_verified"
    assert result["messages"][-1].content == proposed
    assert [c.chunk_id for c in context.verified_retrieved_chunks()] == [chunk.chunk_id]


def test_negative_reserved_third_verification_cannot_return_proposed_answer():
    from langchain_core.runnables import RunnableLambda

    from app.models.validation import GroundingVerdict
    from app.services.validation import ValidationService

    proposed = "Risposta ancora non verificata."
    judge_calls = []

    def judge(messages):
        judge_calls.append(messages[1][1])
        if len(judge_calls) == 2:
            return GroundingVerdict(
                grounded=False,
                unsupported_claims=["non supportato"],
                supported_answer=proposed,
            )
        return GroundingVerdict(grounded=False, unsupported_claims=["non supportato"])

    chunk = make_chunk("UNIX has directories and special files.", 0.8)
    context = make_context(
        FakeRetrievalService([chunk]),
        ValidationService(
            RunnableLambda(
                lambda _: RelevanceGrade(
                    relevant_chunk_numbers=[1], covers_question=True, missing_aspects=[]
                )
            ),
            RunnableLambda(judge),
        ),
    )
    model = ScriptedChatModel(
        responses=[
            tool_call_message(
                "search_knowledge_base",
                {"query": "unix", "depth_search": "normal"},
                "s1",
            ),
            tool_call_message(
                "grade_retrieved_chunks", {"question": "Come funziona Unix?"}, "g1"
            ),
            tool_call_message(
                "check_answer_grounding", {"draft_answer": "prima bozza"}, "c1"
            ),
            tool_call_message(
                "check_answer_grounding", {"draft_answer": "seconda bozza"}, "c2"
            ),
        ]
    )
    result = build_langchain_conversation_agent(model).invoke(
        {"messages": [HumanMessage("Come funziona Unix?")]}, context=context
    )

    assert len(judge_calls) == 3
    assert context.grounding_submissions == 2
    assert context.grounding_checks == 3
    assert context.verified_draft is None
    assert context.verification_status == "grounding_failed"
    assert len(model.seen_calls) == 4
    assert result["messages"][-1].content == "seconda bozza"
