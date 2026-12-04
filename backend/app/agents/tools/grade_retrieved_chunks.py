# La valutazione di pertinenza decide quali risultati restano disponibili per la
# verifica e quali aspetti sono ancora scoperti.

from time import perf_counter

from langchain.tools import ToolRuntime, tool
from loguru import logger
from pydantic import BaseModel, Field

from ...models.types import NonEmptyString
from ..context import (
    GradeCacheEntry,
    GradeInputs,
    KnowledgeBaseContext,
    ignored_ids_note,
)


class GradeRetrievedChunksRequest(BaseModel):
    question: NonEmptyString = Field(
        description="La domanda dell'utente, in forma autonoma e completa."
    )
    chunk_ids: list[str] | None = Field(
        default=None,
        description="Id dei chunk da valutare. Se omesso, vengono valutati tutti "
        "i chunk recuperati finora.",
    )


def build_grade_message(
    relevant_ids: list[str],
    rejected_ids: list[str],
    covers_question: bool,
    missing_aspects: list[str],
) -> str:
    lines = [
        "Esito della valutazione dei chunk:",
        f"- Chunk rilevanti: {', '.join(relevant_ids) if relevant_ids else 'nessuno'}",
        f"- Chunk scartati (non rilevanti): {', '.join(rejected_ids) if rejected_ids else 'nessuno'}",
        f"- Copertura della domanda: {'SUFFICIENTE' if covers_question else 'INSUFFICIENTE'}",
    ]
    if missing_aspects:
        lines.append("- Aspetti mancanti: " + "; ".join(missing_aspects))

    if not relevant_ids:
        lines.append(
            "Suggerimento: nessun chunk è utile. Riformula la query oppure usa "
            'depth_search="relaxed"; se anche così non emerge nulla, dichiara che '
            "la knowledge base non contiene l'informazione."
        )
    elif not covers_question:
        lines.append(
            "Suggerimento: i chunk rilevanti non bastano. Fai UNA nuova ricerca "
            "mirata sugli aspetti mancanti (query diversa dalla precedente)."
        )
    else:
        lines.append(
            "Suggerimento: l'evidenza è sufficiente. Scrivi la bozza usando SOLO "
            "i chunk rilevanti, poi verificala con check_answer_grounding."
        )
    return "\n".join(lines)


@tool(
    name_or_callable="grade_retrieved_chunks",
    description="""Valuta i chunk recuperati da `search_knowledge_base` PRIMA di costruire la risposta.
                    Per ciascun chunk dice se è rilevante per la domanda e se, insieme, i chunk
                    rilevanti coprono tutti gli aspetti richiesti; elenca gli aspetti mancanti.
                    Chiamalo dopo ogni ricerca che ha restituito risultati.
                    Preferisci omettere `chunk_ids` per valutare tutti i chunk
                    recuperati finora. Se li specifichi, sono accettati sia
                    `chunk_id` che `page_id` di pagine già presenti nei risultati.
                    I chunk scartati non vanno usati nella risposta.
                """,
    args_schema=GradeRetrievedChunksRequest,
)
def grade_retrieved_chunks(
    question: NonEmptyString,
    runtime: ToolRuntime[KnowledgeBaseContext],
    chunk_ids: list[str] | None = None,
) -> str:
    return grade_retrieval(question, runtime.context, chunk_ids)


def grade_retrieval(
    question: str, context: KnowledgeBaseContext, chunk_ids: list[str] | None = None
) -> str:
    with context.grounding_lock:
        return _grade_retrieval(question, context, chunk_ids)


def _grade_retrieval(
    question: str, context: KnowledgeBaseContext, chunk_ids: list[str] | None = None
) -> str:
    if context.query_understanding_enabled and context.grounding_checks:
        return "La verifica è già iniziata: non è consentita una nuova valutazione."
    chunks, invalid_ids = context.resolve(chunk_ids)
    # The model may give only a subset of IDs; always include ALL pending
    # results so it cannot skip grading unrelated relaxed-search matches.
    for chunk_id, chunk in context.retrieved.items():
        if chunk_id in context.pending_grade_ids and chunk not in chunks:
            chunks.append(chunk)

    if not chunks:
        detail = f" Id non validi: {', '.join(invalid_ids)}." if invalid_ids else ""
        return "Nessun chunk da valutare: esegui prima search_knowledge_base." + detail

    numbers = {chunk.chunk_id: number for number, chunk in enumerate(chunks, 1)}
    included = set(numbers)
    graph_passages = tuple(
        dict.fromkeys(
            tuple(
                numbers[premise.evidence[0].chunk_id] for premise in complete.premises
            )
            for path in context.graph_paths
            if (complete := path.restrict(included)) is not None
        )
    )
    graph_options = {"graph_passages": graph_passages} if graph_passages else {}
    effective_question = context.evidence_question(question)
    inputs = None
    if chunk_ids is None and (
        context.turn_metrics_enabled or context.tool_reuse_enabled
    ):
        inputs = GradeInputs(
            effective_question,
            tuple(numbers),
            graph_passages,
            context.search_count,
            context.max_searches,
            context.policy_stop_reason,
        )
        previous = context.last_grade
        if (
            previous is not None
            and not context.has_pending_grading
            and previous.inputs == inputs
            and previous.state_after == context.grade_state()
        ):
            if context.turn_metrics_enabled:
                context.grade_reuse_eligible += 1
            if context.tool_reuse_enabled:
                context.grade_reuse_hits += 1
                return previous.message

    # Failures and explicit selections cannot provide a reusable verdict.
    context.last_grade = None
    started = perf_counter()
    context.grading_calls += 1
    try:
        grade = context.validation_service.grade_relevance(
            effective_question, chunks, **graph_options
        )
    except Exception:  # noqa: BLE001 - grading failures must leave evidence quarantined.
        logger.exception("grade_retrieved_chunks: valutazione fallita")
        return (
            "La valutazione automatica non è disponibile in questo momento. "
            "Procedi con cautela: usa solo i chunk con score alto e dichiara "
            "eventuali incertezze nella risposta."
        )
    finally:
        context.grading_duration_ms += (perf_counter() - started) * 1000

    relevant = [chunks[n - 1] for n in grade.relevant_chunk_numbers]
    context.mark_graded(chunks)
    context.record_coverage(
        covers_question=grade.covers_question,
        missing_aspects=grade.missing_aspects,
    )
    rejected = [c for c in chunks if c not in relevant]
    context.rejected_chunk_ids.update(c.chunk_id for c in rejected)
    context.rejected_chunk_ids.difference_update(c.chunk_id for c in relevant)
    if context.graph_paths:
        accepted = context.retrieved.keys() - (
            context.rejected_chunk_ids | context.pending_grade_ids
        )
        context.graph_paths[:] = [
            path
            for candidate in context.graph_paths
            if (path := candidate.restrict(accepted)) is not None
        ]

    message = build_grade_message(
        relevant_ids=[str(c.chunk_id) for c in relevant],
        rejected_ids=[str(c.chunk_id) for c in rejected],
        covers_question=grade.covers_question,
        missing_aspects=grade.missing_aspects,
    )
    if relevant and not grade.covers_question:
        if context.search_count >= context.max_searches:
            message += (
                "\nBudget di ricerca esaurito: NON fare altri tool di ricerca. "
                "Prepara una risposta PARZIALE dai passaggi rilevanti e "
                "sottoponila a grounding."
            )
        else:
            message += (
                "\nPuoi comunque rispondere PARZIALMENTE con le informazioni "
                "rilevanti già recuperate; una ricerca mirata è facoltativa."
            )
    if invalid_ids:
        message += "\n" + ignored_ids_note(invalid_ids)
    if inputs is not None:
        context.last_grade = GradeCacheEntry(inputs, context.grade_state(), message)
    return message
