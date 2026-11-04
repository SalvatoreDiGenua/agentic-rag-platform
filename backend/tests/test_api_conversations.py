import threading
from types import SimpleNamespace
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import conversations
from app.dependencies.conversation import get_conversation_service
from app.dependencies.document import get_document_service
from app.models.conversation import Conversation, ConversationMessage


class RecordingConversationService:
    def __init__(self, exists=True):
        self.exists_value = exists
        self.agent = SimpleNamespace(context=SimpleNamespace(
            verification_status="not_required", verified_claims=[]
        ))
        self.exsist_thread = None
        self.agent_thread = None
        self.messages = []

    def exists(self, conversation_id):
        self.exsist_thread = threading.get_ident()  # eseguito sull'event loop
        return self.exists_value

    def add_message_with_agent(self, conversation_id, content):
        self.agent_thread = threading.get_ident()  # deve essere un thread del pool
        now = datetime.now(timezone.utc)

        def msg(role, text):
            return ConversationMessage(
                id=uuid4(), conversation_id=conversation_id, role=role,
                content=text, resources=[], created_at=now,
            )

        user = msg("user", content)
        assistant = msg("assistant", "risposta")
        assistant.verification_status = "grounding_failed"
        self.messages = [user, assistant]
        return user, assistant

    def get(self, conversation_id):
        return Conversation(id=conversation_id, created_at=datetime.now(timezone.utc), messages=self.messages)


class RecordingDocumentService:
    def __init__(self):
        self.inserted = []
        self.insert_thread = None
        self.loop_thread = None

    async def to_domain_document(self, file):
        self.loop_thread = threading.get_ident()
        if file is None:
            return None
        from app.models.document import Document
        return Document(name=file.filename, content=await file.read(), uploaded_at=None)

    def insert(self, document):
        self.insert_thread = threading.get_ident()
        self.inserted.append(document.name)


def _client(conversation_service, document_service):
    app = FastAPI()
    app.include_router(conversations.router, prefix="/conversations")
    app.dependency_overrides[get_conversation_service] = lambda: conversation_service
    app.dependency_overrides[get_document_service] = lambda: document_service
    return TestClient(app)


def test_blocking_work_runs_off_the_event_loop():
    conversation_service, document_service = RecordingConversationService(), RecordingDocumentService()
    client = _client(conversation_service, document_service)

    path = f"/conversations/{uuid4()}"
    response = client.post(
        f"{path}/messages",
        data={"query": "ciao"},
        files={"file": ("doc.pdf", b"%PDF-1.4 fake", "application/pdf")},
    )

    assert response.status_code == 200
    assert response.json()["assistant_message"]["content"] == "risposta"
    assert response.json()["verification_status"] == "grounding_failed"
    assert client.get(path).json()["messages"][1]["verification_status"] == "grounding_failed"
    assert document_service.inserted == ["doc.pdf"]
    assert conversation_service.agent_thread != document_service.loop_thread
    assert document_service.insert_thread != document_service.loop_thread
    assert conversation_service.exsist_thread != document_service.loop_thread


def test_unknown_conversation_returns_404_before_ingesting_the_file():
    document_service = RecordingDocumentService()
    client = _client(RecordingConversationService(exists=False), document_service)

    response = client.post(
        f"/conversations/{uuid4()}/messages",
        data={"query": "ciao"},
        files={"file": ("doc.pdf", b"%PDF-1.4 fake", "application/pdf")},
    )

    assert response.status_code == 404
    assert document_service.inserted == []
