from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from ..dependencies.auth import require_user
from ..dependencies.database import get_session
from ..models.agent_settings import AgentSettings
from ..repositories.agent_settings import get_active_agent, set_active_agent

router = APIRouter(tags=["agent-settings"], dependencies=[Depends(require_user)])


@router.get("", response_model=AgentSettings)
def get_agent_settings(
    response: Response, session: Annotated[Session, Depends(get_session)]
) -> AgentSettings:
    response.headers["Cache-Control"] = "no-store"
    return AgentSettings(active_agent=get_active_agent(session))


@router.put("", response_model=AgentSettings)
def update_agent_settings(
    settings: AgentSettings, session: Annotated[Session, Depends(get_session)]
) -> AgentSettings:
    set_active_agent(session, settings.active_agent)
    return settings
