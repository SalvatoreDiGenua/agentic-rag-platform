"""Fresh administration settings for each request, shared only within that request."""

from fastapi import Depends
from sqlalchemy.orm import Session

from ..models.agent_settings import AgentSettings
from ..repositories.agent_settings import get_agent_settings
from .database import get_session


# La lettura a ogni richiesta rende operative le modifiche amministrative dal turno
# successivo.
def get_current_agent_settings(
    session: Session = Depends(get_session),
) -> AgentSettings:
    return get_agent_settings(session)
