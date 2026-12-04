# I casi digitali e scansionati hanno riferimenti noti. Il rapporto confronta testo
# strutturato e OCR con l'estrattore di riferimento usando solo misure numeriche e
# controlli.

"""Controlled PDF/OCR comparison; emits metrics and checks, never document text."""

import argparse
import hashlib
import importlib.metadata
import json
import os
from collections import defaultdict
from functools import partial
from io import BytesIO
from pathlib import Path
from time import perf_counter
from uuid import UUID, uuid4

from matplotlib import get_data_path
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.errors import DocumentCapacityError, InvalidDocumentError
from app.models.document import Document, DocumentChunks, DocumentPages, leaf_chunks
from app.services.chunking import ChunkingService
from app.services.document_structure import structured_sources
from app.services.pdf_layout import (
    DoclingConversionError,
    ParsedPdf,
    block_offsets_valid,
    parse_pdf,
)
from benchmarks.reporting import nearest_rank

ARMS = ("pypdf", "docling-flat", "docling-structured")
TABLE_ROWS = (("Item", "Quantity", "Price"), ("Rotor", "7", "42"), ("Brake", "3", "18"))
SUCCESS = "ConversionStatus.SUCCESS"


# Il criterio richiede tracciabilità alle pagine e riscontro dei marcatori, anche quando
# la conversione dichiara di essere riuscita.
def case_is_usable(report):
    return (
        report["status"] == SUCCESS
        and report["chunks"] > 0
        and report["span_count"] > 0
        and report["source_spans_valid"]
        and report["expected_page_numbers"] is not None
        and report["nonblank_page_numbers"] == report["expected_page_numbers"]
        and bool(report["marker_checks"])
        and all(report["marker_checks"].values())
        and report["reading_order_valid"] is not False
        and report["table_rows_valid"] is not False
        and report.get("block_offsets_valid") is not False
        and report.get("embedding_budget_valid") is not False
        and not report.get("structural_fallback")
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
        for row, values in enumerate(TABLE_ROWS)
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


def chunk_metrics(chunker, pages: DocumentPages, chunks: DocumentChunks):
    by_id = {page.id: page for page in pages}
    spans_valid = bool(chunks) and all(
        chunk.source_spans
        and all(
            (page := by_id.get(span.page_id)) is not None and span.matches_page(page)
            for span in chunk.source_spans
        )
        for chunk in chunks
    )
    leaves = leaf_chunks(chunks)
    tokenizer, limit = chunker.token_budget
    return {
        "source_spans_valid": spans_valid,
        "span_count": sum(len(chunk.source_spans) for chunk in chunks),
        "chunks": len(chunks),
        "contextualized_leaves": sum(
            leaf.embedding_text is not None for leaf in leaves
        ),
        "embedding_budget_valid": bool(leaves)
        and all(
            len(tokenizer(leaf.embedding_text or leaf.text)) <= limit for leaf in leaves
        ),
    }


def _row_checks(parsed: ParsedPdf, pages: dict[int, str]) -> bool:
    header, *expected = TABLE_ROWS
    if parsed.profile == "pypdf":
        lines = [
            tuple(line.split())
            for line in pages.get(1, "").splitlines()
            if line.strip()
        ]
        return lines == list(TABLE_ROWS)
    tables = defaultdict(list)
    for block in parsed.blocks:
        if (
            block.kind == "table_row"
            and block.page_number == 1
            and block.table_headers == header
        ):
            text = pages[1][block.start_offset : block.end_offset]
            tables[block.table_id].append(tuple(text.split("\t")))
    return any(rows == [header, *expected] for rows in tables.values())


def page_metrics(name, parsed: ParsedPdf, expected, *, structured=False):
    pages = {page.page_number: page.text for page in parsed.pages}
    mapped = {
        number: " ".join(text.split()).casefold() for number, text in pages.items()
    }
    marker_results = {
        str(number): [marker.casefold() in mapped.get(number, "") for marker in markers]
        for number, markers in expected.items()
    }
    checks = {number: all(results) for number, results in marker_results.items()}
    selected_blocks = parsed.blocks if structured else ()
    chunker = ChunkingService(None)
    chunks = chunker.chunk(parsed.pages, blocks=selected_blocks, embed=False)
    order_valid = None
    if name == "two_columns":
        if checks.get("1"):
            positions = [mapped[1].index(marker.casefold()) for marker in expected[1]]
            order_valid = positions == sorted(positions)
        else:
            order_valid = False
    return {
        "nonblank_page_numbers": sorted(mapped),
        "marker_checks": checks,
        "markers_recovered": sum(sum(results) for results in marker_results.values())
        if expected
        else None,
        "markers_expected": sum(map(len, expected.values())) if expected else None,
        "reading_order_valid": order_valid,
        "table_rows_valid": _row_checks(parsed, pages) if name == "table" else None,
        "block_count": len(parsed.blocks),
        "block_offsets_valid": block_offsets_valid(parsed.pages, parsed.blocks)
        if parsed.profile == "docling"
        else None,
        "structural_fallback": structured
        and not structured_sources(parsed.pages, selected_blocks),
        **chunk_metrics(chunker, parsed.pages, chunks),
    }


def _baseline_no_text(error: InvalidDocumentError) -> bool:
    return (
        not isinstance(error, DocumentCapacityError)
        and error.__cause__ is None
        and str(error).startswith("This PDF has no extractable text")
    )


def run_parser_case(arm, name, content, expected):
    digest = hashlib.sha256(content).digest()
    document = Document(
        id=UUID(bytes=digest[:16]),
        name=name + ".pdf",
        content=content,
        uploaded_at=None,
    )
    profile = "pypdf" if arm == "pypdf" else "docling"
    status, error_type, no_text = SUCCESS, None, False
    start = perf_counter()
    try:
        parsed = parse_pdf(
            document,
            profile=profile,
            check=lambda: None,
            max_pages=1000,
            max_text_chars=10_000_000,
        )
    except InvalidDocumentError as error:
        if profile == "pypdf" and not _baseline_no_text(error):
            raise
        parsed = ParsedPdf([], (), profile)
        error_type = type(error).__name__
        no_text = _baseline_no_text(error)
        status = (
            error.status
            if isinstance(error, DoclingConversionError)
            else ("no_text" if no_text else "invalid_document")
        )
    elapsed = perf_counter() - start
    report = {
        "name": name,
        "arm": arm,
        "sha256": digest.hex(),
        "physical_pages": len(PdfReader(BytesIO(content)).pages),
        "expected_page_numbers": sorted(expected) if expected else None,
        "status": status,
        "error_type": error_type,
        "seconds": elapsed,
        "pages": len(parsed.pages),
        "no_text": no_text,
        **page_metrics(name, parsed, expected, structured=arm == "docling-structured"),
    }
    report["controlled_case_usable"] = case_is_usable(report)
    return report


def run_baseline(name, content, expected):
    return run_parser_case("pypdf", name, content, expected)


def _exploratory_samples(paths):
    for path in paths:
        original = path.read_bytes()
        reader, writer = PdfReader(BytesIO(original)), PdfWriter()
        for page in list(reader.pages)[:3]:
            writer.add_page(page)
        stream = BytesIO()
        writer.write(stream)
        yield (
            path.stem + "_first3",
            stream.getvalue(),
            {},
            hashlib.sha256(original).hexdigest(),
        )


def _artifact_inventory(*, required):
    configured = os.environ.get("DOCLING_ARTIFACTS_PATH")
    if not configured:
        if required:
            raise ValueError(
                "Set DOCLING_ARTIFACTS_PATH to the offline Docling model directory."
            )
        return None
    root = Path(configured)
    if not root.is_dir():
        raise ValueError("DOCLING_ARTIFACTS_PATH must be a model directory.")
    inventory = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if ".cache" not in relative.parts and path.is_file():
            with path.open("rb") as stream:
                inventory[relative.as_posix()] = hashlib.file_digest(
                    stream, "sha256"
                ).hexdigest()
    if not inventory:
        raise ValueError("DOCLING_ARTIFACTS_PATH is empty.")
    return inventory


def _memory():
    try:
        import resource
    except ImportError:
        process_peak_rss_kib = None
    else:
        process_peak_rss_kib = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak = Path("/sys/fs/cgroup/memory.peak")
    container_peak_bytes = int(peak.read_text()) if peak.is_file() else None
    return {
        "process_peak_rss_kib": process_peak_rss_kib,
        "container_peak_bytes": container_peak_bytes,
        "memory_smoke_within_4g": container_peak_bytes <= 4 * 1024**3
        if container_peak_bytes is not None
        else None,
    }


def _versions(arm):
    packages = ["pypdf", "llama-index-core", "tokenizers"]
    if arm != "pypdf":
        packages.extend(
            [
                "docling-slim",
                "docling-core",
                "docling-parse",
                "torch",
                "torchvision",
                "rapidocr",
                "onnxruntime",
            ]
        )
    return {name: importlib.metadata.version(name) for name in packages}


class _QualificationProcessor:
    def __init__(self, arm, settings, tokenizer, observations):
        from app.services.ingestion import IngestionProcessor

        self.arm = arm
        self.settings = settings
        self.tokenizer = tokenizer
        self.observations = observations
        self.processor = IngestionProcessor(settings)

    def prepare(self, claim, progress, check):
        from app.errors import NoIndexableTextError

        document = self.processor.document_from_claim(claim)
        progress("extracting", 0, None)
        next_check = perf_counter()

        def check_parser():
            nonlocal next_check
            now = perf_counter()
            if now >= next_check:
                check()
                next_check = now + 0.25

        parsed = parse_pdf(
            document,
            profile="pypdf" if self.arm == "pypdf" else "docling",
            check=check_parser,
            max_pages=self.settings.ingestion_max_pages,
            max_text_chars=self.settings.ingestion_max_text_chars,
        )
        progress("chunking", 0, None)
        blocks = parsed.blocks if self.arm == "docling-structured" else ()
        chunker, chunks = self.processor.chunk_pages(
            parsed.pages, self.tokenizer, progress, blocks=blocks
        )
        if not chunks:
            raise NoIndexableTextError("This PDF has no searchable text.")
        measures = {
            "block_offsets_valid": block_offsets_valid(parsed.pages, parsed.blocks)
            if parsed.profile == "docling"
            else None,
            "structural_fallback": self.arm == "docling-structured"
            and not structured_sources(parsed.pages, blocks),
            **chunk_metrics(chunker, parsed.pages, chunks),
        }
        progress("embedding", 0, None)
        self.processor.embed_chunks(chunker, chunks, progress)
        self.observations[claim.id] = measures
        return document, parsed.pages, chunks


def _qualification_database(settings):
    from sqlalchemy.engine import make_url

    from app.database.connection import database_url, get_engine

    candidate = database_url(settings)
    test_url = os.environ.get("TEST_DATABASE_URL")
    if (
        not test_url
        or candidate != make_url(test_url)
        or candidate.host not in {"127.0.0.1", "host.docker.internal"}
        or candidate.port != 55434
        or candidate.database != "usability_ingestion_test"
        or candidate.username != "usability_test"
    ):
        raise ValueError(
            "Use the dedicated qualification database named usability_ingestion_test with matching TEST_DATABASE_URL."
        )
    return get_engine()


def _qualification_collections(engine, requested, passes):
    from sqlalchemy import exists, select
    from sqlalchemy.orm import Session

    from app.database.collection import CollectionModel
    from app.database.document import DocumentModel
    from app.database.ingestion import DocumentIngestionJob

    ids = list(requested)
    if len(set(ids)) != len(ids) or len(ids) > passes:
        raise ValueError("Supply unique collection IDs, at most one for each pass.")
    with Session(engine) as session, session.begin():
        for key in ids:
            collection = session.get(CollectionModel, key)
            if (
                collection is None
                or collection.active_ontology_id is not None
                or session.scalar(
                    select(exists().where(DocumentModel.collection_id == key))
                )
                or session.scalar(
                    select(exists().where(DocumentIngestionJob.collection_id == key))
                )
            ):
                raise ValueError(
                    "Each requested qualification collection must exist and be empty of documents, jobs and active ontology."
                )
        for _ in range(passes - len(ids)):
            collection = CollectionModel(
                name="PDF parser qualification", name_source="manual"
            )
            session.add(collection)
            session.flush()
            ids.append(collection.id)
    return ids


def _anchorable_evidence(gold, split, canonical_pages):
    questions = []
    for question in gold.questions:
        if question.split != split or not question.evidence:
            continue
        found = sum(
            any(
                " ".join(anchor.quote.split())
                in canonical_pages.get((anchor.document_sha256, anchor.page_number), "")
                for anchor in unit
            )
            for unit in question.evidence
        )
        questions.append(
            {
                "id": question.id,
                "category": question.category,
                "anchorable": found,
                "expected": len(question.evidence),
            }
        )
    return questions


def qualify(arm, gold_path, split, requested, passes):
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from app.config import get_settings
    from app.database.document import DocumentModel, DocumentPageModel
    from app.models.retrieval import RetrievalMode
    from app.services.embedding import get_embedding_tokenizer
    from app.services.ingestion import IngestionJobRunner

    from .rag_quality import load_gold, run, verify_local_sources

    gold = load_gold(gold_path)
    sources = verify_local_sources(gold, gold_path, split=split)
    settings = get_settings()
    engine = _qualification_database(settings)
    tokenizer = get_embedding_tokenizer()
    ids = _qualification_collections(engine, requested, passes)
    runner_settings = settings.model_copy(update={"graph_auto_index": False})
    difficult_families = {
        family
        for q in gold.questions
        if q.split == split and q.category == "layout"
        for family in q.document_families
    }
    families = {doc.sha256: doc.family for doc in gold.selected_documents(split)}
    summaries = []
    for repetition, collection_id in enumerate(ids, start=1):
        observations = {}
        runner = IngestionJobRunner(
            engine,
            settings=runner_settings,
            processor_factory=partial(
                _QualificationProcessor, arm, runner_settings, tokenizer, observations
            ),
        )
        cases = []
        canonical_pages = {}
        for expected_hash, path in sources.items():
            content = path.read_bytes()
            if hashlib.sha256(content).hexdigest() != expected_hash:
                raise ValueError(
                    "A qualification PDF changed after manifest validation."
                )
            started = perf_counter()
            job = runner.repository.enqueue(
                filename=path.name,
                content=content,
                idempotency_key=uuid4(),
                collection_id=collection_id,
            )
            if not runner.run_once(job_id=job.id, revision=job.revision):
                raise RuntimeError(
                    "The qualification runner could not acquire its job."
                )
            elapsed = perf_counter() - started
            result = runner.repository.get(job.id, collection_id=collection_id)
            if result.status == "ready":
                with Session(engine) as session:
                    published = session.scalar(
                        select(DocumentModel.content).where(
                            DocumentModel.id == result.document_id,
                            DocumentModel.collection_id == collection_id,
                        )
                    )
                    if (
                        published is None
                        or hashlib.sha256(published).hexdigest() != expected_hash
                    ):
                        raise RuntimeError(
                            "The published PDF does not match the manifest."
                        )
                    for number, text in session.execute(
                        select(
                            DocumentPageModel.page_number, DocumentPageModel.text
                        ).where(DocumentPageModel.document_id == result.document_id)
                    ):
                        canonical_pages[expected_hash, number] = " ".join(text.split())
            cases.append(
                {
                    "sha256": expected_hash,
                    "status": result.status,
                    "error_code": result.error_code,
                    "ingestion_seconds": elapsed if result.status == "ready" else None,
                    "layout_family": families[expected_hash] in difficult_families,
                    **observations.get(job.id, {}),
                }
            )
        complete = all(case["status"] == "ready" for case in cases)
        summaries.append(
            {
                "pass": repetition,
                "collection_id": str(collection_id),
                "cases": cases,
                "canonical_evidence": _anchorable_evidence(
                    gold, split, canonical_pages
                ),
                "retrieval": run(
                    gold,
                    collection_id,
                    split=split,
                    passes=1,
                    retrieval_mode=RetrievalMode.VECTOR,
                )
                if complete
                else None,
                "retrieval_state": "completed" if complete else "incomplete_corpus",
            }
        )
    simple_seconds = (
        case["ingestion_seconds"]
        for attempt in summaries
        for case in attempt["cases"]
        if not case["layout_family"] and case["ingestion_seconds"] is not None
    )
    return {
        "profile": gold.profile,
        "gold_sha256": hashlib.sha256(gold_path.read_bytes()).hexdigest(),
        "tokenizer_sha256": hashlib.sha256(tokenizer.to_str().encode()).hexdigest(),
        "split": split,
        "passes": summaries,
        "layout_segment": "Families referenced by layout questions",
        "other_families_ingestion_p95_seconds": nearest_rank(simple_seconds),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arm", choices=ARMS)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--gold", type=Path)
    parser.add_argument("--split", choices=("dev", "test"), default="test")
    parser.add_argument("--collection-id", action="append", type=UUID, default=[])
    parser.add_argument("--passes", type=int, default=3)
    args = parser.parse_args()
    if args.passes < 1:
        parser.error("--passes must be positive")
    if args.gold and (not args.arm or not args.collection_id or not args.output):
        parser.error("--gold requires --arm, --collection-id, and --output")
    if args.collection_id and not args.gold:
        parser.error("--collection-id requires --gold")

    legacy = args.arm is None
    arm = args.arm or "docling-flat"
    artifacts = _artifact_inventory(required=not legacy) if arm != "pypdf" else None
    versions = _versions(arm)
    samples = (
        (name, content, expected, None) for name, content, expected in fixtures()
    )
    if legacy:
        from itertools import chain

        samples = chain(
            samples,
            _exploratory_samples(
                path
                for path in sorted(Path("data").glob("*.pdf"))
                if path.name
                in {"attention_is_all_you_need.pdf", "bitcoin.pdf", "unix.pdf"}
            ),
        )
    reports = []
    for name, content, expected, original_hash in samples:
        report = run_parser_case(arm, name, content, expected)
        if legacy:
            report["baseline"] = run_baseline(name, content, expected)
            report["docling_seconds"] = report["seconds"]
        if original_hash:
            report["original_sha256"] = original_hash
        reports.append(report)
        print(json.dumps({"case": report}), flush=True)

    qualification = (
        qualify(arm, args.gold, args.split, args.collection_id, args.passes)
        if args.gold
        else None
    )
    gates = {
        case["name"]: case["controlled_case_usable"]
        for case in reports
        if case["expected_page_numbers"]
    }
    summary = {
        "arm": arm,
        "versions": versions,
        "pdf_backend": os.environ.get("DOCLING_BACKEND", "default")
        if arm != "pypdf"
        else "pypdf",
        "ocr_artifacts_sha256": artifacts,
        "pdf_artifacts_offline": artifacts is not None if arm != "pypdf" else None,
        "cases": len(reports),
        "controlled_case_gates": gates,
        "all_spans_valid": all(
            case["source_spans_valid"] for case in reports if case["pages"]
        ),
        "corpus_annotations_complete": all(
            case["expected_page_numbers"] is not None for case in reports
        ),
        "promotion_approved": False,
        "decision": "defer"
        if arm != "pypdf" and not all(gates.values())
        else "insufficient_evidence",
        "measurement_scope": "Shared process across both parsers"
        if legacy
        else "One parser arm per process",
        **_memory(),
    }
    print(json.dumps({"summary": summary}), flush=True)
    if args.output:
        args.output.write_text(
            json.dumps(
                {"summary": summary, "cases": reports, "qualification": qualification},
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )


if __name__ == "__main__":
    main()
