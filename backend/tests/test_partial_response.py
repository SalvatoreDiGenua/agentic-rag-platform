from langchain_core.messages import AIMessage, HumanMessage

from app.agents.conversational_rag import build_conversation_agent, MAX_MODEL_CALLS_PER_RUN
from app.agents.partial_response import partial_document_response
from tests.helpers import make_context, make_chunk, ScriptedChatModel, tool_call_message


def test_runaway_tools_end_with_markdown_and_available_evidence():
    context = make_context()
    chunk = make_chunk("Il documento tratta di sistemi operativi.")
    context.register([chunk])
    model = ScriptedChatModel(responses=[
        tool_call_message("list_documents", {}, f"loop{i}")
        for i in range(MAX_MODEL_CALLS_PER_RUN + 3)
    ])
    result = build_conversation_agent(model).invoke(
        {"messages": [HumanMessage("Fornisci una panoramica degli argomenti")]},
        context=context,
    )
    final = result["messages"][-1]
    assert isinstance(final, AIMessage) and not final.tool_calls
    assert len(model.seen_calls) == MAX_MODEL_CALLS_PER_RUN
    assert "Risposta parziale" in final.text
    assert "## Informazioni dai documenti" in final.text
    assert chunk.text in final.text


def test_partial_response_excludes_rejected_and_ungraded_sources():
    context = make_context()
    good, rejected, pending = [make_chunk(text) for text in ("utile", "scartato", "non valutato")]
    context.register([good, rejected, pending])
    context.rejected_chunk_ids.add(rejected.chunk_id)
    context.require_grading([pending])
    response = partial_document_response(context)
    assert "> utile" in response
    assert "scartato" not in response
    assert "non valutato" not in response


def test_partial_response_without_evidence_explains_missing_information():
    assert "Non ho trovato passaggi sufficienti" in partial_document_response(make_context())
