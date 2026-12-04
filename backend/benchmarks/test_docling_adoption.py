# Le fixture PDF esercitano i criteri di adozione senza caricare i modelli Docling,
# compreso il caso di scansioni senza testo estraibile.

"""Exercise the PDF fixtures and adoption gate without Docling models."""

from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import SecretStr

import benchmarks.docling_adoption as benchmark
from app.errors import DocumentCapacityError, InvalidDocumentError
from app.models.document import Document
from app.services import pdf_layout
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
        {"block_offsets_valid": False},
        {"embedding_budget_valid": False},
        {"structural_fallback": True},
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


def _item(text, page, label="text", **properties):
    return SimpleNamespace(
        text=text,
        label=label,
        prov=[] if page is None else [SimpleNamespace(page_no=page)],
        **properties,
    )


def _conversion(items, numbers):
    return SimpleNamespace(
        status="ConversionStatus.SUCCESS",
        document=SimpleNamespace(
            pages=dict.fromkeys(numbers),
            iterate_items=lambda **kwargs: ((item, 0) for item in items),
        ),
    )


@pytest.mark.parametrize(
    "name,content,expected",
    list(fixtures()),
    ids=lambda v: v if isinstance(v, str) else None,
)
def test_docling_blocks_preserve_physical_pages_and_exact_offsets(
    monkeypatch, name, content, expected
):
    rows = (("Item", "Quantity", "Price"), ("Rotor", "7", "42"), ("Brake", "3", "18"))
    if name == "table":
        grid = [
            [SimpleNamespace(text=text, column_header=index == 0) for text in row]
            for index, row in enumerate(rows)
        ]
        items = [
            _item("Spares", 1, "section_header", level=1),
            _item(
                "", 1, "table", self_ref="#/tables/0", data=SimpleNamespace(grid=grid)
            ),
        ]
        excerpts = ["Spares", *map("\t".join, rows)]
    else:
        items = [
            _item(text, number)
            for number, markers in expected.items()
            for text in markers
        ]
        excerpts = [item.text for item in items]
    monkeypatch.setattr(
        pdf_layout,
        "_convert_docling",
        lambda *args: _conversion(items, range(1, max(expected) + 1)),
    )
    document = Document(
        id=uuid4(), name=f"{name}.pdf", content=content, uploaded_at=None
    )
    parsed = pdf_layout.parse_pdf(
        document,
        profile="docling",
        check=lambda: None,
        max_pages=4,
        max_text_chars=4096,
    )

    by_page = {page.page_number: page.text for page in parsed.pages}
    assert sorted(by_page) == sorted(expected)
    assert [block.page_number for block in parsed.blocks] == [
        number
        for number, count in (
            [(1, 4)] if name == "table" else [(n, len(v)) for n, v in expected.items()]
        )
        for _ in range(count)
    ]
    assert [
        by_page[block.page_number][block.start_offset : block.end_offset]
        for block in parsed.blocks
    ] == excerpts
    if name == "table":
        assert parsed.blocks[0].kind == "heading"
        assert [
            (block.table_id, block.row_index, block.table_headers, block.heading_path)
            for block in parsed.blocks[1:]
        ] == [("#/tables/0", index, rows[0], ("Spares",)) for index in range(3)]


def test_docling_fails_on_missing_provenance(monkeypatch):
    _, content, _ = next(fixtures())
    monkeypatch.setattr(
        pdf_layout,
        "_convert_docling",
        lambda *args: _conversion([_item("orphan", None)], [1, 2, 3]),
    )
    with pytest.raises(InvalidDocumentError, match="provenance"):
        pdf_layout.parse_pdf(
            Document(name="blank.pdf", content=content, uploaded_at=None),
            profile="docling",
            check=lambda: None,
            max_pages=3,
            max_text_chars=4096,
        )


def test_docling_checks_physical_limits_before_conversion(monkeypatch):
    _, content, _ = next(fixtures())
    monkeypatch.setattr(
        pdf_layout,
        "_convert_docling",
        lambda *args: pytest.fail("converter ran before limit check"),
    )
    with pytest.raises(DocumentCapacityError, match="physical page limit"):
        pdf_layout.parse_pdf(
            Document(name="blank.pdf", content=content, uploaded_at=None),
            profile="docling",
            check=lambda: None,
            max_pages=2,
            max_text_chars=4096,
        )


def test_docling_across_pages_uses_only_provenanced_characters(monkeypatch):
    _, content, _ = next(fixtures())
    item = _item("α first. Second", 1)
    item.prov = [
        SimpleNamespace(page_no=1, charspan=(0, 8)),
        SimpleNamespace(page_no=3, charspan=(9, 15)),
    ]
    monkeypatch.setattr(
        pdf_layout, "_convert_docling", lambda *args: _conversion([item], [1, 2, 3])
    )
    parsed = pdf_layout.parse_pdf(
        Document(name="blank.pdf", content=content, uploaded_at=None),
        profile="docling",
        check=lambda: None,
        max_pages=3,
        max_text_chars=4096,
    )
    assert [(page.page_number, page.text) for page in parsed.pages] == [
        (1, "α first."),
        (3, "Second"),
    ]


@pytest.mark.parametrize("arm", ("docling-flat", "docling-structured"))
@pytest.mark.parametrize("header, valid", (("Item", True), ("Unrelated", False)))
def test_table_gate_checks_row_headers_and_exact_offsets(
    monkeypatch, arm, header, valid
):
    name, content, expected = next(case for case in fixtures() if case[0] == "table")
    values = (
        (header, "Quantity", "Price"),
        ("Rotor", "7", "42"),
        ("Brake", "3", "18"),
    )
    grid = [
        [SimpleNamespace(text=text, column_header=index == 0) for text in row]
        for index, row in enumerate(values)
    ]
    monkeypatch.setattr(
        pdf_layout,
        "_convert_docling",
        lambda *args: _conversion(
            [
                _item(
                    "",
                    1,
                    "table",
                    self_ref="#/tables/0",
                    data=SimpleNamespace(grid=grid),
                )
            ],
            [1],
        ),
    )
    report = benchmark.run_parser_case(arm, name, content, expected)

    assert report["status"] == "ConversionStatus.SUCCESS"
    assert report["block_offsets_valid"] is True
    assert report["table_rows_valid"] is valid
    assert report["controlled_case_usable"] is valid
    assert bool(report["contextualized_leaves"]) is (arm == "docling-structured")


def test_pypdf_arm_does_not_load_docling(monkeypatch):
    monkeypatch.setattr(
        pdf_layout, "_convert_docling", lambda *_args: pytest.fail("Docling was loaded")
    )
    name, content, expected = next(fixtures())

    report = benchmark.run_parser_case("pypdf", name, content, expected)

    assert report["arm"] == "pypdf"
    assert report["nonblank_page_numbers"] == [1, 3]
    assert report["controlled_case_usable"] is True


def test_qualification_checks_test_database_before_getting_engine(monkeypatch):
    from app.database import connection

    settings = SimpleNamespace(
        postgres_host="127.0.0.1",
        postgres_port=55434,
        postgres_db="usability_ingestion_test",
        postgres_user="usability_test",
        postgres_password=SecretStr("unittest"),
    )
    expected_engine = object()
    monkeypatch.setattr(connection, "get_engine", lambda: expected_engine)
    monkeypatch.setenv(
        "TEST_DATABASE_URL",
        "postgresql+psycopg://usability_test:unittest@127.0.0.1:55434/usability_ingestion_test",
    )
    assert benchmark._qualification_database(settings) is expected_engine
    settings.postgres_db = "another_database"
    with pytest.raises(ValueError, match="dedicated qualification database"):
        benchmark._qualification_database(settings)


def test_canonical_evidence_counts_equivalent_anchors_on_the_matching_page_once():
    alternative = SimpleNamespace(
        document_sha256="b", page_number=3, quote="evidence   two"
    )
    missing = SimpleNamespace(
        document_sha256="a", page_number=1, quote="expected evidence"
    )
    gold = SimpleNamespace(
        questions=[
            SimpleNamespace(
                id="q1",
                category="layout",
                split="test",
                evidence=[[missing, alternative], [missing]],
            )
        ]
    )
    pages = {("b", 3): "Exact evidence two here", ("a", 2): "expected evidence"}
    assert benchmark._anchorable_evidence(gold, "test", pages) == [
        {"id": "q1", "category": "layout", "anchorable": 1, "expected": 2}
    ]
