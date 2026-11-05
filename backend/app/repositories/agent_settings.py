from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..database.agent_settings import AgentSettingsModel
from ..models.agent_settings import AgentType


def get_active_agent(session: Session) -> AgentType:
    active_agent = session.scalar(select(AgentSettingsModel.active_agent))
    return AgentType(active_agent) if active_agent is not None else AgentType.LANGGRAPH


def set_active_agent(session: Session, agent_type: AgentType) -> None:
    statement = insert(AgentSettingsModel).values(
        singleton=True, active_agent=agent_type
    )
    session.execute(
        statement.on_conflict_do_update(
            index_elements=[AgentSettingsModel.singleton],
            set_={"active_agent": statement.excluded.active_agent},
        )
    )
    session.commit()
