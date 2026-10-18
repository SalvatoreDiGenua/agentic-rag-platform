from unittest.mock import Mock, call

from app.models.validation import RelevanceGrade
from tests.helpers import make_chunk, make_validation_service


def test_grade_relevance_discards_invalid_and_duplicate_numbers():
    chunks = [make_chunk("a"), make_chunk("b")]
    service = make_validation_service(
        grade=RelevanceGrade(
            relevant_chunk_numbers=[2, 2, 0, 7, 1],
            covers_question=False,
            missing_aspects=["tempi di consegna"],
        )
    )

    grade = service.grade_relevance("domanda?", chunks)

    assert grade.relevant_chunk_numbers == [1, 2]
    assert grade.covers_question is False
    assert grade.missing_aspects == ["tempi di consegna"]


def test_from_model_uses_function_calling_for_structured_judges():
    from app.models.validation import GroundingVerdict
    from app.services.validation import ValidationService

    model = Mock()

    ValidationService.from_model(model)

    assert model.with_structured_output.call_args_list == [
        call(RelevanceGrade, method="function_calling"),
        call(GroundingVerdict, method="function_calling"),
    ]
