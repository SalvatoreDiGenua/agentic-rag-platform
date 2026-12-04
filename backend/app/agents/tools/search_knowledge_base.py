# Lo strumento traduce profondità e modalità di ricerca in passaggi utilizzabili
# dall'agente e dal valutatore.

from hashlib import sha256
from time import perf_counter

from langchain.tools import ToolRuntime, tool
from langchain_core.runnables import RunnableConfig
from loguru import logger
from pydantic import BaseModel

from ...models.document import DocumentRetrievedChunk, DocumentRetrievedChunks
from ...models.query_understanding import (
    QueryVariant,
    SearchAttempt,
    SearchKnowledgeBaseSearchMode,
)
from ...models.retrieval import RetrievalMode
from ...models.types import NonEmptyString
from ...services.chunk_utils import deduplicate_chunks, looks_truncated
from ..context import KnowledgeBaseContext
from ..search_policy import prepare_search


class SearchKnowledgeBase(BaseModel):
    score_threshold: float
    top_k: int


class SearchKnowledgeBaseRequest(BaseModel):
    query: NonEmptyString
    depth_search: SearchKnowledgeBaseSearchMode


type SearchKnowledgeBaseResponse = tuple[str, DocumentRetrievedChunks]


def get_search_config(
    depth_search: SearchKnowledgeBaseSearchMode,
) -> SearchKnowledgeBase:
    if depth_search == "strict":
        return SearchKnowledgeBase(score_threshold=0.7, top_k=5)

    if depth_search == "normal":
        return SearchKnowledgeBase(score_threshold=0.5, top_k=10)

    if depth_search == "relaxed":
        return SearchKnowledgeBase(score_threshold=0.3, top_k=15)

    raise ValueError(f"depth_search non valido: {depth_search!r}")


TRUNCATED_NOTE = (
    "(I chunk contrassegnati TRONCATO finiscono a metà frase. Se ti servono per "
    "rispondere, leggi la pagina intera con `read_page` usando il suo `id pagina`: "
    "non completare tu il testo mancante.)"
)


def format_chunk(
    chunk: DocumentRetrievedChunk,
    *,
    parent_context: bool = False,
    mode: RetrievalMode = RetrievalMode.VECTOR,
) -> str:
    # Il chunk_id è ciò che l'LLM passerà ai tool di validazione.
    truncated = (
        " | TRONCATO" if not chunk.source_spans and looks_truncated(chunk.text) else ""
    )
    rank = (
        "Contesto del chunk padre"
        if parent_context
        else f"score di similarità: {chunk.score:.3f}"
        if mode == RetrievalMode.VECTOR
        else f"score di ranking {mode.value}: {chunk.score:.3f}"
    )
    return (
        f"[chunk_id: {chunk.chunk_id} | "
        f"Documento: {chunk.document_name} | "
        f"id pagina: {chunk.page_id} | "
        f"{rank}{truncated}]\n"
        f"{chunk.text}"
    )


@tool(
    name_or_callable="search_knowledge_base",
    description="""Cerca nella knowledge base le informazioni necessarie per rispondere alla domanda dell'utente.
                    Utilizza questo tool quando la risposta richiede informazioni contenute nei documenti.
                    Ogni risultato riporta un `chunk_id`: servirà ai tool di validazione
                    (`grade_retrieved_chunks`, `check_answer_grounding`).

                    Scegli "depth_search" in base alla necessità:
                    - strict: soglia più alta; privilegia la precisione quando serve un'evidenza
                      puntuale o quando i risultati precedenti erano pertinenti ma poco specifici.
                    - normal: soglia predefinita per le normali domande informative.
                    - relaxed: soglia più bassa; amplia il recupero quando mancano risultati o
                      informazioni per coprire aspetti importanti della domanda.

                    I chunk quasi identici vengono rimossi e quelli già restituiti da una
                    ricerca precedente non vengono ripetuti.
                    Non ripetere query identiche o semanticamente equivalenti: ogni nuova ricerca
                    deve avere uno scopo distinto (più precisione, oppure aspetti mancanti).
                    Se le informazioni restano insufficienti, dichiara il limite della knowledge
                    base e non inventare informazioni.
                """,
    args_schema=SearchKnowledgeBaseRequest,
    response_format="content_and_artifact",
)
def search_knowledge_base(
    query: NonEmptyString,
    depth_search: SearchKnowledgeBaseSearchMode,
    runtime: ToolRuntime[KnowledgeBaseContext],
) -> SearchKnowledgeBaseResponse:
    return retrieve_chunks(
        query, depth_search, runtime.context, config=getattr(runtime, "config", None)
    )


def retrieve_chunks(
    query: str,
    depth_search: SearchKnowledgeBaseSearchMode,
    context: KnowledgeBaseContext,
    *,
    expand_parents: bool = False,
    config: RunnableConfig | None = None,
) -> SearchKnowledgeBaseResponse:
    if context.query_understanding_enabled:
        with context.grounding_lock:
            context.search_attempted = True
            decision = prepare_search(query, depth_search, context, config=config)
            if decision.variant is None:
                logger.bind(
                    conversation=str(context.conversation_id),
                    agent=context.agent_type,
                    collection=str(context.collection_id),
                    mode=context.retrieval_mode.value,
                    planner_status=context.planner_status,
                    planner_duration_ms=context.planner_duration_ms,
                    attempt=context.search_count + 1,
                    stop_reason=decision.stop_reason,
                ).info("query_understanding_stop")
                if decision.stop_reason == "ambiguous":
                    return (
                        context.interpretation.clarification_question
                        or "Serve un chiarimento.",
                        [],
                    )
                if decision.stop_reason == "grading_required":
                    return "Valuta prima i passaggi già recuperati.", []
                return (
                    f"Ricerca terminata: {decision.stop_reason}. Usa le evidenze già valutate.",
                    [],
                )
            return _retrieve_chunks(
                decision.variant.query,
                decision.depth,
                context,
                expand_parents=expand_parents,
                variant=decision.variant,
            )
    return _retrieve_chunks(query, depth_search, context, expand_parents=expand_parents)


def _retrieve_chunks(
    query: str,
    depth_search: SearchKnowledgeBaseSearchMode,
    context: KnowledgeBaseContext,
    *,
    expand_parents: bool = False,
    variant: QueryVariant | None = None,
) -> SearchKnowledgeBaseResponse:
    context.search_attempted = True
    if context.grounding_checks:
        return (
            (
                "Ricerca terminata: la fase di grounding è già iniziata. "
                "Non cercare ulteriori passaggi: riduci la bozza eliminando "
                "le affermazioni contestate e usa il tentativo di verifica rimasto."
            ),
            [],
        )
    search_config = get_search_config(depth_search)
    search_key = (query, depth_search)
    with context.search_lock:
        if variant is None and search_key in context.search_requests:
            return (
                (
                    "Questa query è già stata richiesta con la stessa profondità. "
                    "Usa i risultati già disponibili o cerca un aspetto diverso."
                ),
                [],
            )
        if context.search_count >= context.max_searches:
            return (
                (
                    "Budget di ricerche esaurito. Usa i chunk già disponibili per "
                    "una risposta PARZIALE verificata, senza ripetere query."
                ),
                [],
            )
        context.search_requests.add(search_key)
        context.search_count += 1

    try:
        started = perf_counter()
        options = {
            "score_threshold": search_config.score_threshold,
            "top_k": search_config.top_k,
            "rerank": True,
        }
        mode = context.retrieval_mode
        effective_mode = mode
        experimental_hybrid = mode == RetrievalMode.HYBRID and (
            context.retrieval_lexical or context.retrieval_rerank_after_fusion
        )
        graph_status = None
        matched_seeds = ()
        graph_paths = ()
        supplemental = []
        trace = ""
        if mode == RetrievalMode.VECTOR:
            retrieved = context.retrieval_service.retrieve(query=query, **options)
        else:
            extra = (
                {"entity_ids": variant.entity_ids, "intent": variant.intent}
                if variant
                else {}
            )
            if experimental_hybrid:
                extra.update(
                    lexical=context.retrieval_lexical,
                    rerank_after_fusion=context.retrieval_rerank_after_fusion,
                )
            outcome = context.retrieval_service.retrieve_mode(
                query=query, mode=mode, **options, **extra
            )
            retrieved = outcome.chunks
            effective_mode = outcome.effective_mode
            graph_status = outcome.graph_status
            graph_paths = getattr(outcome, "graph_paths", ())
            if variant:
                matched_seeds = getattr(outcome, "matched_entity_ids", None)
                if matched_seeds is None:
                    matched_seeds = context.retrieval_service.graph_seed_ids(
                        query, variant.entity_ids, mode=mode
                    )
            trace = f"Retrieval: {mode.value} → {outcome.effective_mode.value}"
            if outcome.graph_status:
                trace += f" ({outcome.graph_status})"
            trace += "\n" if variant else "\n\n"
        resources = deduplicate_chunks(retrieved)
        matched_ids = {chunk.chunk_id for chunk in resources}
        # Nel recupero ibrido i padri aiutano a interpretare le foglie senza sostituire
        # le citazioni.
        if experimental_hybrid and any(
            chunk.parent_id is not None for chunk in resources
        ):
            expanded = context.retrieval_service.expand_parent_context(
                resources, preserve_leaves=True
            )
            supplemental = [
                chunk for chunk in expanded if chunk.chunk_id not in matched_ids
            ]
        elif (
            expand_parents
            and effective_mode == RetrievalMode.VECTOR
            and any(chunk.parent_id is not None for chunk in resources)
        ):
            resources = context.retrieval_service.expand_parent_context(resources)
    except Exception:
        with context.search_lock:
            context.search_requests.discard(search_key)
        raise
    with context.search_lock:
        if variant:
            context.search_attempts.append(
                SearchAttempt(
                    query=query,
                    entity_ids=tuple(matched_seeds),
                    requested_mode=mode,
                    effective_mode=effective_mode,
                    graph_status=graph_status,
                    chunk_ids=tuple(chunk.chunk_id for chunk in resources),
                    elapsed_ms=(perf_counter() - started) * 1000,
                    intent=variant.intent,
                    depth=depth_search,
                )
            )
            if mode == RetrievalMode.GRAPH and graph_status in {
                "not_indexed",
                "graph_incompatible",
                "graph_unavailable",
                "corpus_limit",
            }:
                context.policy_stop_reason = graph_status
        new_resources, already_seen = context.register(resources)
        context.require_grading(new_resources)
        context.supplemental_parents.update(
            (parent.chunk_id, parent.text) for parent in supplemental
        )
        if graph_paths:
            retained_ids = {chunk.chunk_id for chunk in resources}
            for path in graph_paths:
                retained = path.restrict(retained_ids)
                if retained is not None and retained not in context.graph_paths:
                    context.graph_paths.append(retained)

    if variant:
        labels = []
        if mode != RetrievalMode.VECTOR and matched_seeds:
            candidates = context.retrieval_service.graph_candidates(query, mode=mode)
            labels = [
                c.labels[0] for c in candidates if c.uri in matched_seeds and c.labels
            ]
        detail = f"Query: {query}"
        if labels:
            detail += " | Entità: " + ", ".join(labels)
        trace += detail[:1000] + "\n\n"
        logger.bind(
            conversation=str(context.conversation_id),
            agent=context.agent_type,
            collection=str(context.collection_id),
            mode=mode.value,
            effective_mode=effective_mode.value,
            graph_status=graph_status,
            planner_status=context.planner_status,
            planner_duration_ms=context.planner_duration_ms,
            attempt=context.search_count,
            fingerprint=sha256(
                (query + str(matched_seeds) + variant.intent + depth_search).encode()
            ).hexdigest(),
            seed_count=len(matched_seeds),
            returned_count=len(resources),
            elapsed_ms=(perf_counter() - started) * 1000,
        ).info("query_understanding_retrieval")

    if not resources:
        content = (
            "Nessun risultato sufficientemente rilevante è stato trovato nella "
            f'knowledge base con depth_search="{depth_search}".'
        )
    elif not new_resources:
        content = (
            f"La ricerca ha restituito solo chunk già visti in precedenza "
            f"({already_seen}). Non ci sono informazioni nuove: cambia query o "
            f"depth_search, oppure rispondi con ciò che hai."
        )
    else:
        content = "\n\n".join(
            format_chunk(
                resource,
                parent_context=resource.chunk_id not in matched_ids,
                mode=effective_mode,
            )
            for resource in new_resources
        )
        content += context.supplemental_context(new_resources)
        if any(
            not resource.source_spans and looks_truncated(resource.text)
            for resource in new_resources
        ):
            content += "\n\n" + TRUNCATED_NOTE
        if already_seen:
            content += (
                f"\n\n(Omessi {already_seen} chunk già restituiti in precedenza.)"
            )

    # L'artifact contiene solo i chunk NUOVI: quelli già visti sono stati
    # restituiti (e quindi salvati) dalla ricerca precedente.
    return trace + content, new_resources
