# Gli eventi degli strumenti espongono alla chat solo gli argomenti e gli esiti previsti
# per la visualizzazione.

import json
from collections.abc import Iterator, Mapping, Sequence
from typing import Literal

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage

from ..models.conversation import AgentToolStep

_PUBLIC_ARGUMENTS = {
    "list_documents": (),
    "search_knowledge_base": ("query", "depth_search"),
    "grade_retrieved_chunks": ("question", "chunk_ids"),
    "read_page": ("page_id",),
    "check_answer_grounding": ("chunk_ids",),
}
_GROUNDING_VERDICTS = {
    "Bozza VERIFICATA (ridotta)": "Bozza ridotta verificata.",
    "Bozza VERIFICATA": "Bozza verificata.",
    "Bozza NON verificata": "Bozza non verificata.",
    "Una risposta è già stata verificata": "Bozza già verificata.",
    "Limite di bozze/verifiche raggiunto": "Limite di verifiche raggiunto.",
    "Grounding BLOCCATO": "Verifica sospesa in attesa della valutazione delle fonti.",
    "Nessun chunk con cui confrontare la bozza": "Nessuna fonte disponibile per la verifica.",
    "La verifica automatica non è disponibile": "Verifica non disponibile.",
}


def _preview(text: str, limit: int) -> str:
    text = text.replace("\x00", "�")
    return text if len(text) <= limit else text[:limit] + "\n[… anteprima abbreviata]"


def start_tool_step(
    name: str, call_id: str, arguments: Mapping[str, object]
) -> AgentToolStep:
    public = {
        key: arguments[key]
        for key in _PUBLIC_ARGUMENTS.get(name, ())
        if key in arguments
    }
    return AgentToolStep(
        call_id=call_id,
        name=name,
        arguments=_preview(json.dumps(public, ensure_ascii=False, indent=2), 2000),
        status="running",
        result=None,
    )


def finish_tool_step(
    step: AgentToolStep, text: str, *, status: Literal["success", "error"] = "success"
) -> AgentToolStep:
    if status == "error":
        result = "Il tool ha restituito un errore."
    elif step.name == "check_answer_grounding":
        # The grounding tool may quote claims from a rejected draft.
        result = next(
            (
                label
                for prefix, label in _GROUNDING_VERDICTS.items()
                if text.startswith(prefix)
            ),
            "Controllo di grounding completato.",
        )
    else:
        result = _preview(text, 8000)
    return step.model_copy(update={"status": status, "result": result})


def collect_tool_updates(
    messages: Sequence[BaseMessage],
    steps: dict[str, AgentToolStep],
) -> Iterator[AgentToolStep]:
    """Project only public tool activity from a graph snapshot."""
    for message in messages:
        if isinstance(message, AIMessage):
            for call in message.tool_calls:
                call_id = call["id"]
                if not call_id or call_id in steps:
                    continue
                step = start_tool_step(call["name"], call_id, call["args"])
                steps[call_id] = step
                yield step
        elif isinstance(message, ToolMessage):
            step = steps.get(message.tool_call_id)
            if step is None or step.status != "running":
                continue
            finished = finish_tool_step(step, message.text, status=message.status)
            steps[step.call_id] = finished
            yield finished
