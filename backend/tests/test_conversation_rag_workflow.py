from uuid import uuid4

from langchain_core.messages import AIMessage, HumanMessage

from app.agents.conversational_rag import (
    EvidenceAssessment,
    GroundingReview,
    _build_workflow,
    _latest_question,
    should_retry_assessment,
)
from app.models.document import DocumentRetrievedChunk


class FakeAssessor:
    def __init__(self, assessments):
        self.assessments = list(assessments)

    def invoke(self, _messages):
        return self.assessments.pop(0)


class FakeGroundingReviewer:
    def invoke(self, _messages):
        return GroundingReview(
            grounded=True,
            unsupported_claims=[],
            revised_answer="Risposta basata sulle evidenze recuperate.",
        )


class FakeModel:
    def __init__(self, assessments):
        self.assessor = FakeAssessor(assessments)
        self.grounding_reviewer = FakeGroundingReviewer()

    def with_structured_output(self, schema):
        if schema is GroundingReview:
            return self.grounding_reviewer
        return self.assessor

    def invoke(self, _messages):
        return AIMessage(content="Risposta basata sulle evidenze recuperate.")


class FakeRetrievalService:
    def __init__(self, responses):
        self.responses = list(responses)
        self.queries = []

    def retrieve(self, query, score_threshold, top_k):
        self.queries.append((query, score_threshold, top_k))
        return self.responses.pop(0)


def chunk(text="Bitcoin è un sistema di pagamento peer-to-peer.", score=0.8):
    return DocumentRetrievedChunk(
        document_id=uuid4(),
        document_name="bitcoin.pdf",
        page_id=uuid4(),
        chunk_id=uuid4(),
        text=text,
        score=score,
    )


class FakeDocumentRepository:
    def get_document_page(self, _page_id):
        return None


def run_workflow(question, model, retrieval):
    workflow = _build_workflow(model, retrieval, document_repository=FakeDocumentRepository())
    return workflow.invoke({
        "messages": [HumanMessage(content=question)],
        "question": question,
        "query": question,
        "depth_search": "normal",
        "search_count": 0,
        "searched_queries": [],
        "resources": [],
        "assessment": {},
        "answer": "",
    })


def assessment(action, *, sufficient, suggested_query=None, missing=None):
    return EvidenceAssessment(
        sufficient=sufficient,
        covered_aspects=["definizione"],
        missing_aspects=missing or [],
        rationale="Valutazione deterministica del test.",
        action=action,
        suggested_query=suggested_query,
    )


def test_simple_question_can_be_sufficient_after_one_search():
    retrieval = FakeRetrievalService([[chunk()]])
    model = FakeModel([assessment("answer", sufficient=True)])

    result = run_workflow("Cos'è un bitcoin?", model, retrieval)

    assert len(retrieval.queries) == 1
    assert "Risposta basata" in result["answer"]
    assert result["resources"]


def test_partial_evidence_uses_one_new_targeted_query():
    retrieval = FakeRetrievalService([
        [chunk()],
        [chunk("Il mining usa proof-of-work.", score=0.7)],
    ])
    model = FakeModel([
        assessment(
            "search_again",
            sufficient=False,
            suggested_query="mining bitcoin proof-of-work",
            missing=["meccanismo di mining"],
        ),
        assessment("answer", sufficient=True),
    ])

    result = run_workflow("Spiega Bitcoin e il mining", model, retrieval)

    assert len(retrieval.queries) == 2
    assert retrieval.queries[1][0] == "mining bitcoin proof-of-work"
    assert result["answer"]


def test_empty_first_retrieval_can_retry_with_a_new_query():
    retrieval = FakeRetrievalService([
        [],
        [chunk("Il documento descrive il mining Bitcoin.", score=0.7)],
    ])
    model = FakeModel([
        assessment(
            "search_again",
            sufficient=False,
            suggested_query="mining Bitcoin",
            missing=["informazioni sul mining"],
        ),
        assessment("answer", sufficient=True),
    ])

    result = run_workflow("Spiega il mining", model, retrieval)

    assert len(retrieval.queries) == 2
    assert retrieval.queries[1][0] == "mining Bitcoin"
    assert result["resources"]


def test_no_relevant_evidence_abstains_without_scanning_document_pages():
    retrieval = FakeRetrievalService([[]])
    model = FakeModel([
        assessment("abstain", sufficient=False, missing=["informazione assente"])
    ])

    result = run_workflow("Qual è il colore del pianeta X?", model, retrieval)

    assert len(retrieval.queries) == 1
    assert not result["resources"]
    assert "Non ho trovato" in result["answer"]


def test_search_budget_is_a_hard_three_call_limit():
    retrieval = FakeRetrievalService([[chunk(f"Evidenza {i}")] for i in range(3)])
    model = FakeModel([
        assessment("search_again", sufficient=False, suggested_query="query due"),
        assessment("search_again", sufficient=False, suggested_query="query tre"),
        assessment("search_again", sufficient=False, suggested_query="query quattro"),
    ])

    result = run_workflow("Domanda complessa", model, retrieval)

    assert len(retrieval.queries) == 3
    assert len(result["resources"]) == 3
    assert result["answer"]


def test_query_text_is_preserved_including_apostrophes():
    question = "cos'è un bitcoin?"
    assert _latest_question([HumanMessage(content=question)]) == question


def test_retry_requires_a_new_query_and_remaining_budget():
    decision = assessment(
        "search_again", sufficient=False, suggested_query="Cos'è Bitcoin?"
    )
    assert not should_retry_assessment(decision, 1, ["cos'è bitcoin"])
    assert not should_retry_assessment(
        assessment("search_again", sufficient=False, suggested_query="altro"),
        3,
        ["prima", "seconda", "terza"],
    )
