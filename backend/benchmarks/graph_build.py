# Le misure sono separate per generazione dell'ontologia e indicizzazione dei documenti,
# così il costo di una fase può essere confrontato senza confonderlo con l'altra.

"""In-process ontology and graph benchmarks for an isolated test collection."""

import argparse
import json
import os
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path
from statistics import mean
from time import perf_counter
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from rapidfuzz import fuzz, process
from rdflib import RDF, RDFS, SKOS, Graph
from sqlalchemy import Engine, create_engine, select, text
from sqlalchemy.orm import Session

from app.database.collection import CollectionJobModel, CollectionOntologyModel
from app.knowledge_graph.checkpoints import GraphContinuation
from app.knowledge_graph.domain_ontology import DomainVocabulary
from app.knowledge_graph.extraction import KnowledgeExtractor
from app.knowledge_graph.indexing import (
    _make_extractor,
    index_document,
    load_graph_source,
)
from app.knowledge_graph.rdf import KG, normalize_name
from app.models.ontology import OntologySchema
from app.repositories.collection import CollectionRepository
from app.services.collection import CollectionService
from app.services.collection_jobs import (
    CollectionJobRunner,
    OntologySamplingTiming,
    generate,
)

from .graph_rag import ontology_quality
from .ontology_shapes import build_candidate_shapes, validate_candidate_graph
from .rag_quality import Digest, collection_inventory
from .reporting import git_revision

type AssertionOccurrence = tuple[str, str, int, int]


class OntologyFact(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    document_sha256: Digest
    page_number: int = Field(ge=1)
    quote: str = Field(min_length=1)
    subject: str = Field(min_length=1)
    predicate: str = Field(min_length=1)
    object_name: str = Field(min_length=1)
    subject_type: str = Field(min_length=1)
    object_type: str = Field(min_length=1)
    subject_aliases: tuple[str, ...] = ()
    object_aliases: tuple[str, ...] = ()


class OntologyGold(BaseModel):
    model_config = ConfigDict(extra="forbid")

    classes: tuple[str, ...]
    parents: tuple[tuple[str, str], ...] = ()
    relations: tuple[tuple[str, str, str], ...] = ()
    aliases: dict[str, str] = Field(default_factory=dict)
    dev_documents: dict[Digest, str] = Field(default_factory=dict)
    test_documents: dict[Digest, str] = Field(default_factory=dict)
    facts: tuple[OntologyFact, ...] = ()


@dataclass(frozen=True)
class OntologyExtraction:
    facts: tuple[OntologyFact, ...]
    invalid_evidence: int = 0


@dataclass(frozen=True)
class OntologyScore:
    true_positives: int
    false_positives: int
    false_negatives: int
    precision: float
    recall: float


@dataclass(frozen=True)
class OntologyMetrics:
    classes: OntologyScore
    parents: OntologyScore
    relations: OntologyScore
    synonyms: OntologyScore
    heldout_facts: OntologyScore
    macro_precision: float
    macro_recall: float
    invalid_evidence: int


def _score(actual: set, expected: set) -> OntologyScore:
    hits = len(actual & expected)
    return OntologyScore(
        hits,
        len(actual - expected),
        len(expected - actual),
        hits / len(actual) if actual else 0.0,
        hits / len(expected) if expected else 0.0,
    )


def evaluate_ontology(
    schema: OntologySchema, gold: OntologyGold, extraction: OntologyExtraction
) -> OntologyMetrics:
    def identifier(value: str) -> str:
        return gold.aliases.get(value, value)

    aliases = {
        normalize_name(key): normalize_name(value)
        for key, value in gold.aliases.items()
    }
    vocabulary_ids = {*gold.classes, *(relation[0] for relation in gold.relations)}

    def normalized_label(value: str) -> str:
        value = normalize_name(value)
        return aliases.get(value, value)

    labels_by_type: dict[str, set[str]] = {}
    for fact in gold.facts:
        labels_by_type.setdefault(identifier(fact.subject_type), set()).add(
            normalized_label(fact.subject)
        )
        labels_by_type.setdefault(identifier(fact.object_type), set()).add(
            normalized_label(fact.object_name)
        )

    def endpoint(label: str, alternatives: tuple[str, ...], type_id: str) -> str:
        canonical = normalized_label(label)
        expected = labels_by_type.get(type_id, set())
        candidates = {
            canonical,
            *(normalized_label(alias) for alias in alternatives),
        } & expected
        return next(iter(candidates)) if len(candidates) == 1 else canonical

    def normalized_fact(fact: OntologyFact) -> tuple:
        subject_type, object_type = (
            identifier(fact.subject_type),
            identifier(fact.object_type),
        )
        # La qualità della relazione e la provenienza testuale hanno misure distinte.
        return (
            fact.document_sha256,
            fact.page_number,
            endpoint(fact.subject, fact.subject_aliases, subject_type),
            identifier(fact.predicate),
            endpoint(fact.object_name, fact.object_aliases, object_type),
            subject_type,
            object_type,
        )

    scores = (
        _score({identifier(item.id) for item in schema.classes}, set(gold.classes)),
        _score(
            {
                (identifier(item.id), identifier(item.parent_id))
                for item in schema.classes
                if item.parent_id
            },
            set(gold.parents),
        ),
        _score(
            {
                (identifier(item.id), identifier(item.domain), identifier(item.range))
                for item in schema.relations
            },
            set(gold.relations),
        ),
    )
    measured = [
        score
        for score in scores
        if score.true_positives or score.false_negatives or score.false_positives
    ]
    return OntologyMetrics(
        *scores,
        _score(
            {
                (normalize_name(alias), identifier(item.id))
                for item in (*schema.classes, *schema.relations)
                for alias in item.synonyms
            },
            {
                (normalize_name(alias), target)
                for alias, target in gold.aliases.items()
                if target in vocabulary_ids
            },
        ),
        _score(
            {normalized_fact(fact) for fact in extraction.facts},
            {normalized_fact(fact) for fact in gold.facts},
        ),
        mean(score.precision for score in measured) if measured else 0.0,
        mean(score.recall for score in measured) if measured else 0.0,
        extraction.invalid_evidence,
    )


def verify_ontology_holdout(dev: Mapping[str, str], test: Mapping[str, str]) -> None:
    if (
        not dev
        or not test
        or set(dev) & set(test)
        or set(dev.values()) & set(test.values())
    ):
        raise ValueError(
            "Ontology development and evaluation require disjoint documents and families."
        )


def _collect_facts(
    graph: Graph,
    vocabulary: DomainVocabulary,
    document_id: UUID,
    document_sha256: str,
    pages: Mapping[UUID, tuple[int, str]],
) -> OntologyExtraction:
    class_ids = {vocabulary.class_uri(value): value for value in vocabulary.class_ids}
    predicate_ids = {
        vocabulary.predicate_uri(value): value for value in vocabulary.predicate_ids
    }
    facts = []
    invalid = 0
    for statement in graph.subjects(RDF.type, KG.Relation):
        subject = graph.value(statement, RDF.subject)
        object_ = graph.value(statement, RDF.object)
        predicate = predicate_ids.get(graph.value(statement, RDF.predicate))
        subject_type = (
            class_ids.get(graph.value(subject, RDF.type)) if subject else None
        )
        object_type = class_ids.get(graph.value(object_, RDF.type)) if object_ else None
        if not (subject and object_ and predicate and subject_type and object_type):
            continue
        evidence = list(graph.objects(statement, KG.hasEvidence))
        if not evidence:
            invalid += 1
        for source in evidence:
            try:
                page_node = graph.value(source, KG.sourcePage)
                page_id = UUID(str(page_node).rsplit("/", 1)[-1])
                page_number, text = pages[page_id]
                start, end = (
                    int(graph.value(source, KG.startOffset)),
                    int(graph.value(source, KG.endOffset)),
                )
                quote = str(graph.value(source, KG.quote) or "")
                if (
                    graph.value(source, KG.sourceDocument)
                    != KG[f"document/{document_id}"]
                    or graph.value(page_node, KG.pageNumber).toPython() != page_number
                    or not 0 <= start < end <= len(text)
                    or text[start:end] != quote
                ):
                    raise ValueError("Invalid RDF source evidence.")
            except (TypeError, ValueError, KeyError, AttributeError):
                invalid += 1
                continue
            labels = [
                sorted(map(str, graph.objects(entity, RDFS.label)))
                for entity in (subject, object_)
            ]
            if all(labels):
                facts.append(
                    OntologyFact(
                        document_sha256=document_sha256,
                        page_number=page_number,
                        quote=quote,
                        subject=labels[0][0],
                        predicate=predicate,
                        object_name=labels[1][0],
                        subject_type=subject_type,
                        object_type=object_type,
                        subject_aliases=tuple(labels[0][1:]),
                        object_aliases=tuple(labels[1][1:]),
                    )
                )
    return OntologyExtraction(tuple(facts), invalid)


def _proposal_evidence_violations(
    schema: OntologySchema, samples: list[dict[str, str]]
) -> int:
    excerpts: dict[tuple[str, str], list[str]] = {}
    for sample in samples:
        key = sample["document_id"], sample["page_id"]
        excerpts.setdefault(key, []).append(sample["text"])

    violations = 0
    for item in (*schema.classes, *schema.relations):
        if not item.evidence:
            violations += 1
        for evidence in item.evidence:
            key = str(evidence.document_id), str(evidence.page_id)
            if not any(evidence.quote in excerpt for excerpt in excerpts.get(key, ())):
                violations += 1
    return violations


def entity_candidate_counts(
    entities: Iterable[tuple[UUID, str, str]],
) -> dict[str, int]:
    unique = sorted(
        {
            (kind, normalized, document_id)
            for document_id, kind, label in entities
            if (normalized := normalize_name(label))
        }
    )
    considered = unique[:500]
    pairs = set()
    for index, (kind, label, document_id) in enumerate(considered):
        candidates = {
            other_index: other_label
            for other_index, (other_kind, other_label, other_document) in enumerate(
                considered
            )
            if other_kind == kind
            and other_document != document_id
            and other_label != label
        }
        for _, _, other_index in process.extract(
            label, candidates, scorer=fuzz.ratio, score_cutoff=90, limit=5
        ):
            pairs.add(tuple(sorted((index, other_index))))
    return {
        "considered": len(considered),
        "omitted": len(unique) - len(considered),
        "cross_document_candidates": len(pairs),
    }


def _review_entities(graph: Graph, vocabulary: DomainVocabulary, document_id: UUID):
    classes = {vocabulary.class_uri(kind) for kind in vocabulary.class_ids}
    for entity in set(graph.subjects(KG.hasEvidence, None)):
        kinds = classes.intersection(graph.objects(entity, RDF.type))
        if kinds:
            labels = list(graph.objects(entity, SKOS.prefLabel)) or list(
                graph.objects(entity, RDFS.label)
            )
            if labels:
                label = min(map(str, labels))
                for kind in kinds:
                    yield document_id, str(kind), label


def qualify_ontology(
    engine: Engine, gold: OntologyGold, dev_id: UUID, test_id: UUID
) -> list[dict]:
    verify_ontology_holdout(gold.dev_documents, gold.test_documents)
    if not gold.facts or any(
        fact.document_sha256 not in gold.test_documents for fact in gold.facts
    ):
        raise ValueError("Expected facts must annotate the held-out corpus.")
    with Session(
        engine.execution_options(isolation_level="REPEATABLE READ")
    ) as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        dev_inventory = collection_inventory(session, dev_id)
        test_inventory = collection_inventory(session, test_id)
        for inventory, expected in (
            (dev_inventory, gold.dev_documents),
            (test_inventory, gold.test_documents),
        ):
            if Counter(item.sha256 for item in inventory.values()) != Counter(
                expected.keys()
            ):
                raise ValueError(
                    "Each benchmark collection must match its frozen ontology manifest."
                )
        repository = CollectionRepository(session)
        samples_by_policy = {
            diversify: repository.samples(dev_id, diversify=diversify)
            for diversify in (False, True)
        }
        test_sources = {
            document_id: load_graph_source(session, document_id)
            for document_id in test_inventory
        }

    reports = []
    for diversify, samples in samples_by_policy.items():
        started = perf_counter()
        schema = generate("ontology", samples, require_evidence=True)
        invalid_proposal_evidence = _proposal_evidence_violations(schema, samples)
        module = _make_extractor()
        module.slice_seconds = 600
        module.resolve_document_acronyms = False
        vocabulary = DomainVocabulary(schema, test_id)
        extractor = module.for_collection(test_id, vocabulary)
        shapes = build_candidate_shapes(schema, test_id)
        facts, invalid = [], 0
        review_entities = []
        violations: Counter[str] = Counter()
        for document_id, document in test_inventory.items():
            pages, chunks = test_sources[document_id]
            graph = extractor.extract(document_id, pages, chunks)
            review_entities.extend(_review_entities(graph, vocabulary, document_id))
            _, errors = validate_candidate_graph(graph, shapes)
            extraction = _collect_facts(
                graph,
                vocabulary,
                document_id,
                document.sha256,
                {page.id: (page.page_number, page.text) for page in pages},
            )
            violations.update(errors)
            facts.extend(extraction.facts)
            invalid += extraction.invalid_evidence
        reports.append(
            {
                "diversify": diversify,
                "require_evidence": True,
                "elapsed_seconds": perf_counter() - started,
                "sample_count": len(samples),
                "sample_chars": sum(len(sample["text"]) for sample in samples),
                "proposal_evidence_violations": invalid_proposal_evidence,
                "shape_violations": dict(violations),
                "entity_review": entity_candidate_counts(review_entities),
                **asdict(
                    evaluate_ontology(
                        schema, gold, OntologyExtraction(tuple(facts), invalid)
                    )
                ),
            }
        )
    return reports


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ontology-gold", required=True, type=Path)
    parser.add_argument("--dev-collection-id", required=True, type=UUID)
    parser.add_argument("--test-collection-id", required=True, type=UUID)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    dsn = os.getenv("TEST_DATABASE_URL")
    allowed = {
        f"postgresql+psycopg://usability_test:usability_local_test@{host}:55434/usability_ingestion_test"
        for host in ("127.0.0.1", "host.docker.internal")
    }
    if dsn not in allowed:
        parser.error(
            "Use the dedicated ontology qualification database in TEST_DATABASE_URL."
        )
    from app.config import get_settings

    manifest = args.ontology_gold.read_bytes()
    gold = OntologyGold.model_validate_json(manifest)
    engine = create_engine(dsn)
    try:
        results = qualify_ontology(
            engine, gold, args.dev_collection_id, args.test_collection_id
        )
    finally:
        engine.dispose()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    settings = get_settings()
    report = {
        "commit": git_revision(),
        "gold_sha256": sha256(manifest).hexdigest(),
        "dev_collection_id": str(args.dev_collection_id),
        "test_collection_id": str(args.test_collection_id),
        "ontology_model": settings.ontology_model,
        "graph_extraction_model": settings.graph_extraction_model,
        "profiles": results,
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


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


if __name__ == "__main__":
    main()
