# Le impostazioni persistite scelgono il tipo di agente e la modalità di ricerca usati
# nei turni successivi.
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from ..dependencies.auth import require_user
from ..dependencies.database import get_session
from ..models.agent_settings import AgentSettings, AgentSettingsUpdate
from ..repositories import agent_settings as repository

router = APIRouter(tags=["agent-settings"], dependencies=[Depends(require_user)])


@router.get("", response_model=AgentSettings)
def get_agent_settings(
    response: Response, session: Annotated[Session, Depends(get_session)]
) -> AgentSettings:
    response.headers["Cache-Control"] = "no-store"
    return repository.get_agent_settings(session)


@router.put("", response_model=AgentSettings)
def update_agent_settings(
    settings: AgentSettingsUpdate, session: Annotated[Session, Depends(get_session)]
) -> AgentSettings:
    return repository.update_agent_settings(session, settings)
