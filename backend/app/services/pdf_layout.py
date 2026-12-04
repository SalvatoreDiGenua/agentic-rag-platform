"""Canonical page text and source offsets for PDF parser comparisons."""

import os
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import Literal

from pypdf import PdfReader

from ..errors import DocumentCapacityError, InvalidDocumentError
from ..models.document import Document, DocumentPage, DocumentPages
from .pdf_extractor import PdfExtractorService

type PdfProfile = Literal["pypdf", "docling"]


@dataclass(frozen=True)
class PageBlock:
    kind: Literal["text", "heading", "table_row"]
    page_number: int
    start_offset: int
    end_offset: int
    heading_path: tuple[str, ...] = ()
    table_id: str | None = None
    row_index: int | None = None
    table_headers: tuple[str, ...] = ()


@dataclass(frozen=True)
class ParsedPdf:
    pages: DocumentPages
    blocks: tuple[PageBlock, ...]
    profile: str


class DoclingConversionError(InvalidDocumentError):
    def __init__(self, status: str):
        self.status = status
        super().__init__("Docling did not complete PDF conversion.")


def block_offsets_valid(pages: DocumentPages, blocks: Sequence[PageBlock]) -> bool:
    """Verify that ordered blocks cover the canonical nonblank text once."""
    remaining = {page.page_number: (0, page.text) for page in pages}
    for block in blocks:
        if block.page_number not in remaining:
            return False
        end, text = remaining[block.page_number]
        if (
            not end <= block.start_offset < block.end_offset <= len(text)
            or text[end : block.start_offset].strip()
            or not text[block.start_offset : block.end_offset].strip()
        ):
            return False
        remaining[block.page_number] = block.end_offset, text
    return bool(blocks) and all(
        not text[end:].strip() for end, text in remaining.values()
    )


@lru_cache(maxsize=2)
def _docling_converter(backend: str, artifacts_path: str | None):
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions, RapidOcrOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    options = PdfPipelineOptions(
        artifacts_path=Path(artifacts_path) if artifacts_path else None,
        do_ocr=True,
        do_table_structure=True,
        document_timeout=90,
        ocr_options=RapidOcrOptions(backend="onnxruntime"),
    )
    options.accelerator_options.num_threads = 2
    format_options = {"pipeline_options": options}
    if backend == "pypdfium2":
        from docling.backend.pypdfium2_backend import PyPdfiumDocumentBackend

        format_options["backend"] = PyPdfiumDocumentBackend
    elif backend != "default":
        raise ValueError(f"Unknown Docling PDF backend: {backend}")
    return DocumentConverter(
        allowed_formats=[InputFormat.PDF],
        format_options={InputFormat.PDF: PdfFormatOption(**format_options)},
    )


def _convert_docling(document: Document, check: Callable[[], None], max_pages: int):
    from docling_core.types.io import DocumentStream

    converter = _docling_converter(
        os.environ.get("DOCLING_BACKEND", "default"),
        os.environ.get("DOCLING_ARTIFACTS_PATH"),
    )
    # Docling may absorb observer exceptions. Check again when control returns.
    return converter.convert(
        DocumentStream(name="source.pdf", stream=BytesIO(document.content)),
        max_num_pages=max_pages,
        raises_on_error=False,
        progress_callback=lambda _event: check(),
    )


def _page_numbers(item, pages: set[int]) -> set[int]:
    numbers = {p.page_no for p in item.prov}
    if not numbers or not numbers <= pages:
        raise InvalidDocumentError(
            "Docling block has missing or invalid page provenance."
        )
    return numbers


def _text_segments(item, pages: set[int]) -> Iterator[tuple[int, str]]:
    numbers = _page_numbers(item, pages)
    if len(numbers) == 1:
        yield next(iter(numbers)), item.text
        return
    end = 0
    for provenance in sorted(item.prov, key=lambda p: p.charspan[0]):
        start, stop = provenance.charspan
        if not end <= start < stop <= len(item.text) or item.text[end:start].strip():
            raise InvalidDocumentError("Docling text has ambiguous page provenance.")
        yield provenance.page_no, item.text[start:stop]
        end = stop
    if item.text[end:].strip():
        raise InvalidDocumentError("Docling text has incomplete page provenance.")


def _table_headers(grid) -> tuple[str, ...]:
    columns = [
        " / ".join(
            dict.fromkeys(
                cell.text.strip()
                for cell in column
                if cell.column_header and cell.text.strip()
            )
        )
        for column in zip(*grid, strict=True)
    ]
    return tuple(columns) if any(columns) else ()


def _docling_pages(
    document: Document,
    result,
    *,
    physical_pages: int,
    max_text_chars: int,
    check: Callable[[], None],
) -> ParsedPdf:
    status = str(result.status)
    if status != "ConversionStatus.SUCCESS":
        raise DoclingConversionError(status)
    known_pages = set(result.document.pages)
    if not known_pages <= set(range(1, physical_pages + 1)):
        raise InvalidDocumentError("Docling returned invalid physical page numbers.")
    segments: dict[int, list[str]] = {}
    lengths: dict[int, int] = {}
    blocks: list[PageBlock] = []
    headings: dict[int, str] = {}
    text_chars = 0

    def append(number, text, kind, **metadata):
        nonlocal text_chars
        text = text.strip()
        if not text:
            return
        parts = segments.setdefault(number, [])
        start = lengths.get(number, 0)
        if parts:
            parts.append("\n\n")
            start += 2
            text_chars += 2
        end = start + len(text)
        text_chars += len(text)
        if text_chars > max_text_chars:
            raise DocumentCapacityError("PDF exceeds the extracted text limit.")
        lengths[number] = end
        parts.append(text)
        blocks.append(
            PageBlock(
                kind,
                number,
                start,
                end,
                heading_path=tuple(headings.values()),
                **metadata,
            )
        )

    for item, _level in result.document.iterate_items(traverse_pictures=True):
        check()
        if item.label == "table":
            grid = item.data.grid
            if not any(cell.text.strip() for row in grid for cell in row):
                continue
            numbers = _page_numbers(item, known_pages)
            if len(numbers) != 1:
                raise InvalidDocumentError(
                    "Docling table rows have ambiguous page provenance."
                )
            number = next(iter(numbers))
            headers = _table_headers(grid)
            for index, row in enumerate(grid):
                check()
                append(
                    number,
                    "\t".join(cell.text.strip() for cell in row),
                    "table_row",
                    table_id=item.self_ref,
                    row_index=index,
                    table_headers=headers,
                )
        elif text := getattr(item, "text", "").strip():
            kind = "text"
            if item.label in {"title", "section_header"}:
                level = 0 if item.label == "title" else getattr(item, "level", 1)
                headings = {
                    depth: title for depth, title in headings.items() if depth < level
                }
                headings[level] = text
                kind = "heading"
            for number, segment in _text_segments(item, known_pages):
                append(number, segment.strip(), kind)

    if not segments:
        raise InvalidDocumentError("This PDF has no extractable text.")
    pages = [
        DocumentPage(document_id=document.id, page_number=number, text="".join(parts))
        for number, parts in sorted(segments.items())
    ]
    return ParsedPdf(pages, tuple(blocks), "docling")


def parse_pdf(
    document: Document,
    *,
    profile: PdfProfile,
    check: Callable[[], None],
    max_pages: int,
    max_text_chars: int,
) -> ParsedPdf:
    check()
    if profile == "pypdf":
        pages = PdfExtractorService().extract(
            document,
            progress=lambda _done, _total: check(),
            max_pages=max_pages,
            max_text_chars=max_text_chars,
        )
        return ParsedPdf(pages, (), "pypdf")
    if profile != "docling":
        raise ValueError(f"Unknown PDF profile: {profile}")
    try:
        physical_pages = len(PdfReader(BytesIO(document.content)).pages)
    except Exception as exc:
        raise InvalidDocumentError("Could not read physical pages from PDF.") from exc
    if physical_pages > max_pages:
        raise DocumentCapacityError("PDF exceeds the physical page limit.")
    result = _convert_docling(document, check, max_pages)
    check()
    return _docling_pages(
        document,
        result,
        physical_pages=physical_pages,
        max_text_chars=max_text_chars,
        check=check,
    )
