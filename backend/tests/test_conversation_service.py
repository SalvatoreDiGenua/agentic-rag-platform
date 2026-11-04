from datetime import datetime, timezone
from uuid import uuid4

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.models.agent_runtime import AgentRuntime
from app.models.conversation import ConversationMessage
from app.services.conversation import ConversationService
from tests.helpers import make_chunk, make_context


class FakeConversationRepository:
    def __init__(self, history=None):
        self.messages = list(history or [])

    def add_message(self, conversation_id, message):
        saved = message.model_copy(update={"id": uuid4(), "created_at": datetime.now(timezone.utc)})
        self.messages.append(saved)
        return saved

    def get_messages(self, conversation_id):
        return list(self.messages)


class FakeAgent:
    def __init__(self, messages):
        self.messages = messages
        self.received = None

    def invoke(self, input, config=None, **kwargs):
        self.received = input["messages"]
        return {"messages": self.messages}


def _message(role, content, conversation_id):
    return ConversationMessage(
        id=uuid4(), conversation_id=conversation_id, role=role, content=content,
        resources=[], created_at=datetime.now(timezone.utc),
    )


def test_rejected_chunks_are_not_saved_as_resources():
    conversation_id = uuid4()
    good, bad = make_chunk("utile", 0.9), make_chunk("rumore", 0.5)
    context = make_context()
    context.rejected_chunk_ids.add(bad.chunk_id)
    agent = FakeAgent(
        [
            AIMessage(content="", tool_calls=[{"name": "search_knowledge_base", "args": {}, "id": "1", "type": "tool_call"}]),
            ToolMessage(content="...", tool_call_id="1", artifact=[good, bad]),
            AIMessage(content="Risposta finale"),
        ]
    )
    service = ConversationService(
        repository=FakeConversationRepository(),
        agent=AgentRuntime(agent=agent, context=context),  # type: ignore[arg-type]
    )

    _, assistant = service.add_message_with_agent(conversation_id, "domanda")

    assert assistant.content == "Risposta finale"
    assert [r.chunk_id for r in assistant.resources] == [good.chunk_id]


def test_history_window_keeps_last_messages_and_starts_with_user():
    conversation_id = uuid4()
    history = []
    for i in range(10):  # u0 a0 u1 a1 ... u4 a4
        history.append(_message("user" if i % 2 == 0 else "assistant", f"m{i}", conversation_id))
    agent = FakeAgent([AIMessage(content="ok")])
    service = ConversationService(
        repository=FakeConversationRepository(history),
        agent=AgentRuntime(agent=agent, context=make_context()),  # type: ignore[arg-type]
        history_window=4,
    )

    service.add_message_with_agent(conversation_id, "nuova domanda")

    # storia = m0..m9 + nuovo messaggio utente (11 totali): finestra di 4 = m8(user) m9(assistant) nuova...
    contents = [m.content for m in agent.received]
    assert contents[0] != "m9"  # non può iniziare con un messaggio dell'assistente
    assert isinstance(agent.received[0], HumanMessage)
    assert contents[-1] == "nuova domanda"
    assert len(contents) <= 4


def test_unverified_agent_answer_is_saved_with_status_and_without_sources():
    conversation_id = uuid4()
    chunk = make_chunk("Il preavviso è di trenta giorni.", 0.9)
    context = make_context()
    context.register([chunk])
    agent = FakeAgent([
        AIMessage(content="La risposta è sessanta giorni."),
    ])
    service = ConversationService(
        repository=FakeConversationRepository(),
        agent=AgentRuntime(agent=agent, context=context),
    )

    _, assistant = service.add_message_with_agent(conversation_id, "Qual è il preavviso?")

    assert assistant.content == "La risposta è sessanta giorni."
    assert assistant.verification_status == "missing"
    assert assistant.resources == []


def test_successful_grounding_persists_only_verified_retrieved_chunks():
    conversation_id = uuid4()
    good, noise = make_chunk("Il preavviso è di trenta giorni.", 0.9), make_chunk("Mensa.", 0.5)
    draft = "Il preavviso è di trenta giorni."
    context = make_context()
    context.register([good, noise])
    context.rejected_chunk_ids.add(noise.chunk_id)
    context.mark_verified(draft, [good])
    agent = FakeAgent([
        AIMessage(
            content="",
            tool_calls=[{
                "name": "check_answer_grounding",
                "args": {"draft_answer": draft},
                "id": "check1",
                "type": "tool_call",
            }],
        ),
        ToolMessage(
            content="Bozza VERIFICATA: ogni affermazione è supportata.",
            tool_call_id="check1",
            name="check_answer_grounding",
        ),
        AIMessage(content=draft),
    ])
    service = ConversationService(
        repository=FakeConversationRepository(),
        agent=AgentRuntime(agent=agent, context=context),
    )

    _, assistant = service.add_message_with_agent(conversation_id, "Qual è il preavviso?")

    assert assistant.content == draft
    assert [chunk.chunk_id for chunk in assistant.resources] == [good.chunk_id]


def test_empty_search_cannot_return_unsupported_answer():
    conversation_id = uuid4()
    context = make_context()
    context.search_attempted = True
    agent = FakeAgent([AIMessage(content="Il preavviso è di sessanta giorni.")])
    service = ConversationService(
        repository=FakeConversationRepository(),
        agent=AgentRuntime(agent=agent, context=context),
    )

    _, assistant = service.add_message_with_agent(conversation_id, "Qual è il preavviso?")

    assert context.verification_status == "insufficient_evidence"
    assert assistant.resources == []
    assert "Non ho trovato passaggi sufficienti" in assistant.content


def test_service_returns_verified_draft_if_model_stops_after_check_tool():
    conversation_id = uuid4()
    context = make_context()
    chunk = make_chunk("Unix is an interactive operating system.", 0.9)
    context.register([chunk])
    context.mark_verified("Unix e un sistema operativo interattivo.", [chunk])
    draft = context.verified_draft
    agent = FakeAgent([
        AIMessage(content="", tool_calls=[{
            "name": "check_answer_grounding",
            "args": {"draft_answer": draft},
            "id": "g1",
            "type": "tool_call",
        }]),
        ToolMessage(
            content="Bozza VERIFICATA: ogni affermazione e supportata.",
            name="check_answer_grounding",
            tool_call_id="g1",
        ),
    ])
    service = ConversationService(
        repository=FakeConversationRepository(),
        agent=AgentRuntime(agent=agent, context=context),
    )

    _, assistant = service.add_message_with_agent(conversation_id, "Cosa e Unix?")

    assert assistant.content == draft
    assert [resource.chunk_id for resource in assistant.resources] == [chunk.chunk_id]
    assert context.verification_status == "verified"


def test_service_never_persists_an_empty_agent_response():
    conversation_id = uuid4()
    context = make_context()
    service = ConversationService(
        repository=FakeConversationRepository(),
        agent=AgentRuntime(agent=FakeAgent([AIMessage(content="")]), context=context),
    )

    _, assistant = service.add_message_with_agent(conversation_id, "ciao")

    assert assistant.content.strip()
    assert context.verification_status == "empty_response"


def test_service_uses_verified_draft_when_final_answer_changes():
    conversation_id = uuid4()
    context = make_context()
    chunk = make_chunk("Unix is a multi-user operating system.", 0.9)
    context.register([chunk])
    draft = "Unix e multiutente."
    context.mark_verified(draft, [chunk])
    agent = FakeAgent([
        AIMessage(content="", tool_calls=[{
            "name": "check_answer_grounding",
            "args": {"draft_answer": draft},
            "id": "g1", "type": "tool_call",
        }]),
        ToolMessage(
            content="Bozza VERIFICATA: ogni affermazione e supportata.",
            name="check_answer_grounding", tool_call_id="g1",
        ),
        AIMessage(content="Unix e multiutente e include funzionalita non documentate."),
    ])
    service = ConversationService(
        repository=FakeConversationRepository(),
        agent=AgentRuntime(agent=agent, context=context),
    )

    _, assistant = service.add_message_with_agent(conversation_id, "Parlami di Unix")

    assert assistant.content == draft
    assert context.verification_status == "verified"
    assert [r.chunk_id for r in assistant.resources] == [chunk.chunk_id]


def test_partial_verified_answer_and_resources_are_saved_without_rewriting():
    conversation_id = uuid4()
    evidence = make_chunk("Unix has a hierarchical file system.", 0.9)
    context = make_context()
    context.register([evidence])
    context.record_coverage(covers_question=False, missing_aspects=["permessi"])
    context.mark_verified("Unix usa cartelle gerarchiche.", [evidence])
    service = ConversationService(
        repository=FakeConversationRepository(),
        agent=AgentRuntime(agent=FakeAgent([AIMessage(content="Testo NON verificato")]), context=context),
    )

    _, assistant = service.add_message_with_agent(conversation_id, "filesystem unix")

    assert assistant.content == "Unix usa cartelle gerarchiche."
    assert context.verification_status == "partial_verified"
    assert [r.chunk_id for r in assistant.resources] == [evidence.chunk_id]


def test_negative_grounding_is_not_confused_with_missing_evidence():
    conversation_id = uuid4()
    evidence = make_chunk("UNIX has directories.", 0.9)
    context = make_context()
    context.register([evidence])
    context.grounding_checks = 2
    context.mark_verification_failed("grounding_failed")
    service = ConversationService(
        repository=FakeConversationRepository(),
        agent=AgentRuntime(agent=FakeAgent([AIMessage(content="bozza non verificata")]), context=context),
    )

    _, assistant = service.add_message_with_agent(conversation_id, "filesystem unix")

    assert context.verification_status == "grounding_failed"
    assert assistant.resources == []
    assert assistant.content == "bozza non verificata"
    assert assistant.verification_status == "grounding_failed"
