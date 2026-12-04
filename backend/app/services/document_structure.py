# La ricostruzione del testo mantiene i riferimenti alle pagine anche quando un
# passaggio attraversa un cambio di pagina.

import re
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import groupby

from ..models.document import DocumentPage, DocumentPages, DocumentSourceSpan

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

    # Riporta le posizioni del testo riunito negli intervalli delle pagine originali.
    def page_spans(self, start: int, end: int) -> list[DocumentSourceSpan]:
        excerpts = []
        for position, span in self.spans:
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
