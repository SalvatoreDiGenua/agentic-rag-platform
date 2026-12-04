from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..database.agent_settings import AgentSettingsModel
from ..models.agent_settings import AgentSettings, AgentSettingsUpdate, AgentType
from ..models.retrieval import RetrievalMode

_DEFAULTS = {
    "active_agent": AgentType.LANGGRAPH,
    "retrieval_mode": RetrievalMode.VECTOR,
}


def get_agent_settings(session: Session) -> AgentSettings:
    row = (
        session.execute(
            select(AgentSettingsModel.active_agent, AgentSettingsModel.retrieval_mode)
        )
        .mappings()
        .one_or_none()
    )
    return AgentSettings.model_validate(row if row is not None else _DEFAULTS)


def update_agent_settings(
    session: Session, update: AgentSettingsUpdate
) -> AgentSettings:
    # Il primo aggiornamento crea la riga con i valori predefiniti. I successivi
    # aggiornano solo i campi forniti.
    changes = update.model_dump(exclude_none=True)
    statement = (
        insert(AgentSettingsModel)
        .values(singleton=True, **(_DEFAULTS | changes))
        .on_conflict_do_update(
            index_elements=[AgentSettingsModel.singleton], set_=changes
        )
        .returning(AgentSettingsModel.active_agent, AgentSettingsModel.retrieval_mode)
    )
    settings = AgentSettings.model_validate(session.execute(statement).mappings().one())
    session.commit()
    return settings
