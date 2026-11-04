from typing import Any, Literal
from langchain.agents import AgentState
from langchain.agents.middleware import after_model, before_model
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, ToolMessage
from langgraph.runtime import Runtime
from loguru import logger

from ..context import KnowledgeBaseContext
from ..partial_response import best_effort_document_response

MAX_MODEL_CALLS_PER_RUN = 12

GUARD_SOURCE = "grounding_guard"
CHECK_TOOL_NAME = "check_answer_grounding"
MAX_GUARD_RETRIES = 1
Verdict = Literal["ok", "missing", "failed", "changed", "unavailable"]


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

    - ok: l'ultima verifica è positiva e la risposta coincide esattamente
      con la bozza verificata.
    - unavailable: il verificatore non è disponibile.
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
        return "unavailable"
    if content.startswith("La verifica automatica non è disponibile"):
        logger.warning("grounding_guard: verifica non disponibile, nessun nuovo tentativo")
        return "unavailable"
    if content.startswith("Bozza NON verificata"):
        return "failed"
    if not content.startswith("Bozza VERIFICATA"):
        return "missing"  # es. nessun chunk con cui confrontare

    verified_draft = _draft_of_check(messages, last_check)
    if final_answer != verified_draft:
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


@before_model(can_jump_to=["end"], name="GroundingFinalizer")
def finalize_grounded_response(
    state: AgentState, runtime: Runtime[KnowledgeBaseContext]
) -> dict[str, Any] | None:
    """End the agent as soon as the grounding tool has finished.

    Prefer the positively checked draft. When checks cannot continue, keep the
    latest submitted draft if relevant evidence is available.
    """
    messages: list[AnyMessage] = state["messages"]
    if not messages:
        return None
    last = messages[-1]
    if runtime.context.model_calls >= MAX_MODEL_CALLS_PER_RUN:
        context = runtime.context
        return {
            "messages": [AIMessage(content=(
                context.verified_draft if context.has_verified_answer
                else best_effort_document_response(context)
            ))],
            "jump_to": "end",
        }
    if not isinstance(last, ToolMessage) or last.name != CHECK_TOOL_NAME:
        runtime.context.model_calls += 1
        return None

    context = runtime.context
    if context.has_verified_answer:
        return {
            "messages": [AIMessage(content=context.verified_draft or "")],
            "jump_to": "end",
        }

    tool_limit_hit = str(last.content).startswith("Tool call limit exceeded")
    if tool_limit_hit or context.verification_status in ("missing_evidence", "unavailable"):
        if context.verification_status == "missing_evidence":
            context.mark_verification_failed("insufficient_evidence")
        elif tool_limit_hit and context.verification_status in ("not_required", "missing"):
            context.mark_verification_failed("execution_limit_reached")
        return {
            "messages": [AIMessage(content=best_effort_document_response(context))],
            "jump_to": "end",
        }

    if (
        not context.has_verified_answer
        and (
            context.grounding_checks >= context.max_grounding_checks
            or context.grounding_submissions >= context.max_grounding_submissions
        )
    ):
        logger.warning(
            "grounding_guard: grounding budget exhausted (checks={}, submissions={}), ending",
            context.grounding_checks,
            context.grounding_submissions,
        )
        return {
            "messages": [
                AIMessage(content=best_effort_document_response(context))
            ],
            "jump_to": "end",
        }
    runtime.context.model_calls += 1
    return None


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
    if verdict == "changed" and runtime.context.has_verified_answer:
        # A positive judge result covers the *draft*, not an independently
        # rephrased final answer. Replace the last AI message by ID in the
        # LangGraph message reducer rather than asking the model again.
        verified_draft = runtime.context.verified_draft
        if verified_draft and evaluate_final_answer(messages, verified_draft) == "ok":
            logger.info("grounding_guard: restored exact positively verified draft")
            return {
                "messages": [
                    last.model_copy(update={"content": verified_draft})
                ]
            }

    if verdict in ("ok", "unavailable"):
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
