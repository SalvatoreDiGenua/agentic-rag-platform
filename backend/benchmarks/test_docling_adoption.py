# Le fixture PDF esercitano i criteri di adozione senza caricare i modelli Docling,
# compreso il caso di scansioni senza testo estraibile.

"""Exercise the PDF fixtures and adoption gate without Docling models."""

from copy import deepcopy

import pytest

from app.errors import InvalidDocumentError
from benchmarks.docling_adoption import case_is_usable, fixtures, run_baseline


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


@pytest.mark.parametrize(
    ("name", "pages", "markers"),
    [
        ("blank_repeated", [1, 3], 2),
        ("two_columns", [1], 6),
        ("rotated", [1], 2),
        ("table", [1], 4),
        ("scanned", [], 0),
    ],
)
def test_pypdf_reports_page_markers_and_offsets(name, pages, markers):
    content, expected = next(
        (content, expected)
        for fixture_name, content, expected in fixtures()
        if fixture_name == name
    )
    report = run_baseline(name, content, expected)
    assert report["nonblank_page_numbers"] == pages
    assert report["markers_recovered"] == markers
    assert report["markers_expected"] == sum(map(len, expected.values()))
    assert report["source_spans_valid"] is bool(pages)
    assert report.get("no_text", False) is (not pages)


def test_pypdf_parse_error_is_distinct_from_a_textless_scan():
    with pytest.raises(InvalidDocumentError, match="Could not extract"):
        run_baseline("broken", b"%PDF-1.7\ntruncated", {})
