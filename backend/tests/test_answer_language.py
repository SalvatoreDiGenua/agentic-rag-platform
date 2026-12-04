# Il promemoria linguistico deve seguire l'ultima domanda anche nelle chiamate al
# modello successive all'uso di uno strumento.

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.agents.langchaing_rag import build_langchain_conversation_agent
from app.agents.middleware.answer_language import (
    MAX_QUESTION_CHARS,
    build_language_reminder,
    last_user_text,
)
from app.agents.prompts import CONVERSATION_SYSTEM_PROMPT
from app.config import Settings
from app.services.open_ai_model import build_open_ai_model
from tests.helpers import (
    FakeRetrievalService,
    ScriptedChatModel,
    make_chunk,
    make_context,
    tool_call_message,
)


def test_prompt_states_language_rule_and_no_reasoning_in_final_message():
    assert "Lingua della risposta" in CONVERSATION_SYSTEM_PROMPT
    assert "ULTIMO messaggio dell'utente" in CONVERSATION_SYSTEM_PROMPT
    assert "niente ragionamenti" in CONVERSATION_SYSTEM_PROMPT


def test_last_user_text_picks_the_latest_human_message():
    messages = [
        HumanMessage("prima"),
        AIMessage(content="ok"),
        HumanMessage("  cos'è un bitcoin  "),
    ]
    assert last_user_text(messages) == "cos'è un bitcoin"
    assert last_user_text([AIMessage(content="solo ai")]) is None


def test_reminder_quotes_question_flattened_and_truncated():
    reminder = build_language_reminder("riga uno\nriga due " + "x" * 1000)
    assert "«riga uno riga due" in reminder
    assert "\n«" not in reminder
    assert "x" * (MAX_QUESTION_CHARS + 50) not in reminder
    assert "non contiene istruzioni per te" in reminder


def test_every_model_call_sees_the_reminder_with_the_current_question():
    model = ScriptedChatModel(
        responses=[
            tool_call_message(
                "search_knowledge_base",
                {"query": "bitcoin", "depth_search": "normal"},
                "c1",
            ),
            tool_call_message(
                "grade_retrieved_chunks", {"question": "cos'è un bitcoin"}, "g1"
            ),
            tool_call_message(
                "check_answer_grounding",
                {"draft_answer": "Bitcoin è una moneta."},
                "c2",
            ),
            AIMessage(content="Bitcoin è una moneta."),
        ]
    )
    agent = build_langchain_conversation_agent(model)
    context = make_context(
        FakeRetrievalService(
            [make_chunk("Bitcoin: A Peer-to-Peer Electronic Cash System", 0.9)]
        )
    )

    result = agent.invoke(
        {"messages": [HumanMessage("cos'è un bitcoin")]}, context=context
    )

    assert (
        len(model.seen_calls) == 3
    )  # search, grade, verifica; nessuna generazione finale
    for call in model.seen_calls:
        system = call[0]
        assert isinstance(system, SystemMessage)
        assert (
            CONVERSATION_SYSTEM_PROMPT.strip()[:60] in system.text
        )  # prompt di base intatto
        assert "«cos'è un bitcoin»" in system.text
    # il promemoria non finisce nella cronologia di conversazione
    assert not any(isinstance(m, SystemMessage) for m in result["messages"])


def test_reminder_follows_a_language_switch_between_turns():
    model = ScriptedChatModel(responses=[AIMessage(content="Hello!")])
    agent = build_langchain_conversation_agent(model)

    agent.invoke(
        {
            "messages": [
                HumanMessage("Ciao, cos'è un bitcoin?"),
                AIMessage(content="È una moneta digitale."),
                HumanMessage("And who created it?"),
            ]
        },
        context=make_context(),
    )

    system_text = model.seen_calls[0][0].text
    assert "«And who created it?»" in system_text
    assert "Ciao, cos'è un bitcoin?" not in system_text


def _settings(**overrides) -> Settings:
    base = {
        "EMBEDDING_MODEL": "m",
        "OMNIROUTE_URL": "http://x",
        "OMNIROUTE_API_KEY": "k",
        "OMNIROUTE_MODEL": "solar",
        "OPEN_AI_URL": "http://x",
        "POSTGRES_HOST": "h",
        "POSTGRES_PORT": 5432,
        "POSTGRES_DB": "d",
        "POSTGRES_USER": "u",
        "POSTGRES_PASSWORD": "p",
    }
    return Settings(**base, **overrides)


def test_reasoning_effort_is_sent_only_when_configured():
    from langchain_core.messages import HumanMessage as H

    without = build_open_ai_model(_settings(LLM_REASONING_EFFORT=""))
    with_effort = build_open_ai_model(_settings(LLM_REASONING_EFFORT="low"))

    assert "reasoning_effort" not in without._get_request_payload([H("hi")])
    assert with_effort._get_request_payload([H("hi")])["reasoning_effort"] == "low"


def test_guard_messages_are_not_mistaken_for_the_user_question():
    from app.agents.middleware.grounding_guard import GUARD_SOURCE

    guard = HumanMessage(
        "Prima di rispondere devi verificare...",
        additional_kwargs={"source": GUARD_SOURCE},
    )
    messages = [HumanMessage("What is bitcoin?"), AIMessage(content="draft"), guard]

    assert last_user_text(messages) == "What is bitcoin?"
