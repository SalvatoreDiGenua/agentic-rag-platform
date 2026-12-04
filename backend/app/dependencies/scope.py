"""Resolve a request's immutable document scope before constructing agent tools."""

from uuid import UUID

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..database.conversation import ConversationModel
from .database import get_session


def get_collection_scope(
    request: Request,
    collection_id: UUID | None = None,
    session: Session = Depends(get_session),
) -> UUID | None:
    conversation_id = request.path_params.get("conversation_id")
    if conversation_id is not None:
        try:
            identifier = UUID(str(conversation_id))
        except ValueError:
            raise HTTPException(422, "Invalid conversation identifier") from None
        conversation = session.get(ConversationModel, identifier)
        if conversation is None:
            raise HTTPException(404, "Conversation not found")
        if (
            "collection_id" in request.query_params
            and collection_id != conversation.collection_id
        ):
            raise HTTPException(409, "The conversation collection cannot be changed")
        # Nei turni successivi vale la collezione salvata all'avvio della conversazione.
        collection_id = conversation.collection_id
    if collection_id is not None:
        from ..database.collection import CollectionModel

        if session.get(CollectionModel, collection_id) is None:
            raise HTTPException(404, "Collection not found")
    return collection_id
