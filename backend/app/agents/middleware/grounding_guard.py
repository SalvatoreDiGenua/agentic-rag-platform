import re
from typing import Any, Literal
from langchain.agents import AgentState
from langchain.agents.middleware import after_model
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, ToolMessage
from langgraph.runtime import Runtime
from loguru import logger

from ..context import KnowledgeBaseContext

GUARD_SOURCE = "grounding_guard"
CHECK_TOOL_NAME = "check_answer_grounding"
MAX_GUARD_RETRIES = 1
SAME_AS_VERIFIED_MIN_OVERLAP = 0.75

_WORD_RE = re.compile(r"\w+", re.UNICODE)

Verdict = Literal["ok", "missing", "failed", "changed"]


def _words(text: str) -> list[str]:
    return _WORD_RE.findall(text.lower())


def _overlap_with_draft(answer: str, draft: str) -> float:
    answer_words = _words(answer)
    if not answer_words:
        return 1.0
    draft_words = set(_words(draft))
    return sum(word in draft_words for word in answer_words) / len(answer_words)


def _draft_of_check(messages: list[AnyMessage], check: ToolMessage) -> str:
    """Testo della bozza passata a quella specifica chiamata di check_answer_grounding."""
    for message in messages:
        if isinstance(message, AIMessage):
            for call in message.tool_calls:
                if call["id"] == check.tool_call_id:
                    return str(call["args"].get("draft_answer", ""))
    return ""


def evaluate_final_answer(messages: list[AnyMessage], final_answer: str) -> Verdict:
    """Stabilisce se la risposta finale è coperta da una verifica positiva.

    - ok: l'ultima verifica è positiva e la risposta coincide (quasi) con la bozza
      verificata; oppure verificare non è più possibile (verifica automatica non
      disponibile o limite di chiamate esaurito): inutile insistere.
    - missing: nessuna verifica valida in questa richiesta.
    - failed: l'ultima verifica era negativa e la risposta non è stata riverificata.
    - changed: l'ultima verifica era positiva ma la risposta se ne discosta molto.
    """
    last_check = next(
        (
            m
            for m in reversed(messages)
            if isinstance(m, ToolMessage) and m.name == CHECK_TOOL_NAME
        ),
        None,
    )
    if last_check is None:
        return "missing"

    content = str(last_check.content)
    if content.startswith("Tool call limit exceeded"):
        logger.warning("grounding_guard: limite di chiamate a {} esaurito", CHECK_TOOL_NAME)
        return "ok"
    if content.startswith("La verifica automatica non è disponibile"):
        logger.warning("grounding_guard: verifica non disponibile, nessun nuovo tentativo")
        return "ok"
    if content.startswith("Bozza NON verificata"):
        return "failed"
    if not content.startswith("Bozza VERIFICATA"):
        return "missing"  # es. nessun chunk con cui confrontare

    verified_draft = _draft_of_check(messages, last_check)
    if _overlap_with_draft(final_answer, verified_draft) < SAME_AS_VERIFIED_MIN_OVERLAP:
        return "changed"
    return "ok"


GUARD_MESSAGES: dict[str, str] = {
    "missing": (
        "Prima di rispondere devi verificare la bozza con `check_answer_grounding`. "
        "Chiamalo ora con la tua bozza, poi rispondi con la versione verificata."
    ),
    "failed": (
        "L'ultima verifica ha segnalato affermazioni non supportate e la tua risposta "
        "non è stata riverificata. Chiama `check_answer_grounding` con la versione "
        "riscritta, poi rispondi."
    ),
    "changed": (
        "La risposta che stai per dare è diversa dalla bozza verificata. Verifica la "
        "versione finale con `check_answer_grounding`, oppure rispondi con la bozza "
        "verificata senza modifiche."
    ),
}
GUARD_SUFFIX = (
    " (Messaggio di sistema, non dell'utente: la risposta finale resta nella lingua "
    "dell'ultimo messaggio dell'utente.)"
)


def is_guard_message(message: AnyMessage) -> bool:
    return (
        isinstance(message, HumanMessage)
        and message.additional_kwargs.get("source") == GUARD_SOURCE
    )


@after_model(can_jump_to=["model"], name="GroundingGuard")
def grounding_guard(
    state: AgentState, runtime: Runtime[KnowledgeBaseContext]
) -> dict[str, Any] | None:
    """Rimanda al modello (una volta) chi sta per rispondere senza verifica positiva.

    Scatta solo se: il modello sta dando la risposta finale (nessun tool call) e
    in questa richiesta sono stati recuperati chunk non scartati dal giudice.
    Per saluti o domande senza ricerca non fa nulla.
    """
    messages: list[AnyMessage] = state["messages"]
    last = messages[-1]
    if not isinstance(last, AIMessage) or last.tool_calls:
        return None

    usable_chunks, _ = runtime.context.resolve(None)
    if not usable_chunks:
        return None

    verdict = evaluate_final_answer(messages, last.text)
    if verdict == "ok":
        return None

    retries = sum(is_guard_message(m) for m in messages)
    if retries >= MAX_GUARD_RETRIES:
        logger.warning(
            "grounding_guard: risposta senza verifica positiva ({}), nessun altro tentativo",
            verdict,
        )
        return None

    logger.info("grounding_guard: risposta rimandata al modello ({})", verdict)
    return {
        "messages": [
            HumanMessage(
                content=GUARD_MESSAGES[verdict] + GUARD_SUFFIX,
                additional_kwargs={"source": GUARD_SOURCE},
            )
        ],
        "jump_to": "model",
    }
