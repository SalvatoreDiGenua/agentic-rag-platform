"""Test del flusso completo con il VERO grafo dell'agent (create_agent + middleware
+ tool), ma con un modello finto che recita una sequenza di tool call."""
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.agents.conversational_rag import (
    MAX_MODEL_CALLS_PER_RUN,
    build_conversation_agent,
)
from app.models.validation import RelevanceGrade
from tests.helpers import (
    FakeRetrievalService,
    ScriptedChatModel,
    make_chunk,
    make_context,
    make_validation_service,
    tool_call_message,
)


def _run(script, context, question="Qual è il preavviso?"):
    agent = build_conversation_agent(ScriptedChatModel(responses=script))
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
        tool_call_message("search_knowledge_base", {"query": "preavviso", "depth_search": "normal"}, "c1"),
        tool_call_message("grade_retrieved_chunks", {"question": "Qual è il preavviso?"}, "c2"),
        tool_call_message("check_answer_grounding", {"draft_answer": "Il preavviso è di trenta giorni."}, "c3"),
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
            relevant_chunk_numbers=[1], covers_question=False, missing_aspects=["penali"]
        )
    )
    context = make_context(retrieval, validation)
    script = [
        tool_call_message("search_knowledge_base", {"query": "preavviso", "depth_search": "normal"}, "c1"),
        tool_call_message("grade_retrieved_chunks", {"question": "preavviso e penali?"}, "c2"),
        tool_call_message("search_knowledge_base", {"query": "penali contratto", "depth_search": "relaxed"}, "c3"),
        tool_call_message("check_answer_grounding", {"draft_answer": "Risposta parziale."}, "c4"),
        AIMessage(content="Risposta parziale."),
    ]

    result = _run(script, context)

    assert _tool_names(result).count("search_knowledge_base") == 2
    assert [call["rerank"] for call in retrieval.calls] == [True, True]
    assert noise.chunk_id in context.rejected_chunk_ids
    assert useful.chunk_id not in context.rejected_chunk_ids
    # la seconda ricerca non ripete i chunk già visti
    second_search_output = [m for m in result["messages"] if isinstance(m, ToolMessage)][2].content
    assert str(useful.chunk_id) not in second_search_output.split("(Omessi")[0]
    assert str(penalties.chunk_id) in second_search_output


def test_search_tool_call_limit_blocks_extra_searches_but_run_continues():
    chunk = make_chunk("Testo.", 0.9)
    context = make_context(FakeRetrievalService([chunk]))
    searches = [
        tool_call_message("search_knowledge_base", {"query": f"q{i}", "depth_search": "normal"}, f"c{i}")
        for i in range(5)
    ]
    checked = tool_call_message("check_answer_grounding", {"draft_answer": "fine"}, "cg")
    result = _run([*searches, checked, AIMessage(content="fine")], context)

    outputs = [m.content for m in result["messages"] if isinstance(m, ToolMessage)]
    assert len(outputs) == 6
    # le prime 3 chiamate vengono eseguite, le successive respinte dal middleware
    assert "chunk_id" in outputs[0]
    assert all("chunk_id" not in out for out in outputs[3:5])
    assert result["messages"][-1].content == "fine"


def test_model_call_limit_ends_runaway_loops():
    context = make_context()
    loop = [tool_call_message("list_documents", {}, f"c{i}") for i in range(MAX_MODEL_CALLS_PER_RUN + 5)]

    result = _run(loop, context)

    final = result["messages"][-1]
    assert isinstance(final, AIMessage) and not final.tool_calls
    assert len([m for m in result["messages"] if isinstance(m, AIMessage)]) <= MAX_MODEL_CALLS_PER_RUN + 1


def test_same_compiled_agent_keeps_requests_isolated():
    agent = build_conversation_agent(
        ScriptedChatModel(
            responses=[
                tool_call_message("search_knowledge_base", {"query": "a", "depth_search": "normal"}, "c1"),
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
    from app.services.validation import ValidationService
    from app.models.validation import GroundingVerdict

    chunk = make_chunk("UNIX is an interactive multi-user operating system.", 0.9)
    draft = "Unix e multiutente e il kernel usa una tecnologia non documentata."
    corrected = "Unix e un sistema operativo interattivo e multiutente."
    verified_drafts = []

    def check(messages):
        answer = messages[1][1].split("Bozza di risposta:\\n", 1)[1].split("\\n\\nPassaggi:", 1)[0]
        verified_drafts.append(answer)
        if answer == draft:
            return GroundingVerdict(
                grounded=False, unsupported_claims=["tecnologia non documentata"]
            )
        if answer == corrected:
            return GroundingVerdict(grounded=True, unsupported_claims=[])
        return GroundingVerdict(grounded=False, unsupported_claims=["altro"])

    validation = ValidationService(
        RunnableLambda(lambda messages: RelevanceGrade(
            relevant_chunk_numbers=[1], covers_question=True, missing_aspects=[]
        )),
        RunnableLambda(check),
    )
    context = make_context(FakeRetrievalService([chunk]), validation)
    script = [
        tool_call_message(
            "search_knowledge_base",
            {"query": "unix", "depth_search": "normal"}, "sr1"
        ),
        tool_call_message(
            "grade_retrieved_chunks", {"question": "Descrivi Unix"}, "gr1"
        ),
        tool_call_message(
            "check_answer_grounding", {"draft_answer": draft}, "ck1"
        ),
        tool_call_message(
            "check_answer_grounding", {"draft_answer": corrected}, "ck2"
        ),
        AIMessage(content=corrected),
    ]

    result = _run(script, context, question="Descrivi Unix")

    checks = [
        message.content for message in result["messages"]
        if isinstance(message, ToolMessage)
        and message.name == "check_answer_grounding"
    ]
    assert len(checks) == 2
    assert checks[0].startswith("Bozza NON verificata")
    assert "risposta PARZIALE" in checks[0]
    assert checks[1].startswith("Bozza VERIFICATA")
    assert verified_drafts == [draft, corrected]
    assert result["messages"][-1].content == corrected
    assert context.verification_status == "verified"
    assert context.verified_draft == corrected
