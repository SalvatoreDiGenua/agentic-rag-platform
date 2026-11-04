from collections.abc import Iterator, Sequence
import json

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


def _result(name: str, message: ToolMessage) -> str:
    if message.status == "error":
        return "Il tool ha restituito un errore."
    if name == "check_answer_grounding":
        # The grounding tool may quote claims from a rejected draft.
        return next(
            (label for prefix, label in _GROUNDING_VERDICTS.items() if message.text.startswith(prefix)),
            "Controllo di grounding completato.",
        )
    return _preview(message.text, 8000)


def collect_tool_updates(
    messages: Sequence[BaseMessage], steps: dict[str, AgentToolStep],
) -> Iterator[AgentToolStep]:
    """Project only public tool activity from a graph snapshot."""
    for message in messages:
        if isinstance(message, AIMessage):
            for call in message.tool_calls:
                call_id = call["id"]
                if not call_id or call_id in steps:
                    continue
                args = {
                    key: call["args"][key]
                    for key in _PUBLIC_ARGUMENTS.get(call["name"], ())
                    if key in call["args"]
                }
                step = AgentToolStep(
                    call_id=call_id,
                    name=call["name"],
                    arguments=_preview(json.dumps(args, ensure_ascii=False, indent=2), 2000),
                    status="running",
                    result=None,
                )
                steps[call_id] = step
                yield step
        elif isinstance(message, ToolMessage):
            step = steps.get(message.tool_call_id)
            if step is None or step.status != "running":
                continue
            finished = step.model_copy(update={
                "status": message.status,
                "result": _result(step.name, message),
            })
            steps[step.call_id] = finished
            yield finished
