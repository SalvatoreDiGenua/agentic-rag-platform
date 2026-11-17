"""Evaluation gate tests; run inside the optional Docling CPU image."""

from copy import deepcopy

import pytest

from benchmarks.docling_adoption import case_is_usable


def usable():
    return {
        "status": "ConversionStatus.SUCCESS",
        "chunks": 1,
        "span_count": 1,
        "source_spans_valid": True,
        "nonblank_page_numbers": [1, 3],
        "expected_page_numbers": [1, 3],
        "marker_checks": {"1": True, "3": True},
        "reading_order_valid": None,
        "table_rows_valid": None,
    }


def test_complete_controlled_case_can_pass():
    assert case_is_usable(usable())


@pytest.mark.parametrize(
    "change",
    [
        {"status": "ConversionStatus.PARTIAL_SUCCESS"},
        {"chunks": 0},
        {"span_count": 0},
        {"source_spans_valid": False},
        {"nonblank_page_numbers": [1, 2]},
        {"marker_checks": {}},
        {"marker_checks": {"1": True, "3": False}},
        {"expected_page_numbers": None},
        {"reading_order_valid": False},
        {"table_rows_valid": False},
    ],
)
def test_incomplete_or_unannotated_case_cannot_be_promoted(change):
    report = deepcopy(usable())
    report.update(change)
    assert not case_is_usable(report)
