# La conversazione conserva lo storico dei turni, le attività dell'agente e le fonti
# della risposta.
import json
from contextlib import closing
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from loguru import logger
from pydantic import BaseModel

from ..dependencies.collection_routing import get_collection_routing_service
from ..dependencies.conversation import (
    get_conversation_repository,
    get_conversation_service,
)
from ..dependencies.document import get_document_service
from ..dependencies.scope import get_collection_scope
from ..models.conversation import (
    AgentToolStep,
    Conversation,
    ConversationHistoryPage,
    ConversationMessageResponse,
    Conversations,
    citation_fragments,
)
from ..models.conversation_start import (
    StartConversationRequest,
    StartConversationResult,
)
from ..models.document import Document
from ..models.types import NonEmptyString
from ..repositories.conversation.repository import ConversationRepository
from ..services.collection_routing import CollectionRoutingService
from ..services.conversation import ConversationService
from ..services.document import DocumentService

router = APIRouter()


@router.post("/start", tags=["conversations"], response_model=StartConversationResult)
def start_conversation(
    payload: StartConversationRequest,
    service: Annotated[
        CollectionRoutingService, Depends(get_collection_routing_service)
    ],
) -> StartConversationResult:
    try:
        return service.start(payload)
    except LookupError as exc:
        raise HTTPException(404, "Collection not found") from exc


class StreamMessageRequest(BaseModel):
    query: NonEmptyString


def _encode_stream_event(event: dict) -> str:
    return json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n"


@router.post(
    "/{conversation_id}/messages/stream",
    tags=["conversations"],
    response_class=StreamingResponse,
)
async def stream_message(
    conversation_id: UUID,
    request: StreamMessageRequest,
    conversation_service: ConversationService = Depends(get_conversation_service),
) -> StreamingResponse:
    if not await run_in_threadpool(conversation_service.exists, conversation_id):
        raise HTTPException(status_code=404, detail="Conversation not found")

    # Gli eventi intermedi descrivono l'attività dell'agente. Il testo arriva dopo il
    # salvataggio del turno.
    def events():
        try:
            with closing(
                conversation_service.stream_message_with_agent(
                    conversation_id=conversation_id,
                    content=request.query,
                )
            ) as stream:
                for update in stream:
                    if isinstance(update, AgentToolStep):
                        yield _encode_stream_event(
                            {
                                "type": "tool_activity",
                                "step": update.model_dump(mode="json"),
                            }
                        )
                        continue
                    user_message, assistant_message = update
                    break
                else:
                    raise RuntimeError("Agent stream ended without a saved reply")

            yield _encode_stream_event(
                {"type": "content", "delta": assistant_message.content}
            )
            yield _encode_stream_event(
                {
                    "type": "citations",
                    "references": [
                        {
                            "document_id": str(resource.document_id),
                            "filename": resource.document_name,
                            "page_number": resource.page_number or 1,
                            "text_quote": resource.text,
                            "bounding_regions": [],
                        }
                        for resource in citation_fragments(assistant_message.resources)
                    ],
                }
            )
            usage = getattr(conversation_service, "stream_token_usage", {})
            yield _encode_stream_event(
                {
                    "type": "done",
                    "conversation_id": str(conversation_id),
                    "user_message_id": str(user_message.id),
                    "assistant_message_id": str(assistant_message.id),
                    "assistant_created_at": (
                        assistant_message.created_at.isoformat()
                        if assistant_message.created_at
                        else None
                    ),
                    "verification_status": assistant_message.verification_status
                    or "not_required",
                    "agent_type": assistant_message.agent_type,
                    **({"token_usage": usage} if usage else {}),
                }
            )
        except Exception:  # noqa: BLE001 - a streaming failure must become an NDJSON error event
            logger.exception("Conversation stream failed for {}", conversation_id)
            yield _encode_stream_event(
                {"type": "error", "message": "Impossibile completare la risposta."}
            )

    return StreamingResponse(
        events(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@router.post(
    "",
    response_model=Conversation,
    status_code=status.HTTP_201_CREATED,
    tags=["conversations"],
)
def create_conversation(
    repository: ConversationRepository = Depends(get_conversation_repository),
    collection_id: UUID | None = Depends(get_collection_scope),
) -> Conversation:
    return repository.create(collection_id=collection_id)


@router.get(
    "",
    response_model=Conversations,
    status_code=status.HTTP_200_OK,
    tags=["conversations"],
)
def get_all_conversations(
    repository: ConversationRepository = Depends(get_conversation_repository),
    collection_id: UUID | None = Depends(get_collection_scope),
) -> Conversations:
    return repository.get_all(collection_id=collection_id)


@router.get(
    "/history", tags=["conversations"], operation_id="list_conversation_history"
)
def list_conversation_history(
    repository: Annotated[ConversationRepository, Depends(get_conversation_repository)],
    collection_id: Annotated[UUID | None, Depends(get_collection_scope)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: Annotated[str | None, Query(max_length=100)] = None,
) -> ConversationHistoryPage:
    before = None
    if cursor is not None:
        try:
            timestamp, identifier = cursor.split("|", 1)
            before = (datetime.fromisoformat(timestamp), UUID(identifier))
        except ValueError:
            raise HTTPException(422, "Invalid conversation history cursor") from None

    rows = repository.list_history(collection_id, limit=limit + 1, before=before)
    items = rows[:limit]
    next_cursor = None
    if len(rows) > limit:
        last = items[-1]
        next_cursor = f"{last.created_at.isoformat()}|{last.id}"
    return ConversationHistoryPage(items=items, next_cursor=next_cursor)


@router.get(
    "/{conversation_id}",
    response_model=Conversation,
    tags=["conversations"],
)
def get_conversation(
    conversation_id: UUID,
    repository: ConversationRepository = Depends(get_conversation_repository),
) -> Conversation:
    conversation = repository.get(conversation_id)

    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    return conversation


@router.delete(
    "/{conversation_id}",
    response_model=bool,
    tags=["conversations"],
)
def delete_conversation(
    conversation_id: UUID,
    repository: ConversationRepository = Depends(get_conversation_repository),
) -> bool:
    return repository.delete(conversation_id)


@router.post(
    "/{conversation_id}/messages",
    response_model=ConversationMessageResponse,
    tags=["conversations"],
)
async def add_message(
    conversation_id: UUID,
    query: Annotated[NonEmptyString, Form()],
    file: Annotated[UploadFile | None, File()] = None,
    conversation_service: ConversationService = Depends(get_conversation_service),
    document_service: DocumentService = Depends(get_document_service),
) -> ConversationMessageResponse:
    if not await run_in_threadpool(conversation_service.exists, conversation_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    document = await document_service.to_domain_document(file)
    # L'allegato entra nella raccolta del contesto prima che l'agente avvii la ricerca.
    if document is not None:
        await run_in_threadpool(
            document_service.insert,
            Document(
                name=document.name,
                content=document.content,
                uploaded_at=None,
                collection_id=getattr(
                    conversation_service.agent.context, "collection_id", None
                ),
            ),
        )

    user_message, assistant_message = await run_in_threadpool(
        conversation_service.add_message_with_agent,
        conversation_id=conversation_id,
        content=query,
    )

    return ConversationMessageResponse(
        conversation_id=conversation_id,
        user_message=user_message,
        assistant_message=assistant_message,
        verification_status=assistant_message.verification_status or "not_required",
        claim_evidence=conversation_service.agent.context.verified_claims,
    )
