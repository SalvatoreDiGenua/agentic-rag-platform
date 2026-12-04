# I casi di concorrenza fissano il punto in cui si legge la cronologia. I casi di
# grounding verificano quali fonti vengono salvate con il messaggio finale.

from datetime import UTC, datetime
from uuid import uuid4

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.models.agent_runtime import AgentRuntime
from app.models.conversation import ConversationMessage
from app.models.query_understanding import QueryInterpretation, QueryVariant
from app.services.conversation import ConversationService
from tests.helpers import (
    FakeConversationRepository,
    ScriptedChatModel,
    make_chunk,
    make_context,
    tool_call_message,
)


class FakeAgent:
    def __init__(self, messages):
        self.messages = messages
        self.received = None

    def invoke(self, input, config=None, **kwargs):
        self.received = input["messages"]
        return {"messages": self.messages}


def _message(role, content, conversation_id):
    return ConversationMessage(
        id=uuid4(),
        conversation_id=conversation_id,
        role=role,
        content=content,
        resources=[],
        created_at=datetime.now(UTC),
    )


def test_start_turn_binds_original_conversation_and_last_four_prior_messages():
    conversation_id = uuid4()
    history = [
        _message("user" if n % 2 == 0 else "assistant", str(n), conversation_id)
        for n in range(6)
    ]
    context = make_context()
    service = ConversationService(
        FakeConversationRepository(history),
        AgentRuntime(FakeAgent([AIMessage("Certo.")]), context),
    )
    service.add_message_with_agent(conversation_id, "riprova")
    assert context.conversation_id == conversation_id
    assert context.original_question == "riprova"
    assert [message.text for message in context.prior_messages] == ["2", "3", "4", "5"]


def test_start_turn_excludes_a_concurrent_question_after_its_own_message():
    conversation_id = uuid4()

    # La seconda domanda compare dopo il salvataggio della prima per simulare un turno
    # concorrente nella stessa conversazione.
    class InterleavedRepository(FakeConversationRepository):
        def get_messages(self, conversation_id):
            return [
                *super().get_messages(conversation_id),
                _message("user", "Una seconda richiesta", conversation_id),
            ]

    history = [_message("user", "Contesto", conversation_id)]
    context = make_context()
    agent = FakeAgent([AIMessage("Risposta.")])
    service = ConversationService(
        InterleavedRepository(history), AgentRuntime(agent, context)
    )

    saved, _ = service.add_message_with_agent(
        conversation_id, "La domanda di questo turno"
    )

    assert [message.text for message in agent.received] == ["Contesto", saved.content]
    assert [message.text for message in context.prior_messages] == ["Contesto"]


def test_ambiguous_search_persists_clarification_without_insufficiency():
    context = make_context()
    context.search_attempted = True
    context.policy_stop_reason = "ambiguous"
    context.interpretation = QueryInterpretation(
        standalone_question="Quale?",
        primary=QueryVariant(query="query"),
        clarification_question="Quale intendi?",
    )
    service = ConversationService(
        FakeConversationRepository(),
        AgentRuntime(FakeAgent([AIMessage("altro")]), context),
    )
    _, response = service.add_message_with_agent(uuid4(), "Quale?")
    assert response.content == "Quale intendi?"
    assert response.verification_status == "not_required"
    assert response.resources == []


def test_tool_activity_is_yielded_before_completion_and_saved_with_the_answer():
    from app.agents.langchaing_rag import build_langchain_conversation_agent

    repository = FakeConversationRepository()
    model = ScriptedChatModel(
        responses=[
            tool_call_message("list_documents", {}, "list-1"),
            AIMessage(content="Risposta finale"),
        ]
    )
    service = ConversationService(
        repository=repository,
        agent=AgentRuntime(build_langchain_conversation_agent(model), make_context()),
    )

    stream = service.stream_message_with_agent(uuid4(), "Quali documenti ci sono?")
    started = next(stream)
    assert (started.call_id, started.name, started.status) == (
        "list-1",
        "list_documents",
        "running",
    )
    finished = next(stream)
    assert finished.call_id == started.call_id
    assert finished.status == "success"
    assert "knowledge base è vuota" in finished.result
    assert [message.role for message in repository.messages] == ["user"]
    _, assistant = next(stream)
    assert assistant.content == "Risposta finale"
    assert repository.messages[-1].tool_activity == [finished]


def test_grounding_activity_keeps_the_verdict_and_excludes_the_draft():
    conversation_id = uuid4()
    draft = "Bozza privata con affermazioni non verificate"
    agent = FakeAgent(
        [
            tool_call_message(
                "check_answer_grounding", {"draft_answer": draft}, "grounding"
            ),
            ToolMessage(
                content=f"Bozza NON verificata.\n{draft}", tool_call_id="grounding"
            ),
            AIMessage(content="Risposta finale"),
        ]
    )
    service = ConversationService(
        repository=FakeConversationRepository(),
        agent=AgentRuntime(agent, make_context()),
    )

    _, assistant = service.add_message_with_agent(conversation_id, "domanda")
    assert assistant.tool_activity[0].result == "Bozza non verificata."
    assert draft not in assistant.model_dump_json()


def test_rejected_chunks_are_not_saved_as_resources():
    conversation_id = uuid4()
    good, bad = make_chunk("utile", 0.9), make_chunk("rumore", 0.5)
    context = make_context()
    context.rejected_chunk_ids.add(bad.chunk_id)
    agent = FakeAgent(
        [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "search_knowledge_base",
                        "args": {},
                        "id": "1",
                        "type": "tool_call",
                    }
                ],
            ),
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
        history.append(
            _message("user" if i % 2 == 0 else "assistant", f"m{i}", conversation_id)
        )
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
    agent = FakeAgent(
        [
            AIMessage(content="La risposta è sessanta giorni."),
        ]
    )
    service = ConversationService(
        repository=FakeConversationRepository(),
        agent=AgentRuntime(agent=agent, context=context),
    )

    _, assistant = service.add_message_with_agent(
        conversation_id, "Qual è il preavviso?"
    )

    assert assistant.content == "La risposta è sessanta giorni."
    assert assistant.verification_status == "missing"
    assert assistant.resources == []


def test_successful_grounding_persists_only_verified_retrieved_chunks():
    conversation_id = uuid4()
    good, noise = (
        make_chunk("Il preavviso è di trenta giorni.", 0.9),
        make_chunk("Mensa.", 0.5),
    )
    draft = "Il preavviso è di trenta giorni."
    context = make_context()
    context.register([good, noise])
    context.rejected_chunk_ids.add(noise.chunk_id)
    context.mark_verified(draft, [good])
    agent = FakeAgent(
        [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "check_answer_grounding",
                        "args": {"draft_answer": draft},
                        "id": "check1",
                        "type": "tool_call",
                    }
                ],
            ),
            ToolMessage(
                content="Bozza VERIFICATA: ogni affermazione è supportata.",
                tool_call_id="check1",
                name="check_answer_grounding",
            ),
            AIMessage(content=draft),
        ]
    )
    service = ConversationService(
        repository=FakeConversationRepository(),
        agent=AgentRuntime(agent=agent, context=context),
    )

    _, assistant = service.add_message_with_agent(
        conversation_id, "Qual è il preavviso?"
    )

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

    _, assistant = service.add_message_with_agent(
        conversation_id, "Qual è il preavviso?"
    )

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
    agent = FakeAgent(
        [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "check_answer_grounding",
                        "args": {"draft_answer": draft},
                        "id": "g1",
                        "type": "tool_call",
                    }
                ],
            ),
            ToolMessage(
                content="Bozza VERIFICATA: ogni affermazione e supportata.",
                name="check_answer_grounding",
                tool_call_id="g1",
            ),
        ]
    )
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
    agent = FakeAgent(
        [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "check_answer_grounding",
                        "args": {"draft_answer": draft},
                        "id": "g1",
                        "type": "tool_call",
                    }
                ],
            ),
            ToolMessage(
                content="Bozza VERIFICATA: ogni affermazione e supportata.",
                name="check_answer_grounding",
                tool_call_id="g1",
            ),
            AIMessage(
                content="Unix e multiutente e include funzionalita non documentate."
            ),
        ]
    )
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
        agent=AgentRuntime(
            agent=FakeAgent([AIMessage(content="Testo NON verificato")]),
            context=context,
        ),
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
        agent=AgentRuntime(
            agent=FakeAgent([AIMessage(content="bozza non verificata")]),
            context=context,
        ),
    )

    _, assistant = service.add_message_with_agent(conversation_id, "filesystem unix")

    assert context.verification_status == "grounding_failed"
    assert assistant.resources == []
    assert assistant.content == "bozza non verificata"
    assert assistant.verification_status == "grounding_failed"
