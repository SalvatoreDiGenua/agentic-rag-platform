from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from ..repositories.collection import CollectionRepository
from ..services.collection import CollectionService
from .database import get_session


# Le operazioni sulle collezioni usano il repository collegato alla sessione della
# richiesta.
def get_collection_service(
    session: Annotated[Session, Depends(get_session)],
) -> CollectionService:
    return CollectionService(CollectionRepository(session))
