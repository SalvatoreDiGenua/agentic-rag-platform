# I sostituti registrano gli ingressi e riproducono risposte prestabilite per esercitare
# gli agenti senza database o chiamate ai modelli.

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID, uuid4

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda
from pydantic import Field

from app.agents.context import KnowledgeBaseContext
from app.knowledge_graph.repository import GraphCorpus
from app.models.document import (
    DocumentPageDetails,
    DocumentRetrievedChunk,
    DocumentSummary,
)
from app.models.retrieval import RetrievalMode
from app.models.validation import GroundingVerdict, RelevanceGrade
from app.services.validation import ValidationService


class FakeConversationRepository:
    def __init__(self, history=None):
        self.messages = list(history or [])

    def add_message(self, conversation_id, message):
        saved = message.model_copy(
            update={"id": uuid4(), "created_at": datetime.now(UTC)}
        )
        self.messages.append(saved)
        return saved

    def get_messages(self, conversation_id):
        return list(self.messages)


def make_chunk(
    text: str,
    score: float = 0.8,
    document_name: str = "manuale.pdf",
    page_id: UUID | None = None,
) -> DocumentRetrievedChunk:
    return DocumentRetrievedChunk(
        document_id=uuid4(),
        document_name=document_name,
        page_id=page_id or uuid4(),
        chunk_id=uuid4(),
        text=text,
        score=score,
    )


class FakeRetrievalService:
    """Finto RetrievalService: restituisce chunk predefiniti, senza DB né embedding."""

    def __init__(self, chunks=None, pages=None, documents=None):
        self.chunks = chunks or []
        self.pages = pages or {}
        self.documents = documents or []
        self.calls: list[dict] = []

    def retrieve(self, query, top_k=10, score_threshold=0.5, rerank=False):
        self.calls.append(
            {
                "query": query,
                "top_k": top_k,
                "score_threshold": score_threshold,
                "rerank": rerank,
            }
        )
        return [c for c in self.chunks if c.score >= score_threshold][:top_k]

    def list_documents(self):
        return self.documents

    def get_page(self, page_id):
        return self.pages.get(page_id)


def make_validation_service(
    grade: RelevanceGrade | Exception | None = None,
    verdict: GroundingVerdict | Exception | None = None,
) -> ValidationService:
    """ValidationService con giudici finti (nessuna chiamata LLM)."""

    def _grader(_messages):
        if isinstance(grade, Exception):
            raise grade
        return grade or RelevanceGrade(
            relevant_chunk_numbers=[1], covers_question=True, missing_aspects=[]
        )

    def _checker(_messages, *, timeout=None):
        if isinstance(verdict, Exception):
            raise verdict
        return verdict or GroundingVerdict(grounded=True, unsupported_claims=[])

    return ValidationService(RunnableLambda(_grader), RunnableLambda(_checker))


def make_context(retrieval=None, validation=None) -> KnowledgeBaseContext:
    return KnowledgeBaseContext(
        retrieval_service=retrieval or FakeRetrievalService(),
        validation_service=validation or make_validation_service(),
    )


def runtime_for(context: KnowledgeBaseContext):
    """Simula il `runtime` che LangChain inietta nei tool."""
    return SimpleNamespace(context=context)


class ScriptedChatModel(FakeMessagesListChatModel):
    """Modello finto che 'recita' una sequenza di messaggi predefinita.

    Registra in `seen_calls` i messaggi ricevuti a ogni chiamata, così i test
    possono controllare cosa vedrebbe davvero l'LLM.
    """

    seen_calls: list = Field(default_factory=list)

    def bind_tools(self, tools, *, tool_choice=None, **kwargs):
        return self

    def _generate(self, messages, *args, **kwargs):
        self.seen_calls.append(list(messages))
        return super()._generate(messages, *args, **kwargs)


def tool_call_message(name: str, args: dict, call_id: str) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[{"name": name, "args": args, "id": call_id, "type": "tool_call"}],
    )


def question_route_message(
    intent: str = "search",
    *,
    standalone_question: str | None = None,
    catalog_in_english: bool = False,
    direct_reason: str | None = None,
) -> AIMessage:
    return tool_call_message(
        "QuestionRoute",
        {
            "intent": intent,
            "standalone_question": standalone_question,
            "catalog_in_english": catalog_in_english,
            "direct_reason": direct_reason,
        },
        "route",
    )


def page_details(page_id: UUID, text: str, number: int = 1) -> DocumentPageDetails:
    return DocumentPageDetails(
        document_id=uuid4(),
        document_name="manuale.pdf",
        page_id=page_id,
        page_number=number,
        text=text,
    )


def summary(name: str, pages: int) -> DocumentSummary:
    return DocumentSummary(id=uuid4(), name=name, uploaded_at=None, page_count=pages)


class QueryAwareRetrievalService(FakeRetrievalService):
    """Exact query/mode results and deterministic seed resolution for policy tests."""

    def __init__(self, results=None, statuses=None, seeds=None, candidates=None):
        super().__init__()
        self.results = results or {}
        self.statuses = statuses or {}
        self.seeds = seeds or {}
        self.candidates = candidates or []

    def graph_candidates(self, query, *, mode=RetrievalMode.GRAPH):
        return self.candidates

    def graph_seed_ids(self, query, entity_ids=(), *, mode=RetrievalMode.GRAPH):
        return tuple(self.seeds.get(query, entity_ids))

    def retrieve(self, query, top_k=10, score_threshold=0.5, rerank=False):
        self.calls.append((RetrievalMode.VECTOR, query, ()))
        return self.results.get((RetrievalMode.VECTOR, query), [])

    def retrieve_mode(self, query, mode, *, entity_ids=(), intent="search", **kwargs):
        from app.services.retrieval import RetrievalOutcome

        self.calls.append((mode, query, tuple(entity_ids)))
        status = self.statuses.get((mode, query))
        return RetrievalOutcome(self.results.get((mode, query), []), mode, status)


def graph_corpus(graph):
    count = int(bool(graph))
    return GraphCorpus(graph, count, count, count, "1")
