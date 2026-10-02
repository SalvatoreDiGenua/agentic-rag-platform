from dataclasses import dataclass
from typing import Any, Generic, TypeVar
from langchain_core.runnables import Runnable, RunnableConfig

C = TypeVar("C")


@dataclass
class AgentRuntime(Generic[C]):
    agent: Runnable[Any, Any]
    context: C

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
