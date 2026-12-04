# La sintesi al limite di esecuzione usa le prove già valutate. Senza una bozza non si
# espongono estratti al posto della risposta.

from langchain_core.messages import AIMessage, HumanMessage

from app.agents.langchaing_rag import build_langchain_conversation_agent
from app.agents.middleware.grounding_guard import MAX_MODEL_CALLS_PER_RUN
from app.agents.partial_response import best_effort_document_response
from tests.helpers import ScriptedChatModel, make_chunk, make_context, tool_call_message


def test_runaway_tools_end_with_a_synthesis_of_graded_evidence():
    context = make_context()
    chunk = make_chunk("Il documento tratta di sistemi operativi.")
    pending = make_chunk("Testo ancora da valutare.")
    context.register([chunk, pending])
    context.require_grading([pending])
    answer = "I documenti descrivono i sistemi operativi."
    model = ScriptedChatModel(
        responses=[
            *[
                tool_call_message("list_documents", {}, f"loop{i}")
                for i in range(MAX_MODEL_CALLS_PER_RUN)
            ],
            AIMessage(content=answer),
        ]
    )
    result = build_langchain_conversation_agent(model).invoke(
        {"messages": [HumanMessage("Fornisci una panoramica degli argomenti")]},
        context=context,
    )
    final = result["messages"][-1]
    assert isinstance(final, AIMessage) and not final.tool_calls
    assert len(model.seen_calls) == MAX_MODEL_CALLS_PER_RUN + 1
    assert final.text == answer
    assert best_effort_document_response(context, final.text) == answer
    assert context.verification_status == "execution_limit_reached"
    synthesis_input = model.seen_calls[-1][-1].text
    assert chunk.text in synthesis_input
    assert pending.text not in synthesis_input


def test_missing_draft_never_returns_document_excerpts():
    context = make_context()
    good, rejected, pending = [
        make_chunk(text) for text in ("utile", "scartato", "non valutato")
    ]
    context.register([good, rejected, pending])
    context.rejected_chunk_ids.add(rejected.chunk_id)
    context.require_grading([pending])
    response = best_effort_document_response(context)
    assert "riprova" in response.lower()
    assert "utile" not in response
    assert "scartato" not in response
    assert "non valutato" not in response


def test_partial_response_without_evidence_explains_missing_information():
    assert "Non ho trovato passaggi sufficienti" in best_effort_document_response(
        make_context()
    )
