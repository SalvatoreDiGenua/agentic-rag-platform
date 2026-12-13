# La ricostruzione del testo mantiene i riferimenti alle pagine anche quando un
# passaggio attraversa un cambio di pagina.

import re
from bisect import bisect_right
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from itertools import groupby
from operator import itemgetter

from ..models.document import DocumentPage, DocumentPages, DocumentSourceSpan
from .pdf_layout import PageBlock, block_offsets_valid

_PARAGRAPH = re.compile(r"^[ \t]*\S[^\n]*(?:\n[ \t]*\S[^\n]*)*", re.MULTILINE)
_ASIDE = re.compile(
    r"^[ \t]{2,}(?:\d{1,2}[A-Za-z]|[†‡*]\S)"
    r"|^\s*(?:fig(?:ure)?\.?|table|figura|tabella)\s+\d+\s*:",
    re.IGNORECASE,
)
_WRAPPED_HYPHEN = re.compile(r"(?<=\w)([-\u00ad])[ \t]*\r?\n[ \t]*(?=\w)")


def normalize_text(text: str) -> str:
    text = _WRAPPED_HYPHEN.sub(r"\1", text).replace("\u00ad", "")
    return " ".join(text.split())


@dataclass
class SourceText:
    text: str
    spans: list[tuple[int, DocumentSourceSpan]]
    embedding_prefix: str = ""

    def page_spans(self, start: int, end: int) -> list[DocumentSourceSpan]:
        excerpts = []
        # Joined spans never overlap. A separator can put start in a gap.
        first = max(0, bisect_right(self.spans, start, key=itemgetter(0)) - 1)
        for index in range(first, len(self.spans)):
            position, span = self.spans[index]
            if position >= end:
                break
            left = max(0, start - position)
            raw = span.text[left : end - position]
            if text := raw.strip():
                offset = span.start_offset + left + len(raw) - len(raw.lstrip())
                excerpts.append(
                    DocumentSourceSpan(
                        page_id=span.page_id,
                        page_number=span.page_number,
                        start_offset=offset,
                        end_offset=offset + len(text),
                        text=text,
                    )
                )
        return excerpts


def _join(blocks: list[tuple[str, DocumentSourceSpan]]) -> SourceText:
    parts = []
    spans = []
    position = 0
    for separator, span in blocks:
        position += len(separator)
        spans.append((position, span))
        parts.extend((separator, span.text))
        position += len(span.text)
    return SourceText("".join(parts), spans)


def _page_blocks(
    page: DocumentPage,
) -> tuple[list[DocumentSourceSpan], list[DocumentSourceSpan]]:
    body = []
    asides = []
    folio = re.search(rf"(?:^|\n)[ \t]*{page.page_number}[ \t]*\Z", page.text)
    end = folio.start() if folio else len(page.text)
    paragraphs = _PARAGRAPH.finditer(page.text, 0, end)
    for aside, group in groupby(
        paragraphs, key=lambda match: bool(_ASIDE.match(match.group()))
    ):
        matches = list(group)
        start = matches[0].start()
        raw = page.text[start : matches[-1].end()]
        text = raw.strip()
        start += len(raw) - len(raw.lstrip())
        span = DocumentSourceSpan(
            page_id=page.id,
            page_number=page.page_number,
            start_offset=start,
            end_offset=start + len(text),
            text=text,
        )
        (asides if aside else body).append(span)
    return body, asides


def document_sources(pages: DocumentPages) -> Iterator[SourceText]:
    """Rejoin unfinished prose at adjacent page edges and retain PDF offsets."""
    blocks: list[tuple[str, DocumentSourceSpan]] = []
    asides: list[DocumentSourceSpan] = []
    previous_page: DocumentPage | None = None
    for page in pages:
        body, page_asides = _page_blocks(page)
        previous = blocks[-1][1] if blocks else None
        continuation = (
            previous is not None
            and previous_page is not None
            and previous_page.document_id == page.document_id
            and previous.page_number + 1 == page.page_number
            and body
            and not previous.text.rstrip('”’")]}').endswith((".", "!", "?", ":", ";"))
            and body[0].text[0].islower()
        )
        if not continuation:
            if blocks:
                yield _join(blocks)
                blocks.clear()
            for span in asides:
                yield SourceText(span.text, [(0, span)])
            asides.clear()
        for index, span in enumerate(body):
            separator = "\n\n" if blocks else ""
            if continuation and index == 0:
                separator = "\n"
            blocks.append((separator, span))
        asides.extend(page_asides)
        previous_page = page
    if blocks:
        yield _join(blocks)
    for span in asides:
        yield SourceText(span.text, [(0, span)])


def structured_sources(
    pages: DocumentPages, blocks: Sequence[PageBlock]
) -> list[SourceText]:
    if not block_offsets_valid(pages, blocks):
        return []
    by_page = {page.page_number: page for page in pages}
    if len(by_page) != len(pages) or len({page.document_id for page in pages}) != 1:
        return []

    sources: list[SourceText] = []
    group: list[tuple[str, DocumentSourceSpan]] = []
    previous: PageBlock | None = None

    def finish_group(block: PageBlock) -> None:
        source = _join(group)
        prefix = []
        if block.heading_path:
            prefix.append(block.heading_path[-1])
        if block.table_headers:
            prefix.append("\t".join(block.table_headers))
        if prefix:
            source.embedding_prefix = "\n".join(prefix) + "\n"
        sources.append(source)
        group.clear()

    for block in blocks:
        page = by_page[block.page_number]
        if block.kind == "table_row" and (
            not block.table_id or block.row_index is None or block.row_index < 0
        ):
            return []
        text = page.text[block.start_offset : block.end_offset]
        same_group = (
            previous is not None
            and previous.heading_path == block.heading_path
            and previous.table_id == block.table_id
            and previous.table_headers == block.table_headers
            and (
                previous.page_number == block.page_number
                and not page.text[previous.end_offset : block.start_offset].strip()
                or previous.page_number + 1 == block.page_number
                and not by_page[previous.page_number]
                .text[previous.end_offset :]
                .strip()
                and not page.text[: block.start_offset].strip()
            )
            and (
                block.kind != "table_row"
                or previous.row_index is not None
                and previous.row_index + 1 == block.row_index
            )
        )
        if previous is not None and not same_group:
            finish_group(previous)
        group.append(
            (
                "\n\n" if group else "",
                DocumentSourceSpan(
                    page_id=page.id,
                    page_number=block.page_number,
                    start_offset=block.start_offset,
                    end_offset=block.end_offset,
                    text=text,
                ),
            )
        )
        previous = block
    if previous is not None:
        finish_group(previous)
    if not any(normalize_text(source.text) for source in sources):
        return []
    return sources
