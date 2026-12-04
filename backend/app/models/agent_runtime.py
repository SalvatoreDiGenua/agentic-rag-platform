# Entrambe le modalità di esecuzione passano all'agente lo stesso contesto tipizzato.
from collections.abc import Generator
from dataclasses import dataclass
from typing import Any, Generic, TypeVar
from langchain_core.runnables import Runnable, RunnableConfig
from .agent_settings import AgentType

C = TypeVar("C")


@dataclass
class AgentRuntime(Generic[C]):
    agent: Runnable[Any, Any]
    context: C
    agent_type: AgentType = AgentType.LANGCHAIN

    def invoke(
        self,
        input: Any,
        config: RunnableConfig | None = None,
        **kwargs: Any,
    ) -> Any:
        return self.agent.invoke(
            input,
            config=config,
            context=self.context,
            **kwargs,
        )

    def stream(
        self,
        input: Any,
        config: RunnableConfig | None = None,
        **kwargs: Any,
    ) -> Generator[Any, None, None]:
        yield from self.agent.stream(
            input,
            config=config,
            context=self.context,
            **kwargs,
        )
