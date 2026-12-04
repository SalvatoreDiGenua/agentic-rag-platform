# Le misure sono separate per generazione dell'ontologia e indicizzazione dei documenti,
# così il costo di una fase può essere confrontato senza confonderlo con l'altra.

"""In-process ontology and graph benchmarks for an isolated test collection."""

from collections.abc import Callable
from dataclasses import asdict
from time import perf_counter
from uuid import UUID

from rdflib import RDF
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.database.collection import CollectionJobModel, CollectionOntologyModel
from app.knowledge_graph.checkpoints import GraphContinuation
from app.knowledge_graph.extraction import KnowledgeExtractor
from app.knowledge_graph.indexing import index_document
from app.knowledge_graph.rdf import KG
from app.models.ontology import OntologySchema
from app.repositories.collection import CollectionRepository
from app.services.collection import CollectionService
from app.services.collection_jobs import (
    CollectionJobRunner,
    OntologySamplingTiming,
    generate,
)

from .graph_rag import ontology_quality

type AssertionOccurrence = tuple[str, str, int, int]


def benchmark_ontology_proposals(
    engine: Engine,
    collection_id: UUID,
    *,
    generator: Callable[[str, list[dict[str, str]]], OntologySchema],
    reference: OntologySchema,
) -> list[dict]:
    """Run both jobs in the same dedicated collection and leave their drafts unapproved."""
    gold = {
        (str(evidence.document_id), str(evidence.page_id), evidence.quote)
        for item in [*reference.classes, *reference.relations]
        for evidence in item.evidence
    }

    def run(diversify: bool) -> dict:
        candidate = None
        covered = 0
        timings: list[OntologySamplingTiming] = []

        def propose(kind, samples):
            nonlocal candidate, covered
            excerpts = {
                (sample["document_id"], sample["page_id"]): sample["text"]
                for sample in samples
            }
            covered = sum(
                quote in excerpts.get((doc, page), "") for doc, page, quote in gold
            )
            result = (
                generate(kind, samples, require_evidence=diversify)
                if generator is generate
                else generator(kind, samples)
            )
            candidate = OntologySchema.model_validate(result)
            return candidate

        with Session(engine) as session:
            CollectionService(CollectionRepository(session)).queue_ontology(
                collection_id
            )
            job_id, revision = session.execute(
                select(CollectionJobModel.id, CollectionJobModel.revision).where(
                    CollectionJobModel.collection_id == collection_id,
                    CollectionJobModel.kind == "ontology",
                )
            ).one()
        runner = CollectionJobRunner(
            engine, generator=propose, diversify_ontology_samples=diversify
        )
        runner.run_once(job_id=job_id, revision=revision, on_sampled=timings.append)
        with Session(engine) as session:
            job = session.get(CollectionJobModel, job_id)
            if job is None or job.revision != revision:
                raise RuntimeError("The benchmark ontology job revision was replaced.")
            proposal = (
                session.scalar(
                    select(CollectionOntologyModel)
                    .where(CollectionOntologyModel.collection_id == collection_id)
                    .order_by(CollectionOntologyModel.version.desc())
                    .limit(1)
                )
                if job.status == "ready"
                else None
            )
            return {
                "collection_id": str(collection_id),
                "diversify": diversify,
                "job_status": job.status,
                "proposal_status": proposal.status if proposal is not None else None,
                "sampling": proposal.generation_metadata
                if proposal is not None
                else None,
                "selection_recall": covered / len(gold) if gold and timings else None,
                "proposed_quality": ontology_quality(candidate, reference)
                if candidate is not None
                else None,
                "quality": (
                    ontology_quality(
                        OntologySchema.model_validate(proposal.schema_json), reference
                    )
                    if proposal is not None
                    else None
                ),
                **(
                    asdict(timings[0])
                    if timings
                    else {
                        "claim_seconds": None,
                        "prepare_lock_seconds": None,
                        "sampling_seconds": None,
                    }
                ),
            }

    return [run(False), run(True)]


def benchmark_document_index(
    engine: Engine,
    extractor: KnowledgeExtractor,
    document_id: UUID,
    *,
    collection_id: UUID,
    reference: set[AssertionOccurrence] | None = None,
) -> dict:
    """Index to completion. Compare variants on matching fresh copies of the test data."""
    started = perf_counter()
    slices = model_calls = 0
    usage: tuple[int, int] | None = None
    while True:
        try:
            graph = index_document(
                engine, extractor, document_id, expected_collection_id=collection_id
            )
        except GraphContinuation:
            graph = None
        slices += 1
        model_calls += extractor.counts.model_calls
        if extractor.token_usage is not None:
            previous_in, previous_out = usage or (0, 0)
            input_tokens, output_tokens = extractor.token_usage
            usage = (previous_in + input_tokens, previous_out + output_tokens)
        if graph is not None:
            break
        if not extractor.counts.model_calls:
            raise RuntimeError("The graph benchmark continued without a model call.")

    assertions = set(graph.subjects(RDF.type, KG.Relation))
    occurrences = {
        (
            str(assertion),
            str(graph.value(source, KG.sourcePage)),
            int(graph.value(source, KG.startOffset)),
            int(graph.value(source, KG.endOffset)),
        )
        for assertion in assertions
        for source in graph.objects(assertion, KG.hasEvidence)
    }
    matched = len(occurrences & reference) if reference is not None else None
    input_tokens, output_tokens = usage or (None, None)
    return {
        "collection_id": str(collection_id),
        "document_id": str(document_id),
        "reuse_identical_inputs": extractor.reuse_identical_inputs,
        "slices": slices,
        "model_calls": model_calls,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "elapsed_seconds": perf_counter() - started,
        "assertions": len(assertions),
        "occurrences": len(occurrences),
        "span_precision": matched / len(occurrences)
        if matched is not None and occurrences
        else None,
        "span_recall": matched / len(reference) if reference else None,
        "missing_quote": extractor.counts.missing_quote,
        "unresolved_entity": extractor.counts.unresolved_entity,
        "incompatible_relation": extractor.counts.incompatible_relation,
    }
