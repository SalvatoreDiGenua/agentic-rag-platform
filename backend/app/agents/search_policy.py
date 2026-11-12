import unicodedata

from langchain_core.runnables import RunnableConfig

from ..models.query_understanding import (
    QueryInterpretation,
    QueryVariant,
    SearchDecision,
    SearchKnowledgeBaseSearchMode,
)
from ..models.retrieval import RetrievalMode
from .context import KnowledgeBaseContext


def _normalized(query: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", query).casefold().split())


def prepare_search(
    query: str,
    depth: SearchKnowledgeBaseSearchMode,
    context: KnowledgeBaseContext,
    *,
    config: RunnableConfig | None = None,
) -> SearchDecision:
    """Select one bounded query. Caller must hold the grounding phase gate."""

    def stop(reason: str) -> SearchDecision:
        context.policy_stop_reason = reason
        return SearchDecision(None, depth, reason)

    if context.grounding_checks:
        return stop("grounding_started")
    if context.search_count >= context.max_searches:
        return stop("exhausted")
    if context.policy_stop_reason:
        return SearchDecision(None, depth, context.policy_stop_reason)
    if context.interpretation is None:
        question = (
            context.original_question or context.routed_standalone_question or query
        )
        candidates = (
            context.retrieval_service.graph_candidates(query)
            if context.retrieval_mode != RetrievalMode.VECTOR
            else []
        )
        if context.planner is None:
            result = QueryInterpretation(
                standalone_question=question[:4000],
                primary=QueryVariant(query=query[:512]),
            )
        else:
            context.planner_call_count += 1
            result = context.planner.interpret(
                question,
                context.prior_messages[-4:],
                query,
                candidates[:64],
                config=config,
            )
        context.interpretation = result
        context.planner_status = result.planner_status
        context.planner_duration_ms = result.planner_duration_ms
    interpretation = context.interpretation
    if interpretation.clarification_question:
        return stop("ambiguous")
    variant = interpretation.primary
    if context.search_attempts:
        variant = interpretation.recovery or variant
        aspects = [a[:160] for a in context.missing_aspects[:3] if a.strip()]
        if aspects:
            variant = variant.model_copy(
                update={"query": (variant.query + " " + "; ".join(aspects))[:512]}
            )
        previous = context.search_attempts[-1]
        same_query = _normalized(variant.query) == _normalized(previous.query)
        if context.retrieval_mode != RetrievalMode.VECTOR:
            seeds = context.retrieval_service.graph_seed_ids(
                variant.query, variant.entity_ids
            )
            same_seeds = set(seeds) == set(previous.entity_ids)
            same_intent = variant.intent == previous.intent
            if context.retrieval_mode == RetrievalMode.GRAPH and (
                same_seeds and same_intent and (same_query or not aspects)
            ):
                return stop("duplicate")
            if same_query and depth == previous.depth and same_seeds and same_intent:
                return stop("duplicate")
        elif same_query and depth == previous.depth:
            return stop("duplicate")
    return SearchDecision(variant, depth)
