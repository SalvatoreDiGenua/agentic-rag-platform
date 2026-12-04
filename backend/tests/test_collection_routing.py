# La prima domanda usa i metadati per proporre una collezione. Nei casi ambigui o con
# una scelta non più valida, l'utente deve poter scegliere esplicitamente.

"""First-question routing uses metadata only and fails closed on uncertainty."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from langchain_core.runnables import RunnableLambda
from pydantic import ValidationError

from app.models.collection_routing import CollectionRoutingCandidate
from app.models.conversation import Conversation
from app.models.conversation_start import StartConversationRequest
from app.repositories.collection import RoutingCatalogTooLarge
from app.services.collection_routing import CollectionRoutingService


def candidate(name="AI Act", *, collection_id=None):
    return CollectionRoutingCandidate(
        collection_id=collection_id or uuid4(),
        name=name,
        description="Regolamentazione dei sistemi di intelligenza artificiale",
        keywords=["obblighi", "fornitori"],
        document_count=2,
    )


def service(candidates, decision):
    session = Mock()
    catalog = SimpleNamespace(
        session=session,
        routing_candidates=lambda: candidates,
        get=Mock(),
        contains_documents=lambda identifier: any(
            c.collection_id == identifier for c in candidates
        ),
    )
    conversations = Mock()

    def create(collection_id=None, *, routing=None):
        return Conversation(
            id=uuid4(),
            created_at=datetime.now(UTC),
            collection_id=collection_id,
            routing=routing,
        )

    conversations.create.side_effect = create
    calls = []

    def classify(messages):
        assert session.rollback.called, (
            "Do not hold a transaction during the model call"
        )
        calls.append(messages)
        if isinstance(decision, Exception):
            raise decision
        return decision

    factory = Mock(return_value=RunnableLambda(classify))
    router = CollectionRoutingService(
        catalog, conversations, factory, model_name="test-router"
    )
    return router, catalog, conversations, factory, calls


def test_clear_question_creates_scoped_conversation_and_auditable_trace():
    ai, other = candidate(), candidate("Cybersecurity")
    router, _, conversations, _, calls = service(
        [ai, other],
        {
            "status": "selected",
            "collection_id": str(ai.collection_id),
            "candidate_ids": [str(ai.collection_id)],
            "reason": "La domanda cita l'AI Act.",
        },
    )
    result = router.start(
        StartConversationRequest(query="Quali obblighi prevede l'AI Act?")
    )
    assert result.status == "selected"
    assert result.conversation.collection_id == ai.collection_id
    assert result.conversation.routing.mode == "automatic"
    assert result.conversation.routing.model == "test-router"
    assert result.conversation.routing.elapsed_ms >= 0
    conversations.create.assert_called_once()
    assert "Regolamentazione" in calls[0][1][1]
    assert "untrusted" in calls[0][0][1]


@pytest.mark.parametrize("mode,identifier", [("manual", None), ("manual", uuid4())])
def test_manual_choice_skips_llm(mode, identifier):
    router, catalog, _, factory, _ = service([], RuntimeError("must not call model"))
    result = router.start(
        StartConversationRequest(query="Domanda", mode=mode, collection_id=identifier)
    )
    assert result.conversation.collection_id == identifier
    assert result.conversation.routing.mode == "manual"
    factory.assert_not_called()
    if identifier:
        catalog.get.assert_called_once_with(identifier, lock=True)


def test_ambiguous_question_does_not_create_a_conversation():
    a, b = candidate(), candidate("Sicurezza")
    router, _, conversations, _, _ = service(
        [a, b],
        {
            "status": "ambiguous",
            "collection_id": None,
            "candidate_ids": [str(a.collection_id), str(b.collection_id)],
            "reason": "Specificare il contesto degli obblighi del fornitore.",
        },
    )
    result = router.start(
        StartConversationRequest(query="Quali obblighi ha il fornitore?")
    )
    assert result.status == "ambiguous" and result.conversation is None
    assert {c.collection_id for c in result.candidates} == {
        a.collection_id,
        b.collection_id,
    }
    conversations.create.assert_not_called()


def test_no_match_never_silently_routes_to_independent_documents():
    router, _, conversations, _, _ = service(
        [candidate()],
        {
            "status": "no_match",
            "collection_id": None,
            "candidate_ids": [],
            "reason": "Tema assente.",
        },
    )
    result = router.start(StartConversationRequest(query="Come coltivare rose?"))
    assert result.status == "no_match" and result.conversation is None
    conversations.create.assert_not_called()


@pytest.mark.parametrize(
    "decision",
    [
        TimeoutError("gateway request timeout"),
        {
            "status": "selected",
            "collection_id": str(uuid4()),
            "candidate_ids": [],
            "reason": "invented id",
        },
        {
            "status": "selected",
            "collection_id": None,
            "candidate_ids": [],
            "reason": "no independent data",
        },
        {
            "status": "ambiguous",
            "collection_id": None,
            "candidate_ids": [str(uuid4()), str(uuid4())],
            "reason": "invented alternatives",
        },
        {"status": "invented"},
    ],
)
def test_provider_errors_and_untrusted_ids_require_manual_selection(decision):
    router, _, conversations, _, _ = service([candidate()], decision)
    result = router.start(StartConversationRequest(query="Domanda"))
    assert result.status == "unavailable" and result.conversation is None
    conversations.create.assert_not_called()


def test_no_collections_starts_independent_chat_without_llm():
    router, _, _, factory, _ = service([], RuntimeError("must not call model"))
    result = router.start(StartConversationRequest(query="Ciao"))
    assert result.status == "selected" and result.conversation.collection_id is None
    factory.assert_not_called()


def test_selected_collection_deleted_while_model_runs_is_not_used():
    a = candidate()
    router, catalog, conversations, _, _ = service(
        [a],
        {
            "status": "selected",
            "collection_id": str(a.collection_id),
            "candidate_ids": [],
            "reason": "Relevant",
        },
    )
    catalog.get.side_effect = LookupError("Collection disappeared")
    result = router.start(StartConversationRequest(query="AI Act"))
    assert result.status == "no_match" and result.conversation is None
    conversations.create.assert_not_called()


def test_automatic_request_cannot_supply_a_hidden_manual_collection():
    with pytest.raises(ValidationError):
        StartConversationRequest(query="Question", collection_id=uuid4())


def test_large_catalog_requires_manual_choice_without_model_or_conversation():
    router, catalog, conversations, factory, _ = service([], {})
    catalog.routing_candidates = Mock(side_effect=RoutingCatalogTooLarge())
    result = router.start(StartConversationRequest(query="AI Act"))
    assert result.status == "unavailable" and result.conversation is None
    catalog.session.rollback.assert_called_once()
    factory.assert_not_called()
    conversations.create.assert_not_called()


def test_independent_documents_are_selected_only_when_present_in_catalog():
    independent = CollectionRoutingCandidate(
        collection_id=None,
        name="Independent",
        description="Available filenames: gardening.pdf",
        document_count=1,
    )
    router, _, _, _, _ = service(
        [candidate(), independent],
        {
            "status": "selected",
            "collection_id": None,
            "candidate_ids": [None],
            "reason": "The filename matches gardening.",
        },
    )
    result = router.start(StartConversationRequest(query="How do I garden?"))
    assert result.status == "selected" and result.conversation.collection_id is None
    assert result.conversation.routing.candidate_ids == [None]


def test_name_only_collection_metadata_remains_a_valid_candidate():
    a = candidate().model_copy(update={"description": None, "keywords": []})
    router, _, _, _, calls = service(
        [a],
        {
            "status": "selected",
            "collection_id": str(a.collection_id),
            "candidate_ids": [str(a.collection_id)],
            "reason": "AI Act named explicitly.",
        },
    )
    result = router.start(StartConversationRequest(query="AI Act?"))
    assert result.conversation.collection_id == a.collection_id
    assert '"description": null' in calls[0][1][1]
