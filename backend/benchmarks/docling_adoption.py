# I casi digitali e scansionati hanno riferimenti noti. Il rapporto confronta testo
# strutturato e OCR con l'estrattore di riferimento usando solo misure numeriche e
# controlli.

"""Controlled PDF/OCR comparison; emits metrics and checks, never document text."""

import hashlib
import importlib.metadata
import json
import os
from io import BytesIO
from pathlib import Path
from time import perf_counter
from uuid import UUID

from matplotlib import get_data_path
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.errors import DocumentCapacityError, InvalidDocumentError
from app.models.document import Document, DocumentPage
from app.services.chunking import ChunkingService
from app.services.pdf_extractor import PdfExtractorService


# Il criterio richiede tracciabilità alle pagine e riscontro dei marcatori, anche quando
# la conversione dichiara di essere riuscita.
def case_is_usable(report):
    return (
        report["status"] == "ConversionStatus.SUCCESS"
        and report["chunks"] > 0
        and report["span_count"] > 0
        and report["source_spans_valid"]
        and report["expected_page_numbers"] is not None
        and report["nonblank_page_numbers"] == report["expected_page_numbers"]
        and bool(report["marker_checks"])
        and all(report["marker_checks"].values())
        and report["reading_order_valid"] is not False
        and report["table_rows_valid"] is not False
    )


def digital_pdf(pages):
    writer = PdfWriter()
    for lines, rotation in pages:
        page = writer.add_blank_page(width=595, height=842)
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        stream = DecodedStreamObject()
        content = []
        for x, y, text in lines:
            escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            content.append(f"BT /F1 12 Tf 1 0 0 1 {x} {y} Tm ({escaped}) Tj ET")
        stream.set_data("\n".join(content).encode("ascii"))
        page[NameObject("/Contents")] = writer._add_object(stream)
        if rotation:
            page.rotate(rotation)
    result = BytesIO()
    writer.write(result)
    return result.getvalue()


def fixtures():
    repeated = "The contract expires after thirty days."
    yield (
        "blank_repeated",
        digital_pdf(
            [
                ([(72, 760, repeated)], 0),
                ([], 0),
                ([(72, 760, repeated)], 0),
            ]
        ),
        {1: [repeated], 3: [repeated]},
    )
    left = [f"Left column statement number {i} is important." for i in range(1, 4)]
    right = [f"Right column statement number {i} is relevant." for i in range(1, 4)]
    yield (
        "two_columns",
        digital_pdf(
            [
                (
                    [(40, 760 - 30 * i, text) for i, text in enumerate(left)]
                    + [(315, 760 - 30 * i, text) for i, text in enumerate(right)],
                    0,
                )
            ]
        ),
        {1: [*left, *right]},
    )
    yield (
        "rotated",
        digital_pdf(
            [([(72, 760, "ROTATIONMARKER contracts require written notice.")], 90)]
        ),
        {1: ["ROTATIONMARKER", "written notice"]},
    )
    table = [
        (60 + 150 * column, 760 - 35 * row, text)
        for row, values in enumerate(
            [
                ["Item", "Quantity", "Price"],
                ["Rotor", "7", "42"],
                ["Brake", "3", "18"],
            ]
        )
        for column, text in enumerate(values)
    ]
    yield "table", digital_pdf([(table, 0)]), {1: ["Rotor", "Brake", "42", "18"]}
    image = Image.new("RGB", (1654, 2339), "white")
    font = ImageFont.truetype(
        Path(get_data_path()) / "fonts" / "ttf" / "DejaVuSans.ttf",
        42,
    )
    draw = ImageDraw.Draw(image)
    for index, line in enumerate(
        [
            "SCANNED DOCUMENT",
            "The permit expires after thirty days.",
            "Written notice is required.",
        ]
    ):
        draw.text((150, 200 + index * 110), line, font=font, fill="black")
    stream = BytesIO()
    image.save(stream, format="PDF", resolution=200, creationDate=None, modDate=None)
    yield (
        "scanned",
        stream.getvalue(),
        {1: ["permit expires after thirty days", "Written notice is required"]},
    )


def page_metrics(name, pages, expected):
    mapped = {
        page.page_number: " ".join(page.text.split()).casefold() for page in pages
    }
    marker_results = {
        str(number): [marker.casefold() in mapped.get(number, "") for marker in markers]
        for number, markers in expected.items()
    }
    checks = {number: all(results) for number, results in marker_results.items()}
    chunks = ChunkingService(None).chunk(pages, embed=False)
    by_id = {page.id: page for page in pages}
    spans_valid = bool(chunks) and all(
        bool(chunk.source_spans)
        and all(
            span.page_id in by_id
            and span.page_number == by_id[span.page_id].page_number
            and 0
            <= span.start_offset
            < span.end_offset
            <= len(by_id[span.page_id].text)
            and by_id[span.page_id].text[span.start_offset : span.end_offset]
            == span.text
            for span in chunk.source_spans
        )
        for chunk in chunks
    )
    order_valid = None
    if name == "two_columns" and checks.get("1"):
        positions = [mapped[1].index(marker.casefold()) for marker in expected[1]]
        order_valid = positions == sorted(positions)
    return {
        "nonblank_page_numbers": sorted(mapped),
        "marker_checks": checks,
        "markers_recovered": sum(sum(results) for results in marker_results.values())
        if expected
        else None,
        "markers_expected": sum(map(len, expected.values())) if expected else None,
        "reading_order_valid": order_valid,
        "source_spans_valid": spans_valid,
        "span_count": sum(len(chunk.source_spans) for chunk in chunks),
        "chunks": len(chunks),
    }


def run_baseline(name, content, expected):
    document = Document(
        id=UUID(bytes=hashlib.sha256(content).digest()[:16]),
        name=name + ".pdf",
        content=content,
        uploaded_at=None,
    )
    start = perf_counter()
    try:
        pages = PdfExtractorService().extract(document)
    except InvalidDocumentError as error:
        # A textless PDF is a normal comparison case. Parse and limit failures
        # remain visible instead of being reported as failed text recovery.
        if isinstance(error, DocumentCapacityError) or error.__cause__ is not None:
            raise
        elapsed = perf_counter() - start
        return {
            "seconds": elapsed,
            "pages": 0,
            "no_text": True,
            **page_metrics(name, [], expected),
        }
    elapsed = perf_counter() - start
    return {
        "seconds": elapsed,
        "pages": len(pages),
        **page_metrics(name, pages, expected),
    }


def run_case(converter, name, content, expected):
    from docling_core.types.io import DocumentStream

    baseline = run_baseline(name, content, expected)
    document_id = UUID(bytes=hashlib.sha256(content).digest()[:16])
    events = []
    start = perf_counter()
    result = converter.convert(
        DocumentStream(name=name + ".pdf", stream=BytesIO(content)),
        progress_callback=lambda event: events.append(event.kind),
    )
    pages = []
    for number in sorted(result.document.pages):
        text = result.document.export_to_text(
            page_no=number, traverse_pictures=True
        ).strip()
        if text:
            pages.append(
                DocumentPage(document_id=document_id, page_number=number, text=text)
            )
    elapsed = perf_counter() - start
    table_rows_valid = None
    if name == "table":
        rows = [
            tuple(cell.text.strip() for cell in row)
            for table in result.document.tables
            for row in table.data.grid
        ]
        table_rows_valid = all(
            row in rows for row in [("Rotor", "7", "42"), ("Brake", "3", "18")]
        )
    report = {
        "name": name,
        "sha256": hashlib.sha256(content).hexdigest(),
        "physical_pages": len(PdfReader(BytesIO(content)).pages),
        "baseline": baseline,
        "docling_seconds": elapsed,
        "status": str(result.status),
        **page_metrics(name, pages, expected),
        "table_rows_valid": table_rows_valid,
        "expected_page_numbers": sorted(expected) if expected else None,
        "progress_events": len(events),
    }
    report["controlled_case_usable"] = case_is_usable(report)
    return report


def main():
    import resource

    from docling.backend.pypdfium2_backend import PyPdfiumDocumentBackend
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions, RapidOcrOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    options = PdfPipelineOptions(
        do_ocr=True, do_table_structure=True, document_timeout=90
    )
    options.ocr_options = RapidOcrOptions(backend="onnxruntime")
    options.accelerator_options.num_threads = 2
    selected_backend = os.environ.get("DOCLING_BACKEND", "default")
    format_options = {"pipeline_options": options}
    if selected_backend == "pypdfium2":
        format_options["backend"] = PyPdfiumDocumentBackend
    converter = DocumentConverter(
        allowed_formats=[InputFormat.PDF],
        format_options={InputFormat.PDF: PdfFormatOption(**format_options)},
    )
    reports = []
    for name, content, expected in fixtures():
        report = run_case(converter, name, content, expected)
        reports.append(report)
        print(json.dumps({"case": report}), flush=True)
    for path in sorted(Path("data").glob("*.pdf")):
        if path.name not in {
            "attention_is_all_you_need.pdf",
            "bitcoin.pdf",
            "unix.pdf",
        }:
            continue
        original = path.read_bytes()
        reader, writer = PdfReader(BytesIO(original)), PdfWriter()
        for page in list(reader.pages)[:3]:
            writer.add_page(page)
        stream = BytesIO()
        writer.write(stream)
        report = run_case(converter, path.stem + "_first3", stream.getvalue(), {})
        report["original_sha256"] = hashlib.sha256(original).hexdigest()
        reports.append(report)
        print(json.dumps({"case": report}), flush=True)
    from docling_core.types.io import DocumentStream

    interrupted = []

    def cancel(event):
        if not interrupted:
            interrupted.append(True)
            raise InterruptedError("safe cancellation probe")

    content = digital_pdf([([(72, 760, "Cancellation must stop conversion.")], 0)])
    try:
        converter.convert(
            DocumentStream(name="cancel.pdf", stream=BytesIO(content)),
            progress_callback=cancel,
        )
        interrupt_propagated = False
    except InterruptedError:
        interrupt_propagated = True
    peak = Path("/sys/fs/cgroup/memory.peak")
    print(
        json.dumps(
            {
                "summary": {
                    "versions": {
                        name: importlib.metadata.version(name)
                        for name in [
                            "docling-slim",
                            "docling-core",
                            "docling-parse",
                            "torch",
                            "torchvision",
                            "rapidocr",
                        ]
                    },
                    "cases": len(reports),
                    "pdf_backend": selected_backend,
                    "callback_interrupt_propagated": interrupt_propagated,
                    "controlled_case_gates": {
                        item["name"]: item["controlled_case_usable"]
                        for item in reports
                        if item["expected_page_numbers"] is not None
                    },
                    "corpus_annotations_complete": all(
                        item["expected_page_numbers"] is not None for item in reports
                    ),
                    "promotion_approved": False,
                    "measurement_scope": "Exploratory single passes; aggregate RSS includes both parsers, chunking, model loading and downloads. No p95 or comparative-RSS claim.",
                    "controlled_markers_present": all(
                        all(item["marker_checks"].values())
                        for item in reports
                        if item["expected_page_numbers"] is not None
                    ),
                    "all_spans_valid": all(
                        item["source_spans_valid"] for item in reports
                    ),
                    "process_peak_rss_kib": resource.getrusage(
                        resource.RUSAGE_SELF
                    ).ru_maxrss,
                    "container_peak_bytes": int(peak.read_text())
                    if peak.exists()
                    else None,
                    "memory_smoke_within_4g": peak.exists()
                    and int(peak.read_text()) <= 4 * 1024**3,
                    "resolved_packages": {
                        dist.metadata["Name"]: dist.version
                        for dist in importlib.metadata.distributions()
                    },
                }
            }
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
