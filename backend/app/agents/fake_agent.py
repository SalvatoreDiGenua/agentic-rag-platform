from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage
from typing import Any


class FakeAgent(FakeMessagesListChatModel):
    def __init__(self):
        super().__init__(responses=[])

    def bind_tools(
        self,
        tools: Any,
        *,
        tool_choice: str | dict | None = None,
        **kwargs: Any,
    ) -> "FakeAgent":
        return self

    def invoke(self, input, config=None, **kwargs):
        messages = input if isinstance(input, list) else input["messages"]

        tool_messages = [message for message in messages if message.type == "tool"]

        if not tool_messages:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "search_knowledge_base",
                        "args": {
                            "query": "test first invoke",
                            "depth_search": "normal",
                        },
                        "id": "test-call-1",
                        "type": "tool_call",
                    }
                ],
            )

        tool_message = tool_messages[-1]

        return AIMessage(
            content=f"Ho ricevuto il seguente risultato dal knowledge base:\n\n{tool_message.content}",
        )
