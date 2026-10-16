import threading
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import chat_agent
from app.dependencies.chat_agent import get_chat_agent_service
from app.dependencies.document import get_document_service
from app.models.conversation import Conversation, ConversationMessage


class RecordingChatAgentService:
    def __init__(self, exists=True):
        self.conversation_exists = exists
        self.created_id = uuid4()
        self.exists_thread = None
        self.agent_thread = None
        self.created = 0

    def exists(self, conversation_id):
        self.exists_thread = threading.get_ident()
        return self.conversation_exists

    def create_conversation(self):
        self.created += 1
        return Conversation(id=self.created_id, created_at=datetime.now(timezone.utc), messages=[])

    def add_message_with_agent(self, conversation_id, content):
        self.agent_thread = threading.get_ident()
        now = datetime.now(timezone.utc)

        def msg(role, text):
            return ConversationMessage(
                id=uuid4(), conversation_id=conversation_id, role=role,
                content=text, resources=[], created_at=now,
            )

        return msg("user", content), msg("assistant", "risposta")


class RecordingDocumentService:
    def __init__(self):
        self.inserted = []
        self.insert_thread = None

    async def to_domain_document(self, file):
        if file is None:
            return None
        from app.models.document import Document
        return Document(name=file.filename, content=await file.read(), uploaded_at=None)

    def insert(self, document):
        self.insert_thread = threading.get_ident()
        self.inserted.append(document.name)


def _client(chat_agent_service, document_service):
    app = FastAPI()
    app.include_router(chat_agent.router, prefix="/chat-agent")
    app.dependency_overrides[get_chat_agent_service] = lambda: chat_agent_service
    app.dependency_overrides[get_document_service] = lambda: document_service
    return TestClient(app)


def test_new_chat_creates_conversation_and_runs_blocking_work_off_event_loop():
    chat_agent_service = RecordingChatAgentService()
    document_service = RecordingDocumentService()
    client = _client(chat_agent_service, document_service)

    event_loop_thread = threading.get_ident()
    response = client.post(
        "/chat-agent",
        data={"query": "ciao"},
        files={"file": ("doc.pdf", b"%PDF-1.4 fake", "application/pdf")},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["assistant_message"]["content"] == "risposta"
    assert body["conversation_id"] == str(chat_agent_service.created_id)
    assert chat_agent_service.created == 1
    assert document_service.inserted == ["doc.pdf"]
    assert chat_agent_service.agent_thread != event_loop_thread
    assert document_service.insert_thread != event_loop_thread


def test_existing_conversation_can_be_continued():
    chat_agent_service = RecordingChatAgentService()
    document_service = RecordingDocumentService()
    conversation_id = uuid4()
    client = _client(chat_agent_service, document_service)

    response = client.post(
        "/chat-agent",
        data={"query": "continua", "conversation_id": str(conversation_id)},
    )

    assert response.status_code == 200
    assert response.json()["conversation_id"] == str(conversation_id)
    assert chat_agent_service.created == 0


def test_unknown_conversation_returns_404_before_ingesting_file():
    document_service = RecordingDocumentService()
    client = _client(RecordingChatAgentService(exists=False), document_service)

    response = client.post(
        "/chat-agent",
        data={"query": "ciao", "conversation_id": str(uuid4())},
        files={"file": ("doc.pdf", b"%PDF-1.4 fake", "application/pdf")},
    )

    assert response.status_code == 404
    assert document_service.inserted == []


def test_legacy_conversations_routes_are_removed():
    client = _client(RecordingChatAgentService(), RecordingDocumentService())

    assert client.get("/conversations").status_code == 404
    assert client.post(
        f"/chat-agent/{uuid4()}/messages",
        data={"query": "ciao"},
    ).status_code == 404
