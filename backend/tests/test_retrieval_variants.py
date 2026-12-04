# Il confronto usa le stesse domande e misura esplicitamente la profondità dei candidati
# per attribuire le differenze alla variante di ricerca.

from contextlib import contextmanager

from app.models.retrieval import RetrievalMode
from app.services.retrieval import RetrievalOutcome
from benchmarks.graph_rag import Dataset, Question, Reference
from tests.helpers import make_chunk


def test_same_questions_and_candidate_depth_in_controlled_ablation():
    from benchmarks.retrieval_variants import run

    gold = Reference(
        document="manuale.pdf", page=2, quote="ART-6.2 establishes the limit."
    )
    question = Question(
        id="code",
        query="ART-6.2",
        category="rare_term",
        evidence=[gold],
        reference_answer=gold.quote,
        required_phrases=["ART-6.2"],
    )
    case = Dataset(corpus="synthetic", questions=[question])
    leaf = make_chunk(gold.quote).model_copy(update={"page_number": 2})
    calls = []

    class Retrieval:
        def retrieve_mode(self, query, mode, **kwargs):
            calls.append((query, mode, kwargs))
            channel = "lexical" if kwargs["lexical"] else "vector"
            return RetrievalOutcome(
                [leaf],
                RetrievalMode.HYBRID,
                graph_status="not_indexed",
                experimental_channels={leaf.chunk_id: [channel]},
            )

    @contextmanager
    def fresh_service():
        yield Retrieval()

    report = run(case, fresh_service, top_k=10, passes=3)

    assert len(report["rows"]) == 24
    assert len(calls) == 33  # cold baseline, full warm-up, then three measured passes
    assert all(
        query == "ART-6.2" and mode == RetrievalMode.HYBRID for query, mode, _ in calls
    )
    for arm in ("baseline", "A", "B", "C"):
        assert report["summary"]["by_regime"][f"uniform/{arm}"]["overall"][
            "recall_at_k"
        ] == {
            "mean": 1.0,
            "observed": 3,
        }
    assert {kwargs["candidate_k"] for _, _, kwargs in calls} == {None, 20}
    for row in report["rows"]:
        assert row["graph_status"] == "not_indexed"
        assert row["reciprocal_rank"] == 1
        assert row["primary_group"] == "identifiers"
        assert row["verified_graph_paths"] == []
        if row["regime"].endswith(("/B", "/C")):
            assert row["evidence_mode"] == "lexical"
            assert row["experimental_channels"] == {str(leaf.chunk_id): ["lexical"]}


def test_ann_report_uses_same_scope_and_threshold():
    from benchmarks.retrieval_variants import summarize_ann

    exact = [str(index) for index in range(10)]
    rows = [
        {
            "ann_ids": exact[:-1] if index < 2 else exact,
            "exact_ids": exact,
            "comparison": "ann/exact",
            "selectivity_band": "1%-10%",
            "ann_latency_ms": index,
            "exact_latency_ms": 10 + index,
            "exact_boundary_tie": False,
        }
        for index in range(8)
    ]
    rows.append(
        {
            "ann_ids": [],
            "exact_ids": [],
            "comparison": "exact/exact",
            "selectivity_band": "<1%",
            "ann_latency_ms": 100,
            "exact_latency_ms": 200,
            "exact_boundary_tie": True,
        }
    )

    report = summarize_ann(rows, top_k=10)

    assert report["overall"]["underfill_rate"] == 2 / 8
    assert report["overall"]["underfill_eligible_queries"] == 8
    assert report["overall"]["ann_recall"] == 0.975
    assert report["overall"]["ann_p95_ms"] == 100
    assert report["overall"]["exact_p95_ms"] == 200
    assert report["overall"]["exact_boundary_ties"] == 1
    assert report["by_selectivity"]["<1%"]["underfill_rate"] is None
