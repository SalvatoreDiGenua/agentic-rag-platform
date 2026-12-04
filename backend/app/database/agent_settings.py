from sqlalchemy import CheckConstraint, Text
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


# Il vincolo sulla chiave booleana consente una sola riga di configurazione globale.
class AgentSettingsModel(Base):
    __tablename__ = "agent_settings"
    __table_args__ = (
        CheckConstraint("singleton", name="ck_agent_settings_singleton"),
        CheckConstraint(
            "active_agent IN ('langchain', 'langgraph')",
            name="ck_agent_settings_active_agent",
        ),
        CheckConstraint(
            "retrieval_mode IN ('vector', 'graph', 'hybrid')",
            name="ck_agent_settings_retrieval_mode",
        ),
    )

    singleton: Mapped[bool] = mapped_column(primary_key=True)
    active_agent: Mapped[str] = mapped_column(Text)
    retrieval_mode: Mapped[str] = mapped_column(Text, server_default="vector")
