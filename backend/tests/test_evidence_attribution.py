# La pertinenza abilita il passaggio al grounding. Le fonti della risposta dipendono poi
# dalle citazioni valide riferite alle singole affermazioni.

"""Regression tests for grading gates and traceable source attribution."""

from uuid import uuid4

from langchain_core.runnables import RunnableLambda

from app.agents.tools.check_answer_grounding import check_answer_grounding
from app.agents.tools.grade_retrieved_chunks import grade_retrieved_chunks
from app.agents.tools.search_knowledge_base import search_knowledge_base
from app.models.validation import GroundingVerdict, RelevanceGrade, SupportedClaim
from app.services.validation import GROUNDING_SYSTEM_PROMPT, ValidationService
from tests.helpers import FakeRetrievalService, make_chunk, make_context, runtime_for


def _validation(grader, checker):
    return ValidationService(RunnableLambda(grader), RunnableLambda(checker))


def test_search_results_must_be_graded_before_grounding():
    unix = make_chunk("The file system contains a root directory.", 0.9)
    seen = []
    ctx = make_context(
        FakeRetrievalService([unix]),
        _validation(
            lambda _: RelevanceGrade(
                relevant_chunk_numbers=[1], covers_question=True, missing_aspects=[]
            ),
            lambda messages: (
                seen.append(messages[1][1])
                or GroundingVerdict(
                    grounded=True,
                    supported_claims=[
                        SupportedClaim(
                            claim="Unix usa una directory radice.", evidence_numbers=[1]
                        )
                    ],
                )
            ),
        ),
    )
    rt = runtime_for(ctx)

    search_knowledge_base.func(
        query="unix root directory", depth_search="normal", runtime=rt
    )
    blocked = check_answer_grounding.func(
        draft_answer="Unix usa una directory radice.", runtime=rt
    )
    assert "Grounding BLOCCATO" in blocked
    assert ctx.grounding_checks == 0
    assert seen == []

    grade_retrieved_chunks.func(question="Filesystem Unix?", runtime=rt)
    message = check_answer_grounding.func(
        draft_answer="Unix usa una directory radice.", runtime=rt
    )
    assert "VERIFICATA" in message
    assert ctx.verification_status == "verified"
    assert [c.chunk_id for c in ctx.verified_retrieved_chunks()] == [unix.chunk_id]
    assert ctx.verified_claims == [
        {
            "claim": "Unix usa una directory radice.",
            "chunk_ids": [unix.chunk_id],
            "page_ids": [],
        }
    ]


def test_relaxed_search_must_grade_all_pending_and_drop_transformer_chunks():
    unix = make_chunk(
        "UNIX provides hierarchical directories, mount and file operations.",
        0.9,
        "unix.pdf",
    )
    irrelevant = make_chunk(
        "Transformer encoder attention matrices and heads.",
        0.34,
        "attention_is_all_you_need.pdf",
    )
    grounding_prompts = []
    grade_prompts = []

    def grader(messages):
        grade_prompts.append(messages[1][1])
        return RelevanceGrade(
            relevant_chunk_numbers=[1],
            covers_question=False,
            missing_aspects=["inode details"],
        )

    def checker(messages):
        grounding_prompts.append(messages[1][1])
        return GroundingVerdict(
            grounded=True,
            supported_claims=[
                SupportedClaim(
                    claim="Unix usa directory gerarchiche.",
                    evidence_numbers=[1],
                )
            ],
        )

    ctx = make_context(
        FakeRetrievalService([unix, irrelevant]), _validation(grader, checker)
    )
    ctx.tool_reuse_enabled = True
    rt = runtime_for(ctx)

    search_knowledge_base.func(
        query="Unix filesystem", depth_search="normal", runtime=rt
    )
    grade_retrieved_chunks.func(question="Filesystem Unix?", runtime=rt)
    grade_retrieved_chunks.func(question="Filesystem Unix?", runtime=rt)
    assert ctx.grade_reuse_hits == 1
    search_knowledge_base.func(query="Unix inode", depth_search="relaxed", runtime=rt)
    assert irrelevant.chunk_id in ctx.pending_grade_ids

    blocked = check_answer_grounding.func(
        draft_answer="Unix usa directory gerarchiche.", runtime=rt
    )
    assert "Grounding BLOCCATO" in blocked
    assert ctx.grounding_checks == 0

    # Even if the agent passes only the previous Unix chunk, the grade must
    # include ALL pending chunks returned by the relaxed search.
    grade_retrieved_chunks.func(
        question="Filesystem Unix?",
        chunk_ids=[str(unix.chunk_id)],
        runtime=rt,
    )
    assert len(grade_prompts) == 2
    assert "attention matrices" in grade_prompts[-1]
    assert not ctx.pending_grade_ids
    assert irrelevant.chunk_id in ctx.rejected_chunk_ids

    reply = check_answer_grounding.func(
        draft_answer="Unix usa directory gerarchiche.", runtime=rt
    )
    assert "VERIFICATA" in reply
    assert "attention matrices" not in grounding_prompts[-1]
    assert "unix.pdf" in grounding_prompts[-1]
    assert {c.document_name for c in ctx.verified_retrieved_chunks()} == {"unix.pdf"}
    assert ctx.verified_claims[0]["chunk_ids"] == [unix.chunk_id]


def test_only_claim_cited_passages_are_returned_not_all_graded_candidates():
    directory = make_chunk("Unix has root and subdirectories.", 0.91, "unix.pdf")
    mount = make_chunk("Mount connects a removable volume.", 0.7, "unix.pdf")
    other = make_chunk("A different topic.", 0.6, "attention_is_all_you_need.pdf")
    ctx = make_context()
    ctx.register([directory, mount, other])
    ctx.mark_verified(
        "Unix ha directory gerarchiche.",
        [directory, mount, other],
        [
            SupportedClaim(
                claim="Unix ha directory gerarchiche.", evidence_numbers=[1]
            ),
        ],
    )
    assert [c.chunk_id for c in ctx.verified_retrieved_chunks()] == [directory.chunk_id]
    assert ctx.verified_claims == [
        {
            "claim": "Unix ha directory gerarchiche.",
            "chunk_ids": [directory.chunk_id],
            "page_ids": [],
        }
    ]


def test_out_of_range_claim_citation_is_discarded_without_inventing_resources():
    chunk = make_chunk("Unix is hierarchical.", 0.9)
    ctx = make_context()
    ctx.register([chunk])
    ctx.mark_verified(
        "Unix è gerarchico.",
        [chunk],
        [SupportedClaim(claim="Unix è gerarchico.", evidence_numbers=[42, 0])],
    )
    assert ctx.verified_retrieved_chunks() == []
    assert ctx.verified_claims == []


def test_read_write_and_close_must_not_be_implicitly_treated_as_returning_descriptors():
    assert "open/create" in GROUNDING_SYSTEM_PROMPT
    assert "read/write/close" in GROUNDING_SYSTEM_PROMPT
    assert "RESTITUISCANO" in GROUNDING_SYSTEM_PROMPT


def test_page_support_is_attributed_to_page_not_arbitrary_chunk():
    from tests.helpers import page_details

    page_id = uuid4()
    retrieved = make_chunk(
        "A truncated sentence about the filesystem...", 0.9, page_id=page_id
    )
    page = page_details(page_id, "The root filesystem supports directories.")
    ctx = make_context()
    ctx.register([retrieved])
    ctx.register_page(page, page.text)
    # The judge only cited the full page, not the retrieved excerpt.
    ctx.mark_verified(
        "Unix usa directory.",
        [retrieved, ctx.pages_read[page_id]],
        [SupportedClaim(claim="Unix usa directory.", evidence_numbers=[2])],
    )
    assert ctx.verified_retrieved_chunks() == []
    assert ctx.verified_claims == [
        {
            "claim": "Unix usa directory.",
            "chunk_ids": [],
            "page_ids": [page_id],
        }
    ]
