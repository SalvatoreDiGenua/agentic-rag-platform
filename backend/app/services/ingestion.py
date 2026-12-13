# Il worker elabora il PDF in fasi interrompibili e conserva il diritto di pubblicare
# solo mentre l'assegnazione è valida.

"""Polling ingestion worker with cooperative page/batch cancellation and leases."""

import logging
from collections.abc import Callable, Sequence
from threading import Event, Thread

from sqlalchemy.exc import SQLAlchemyError
from tokenizers import Tokenizer

from ..config import get_settings
from ..constants import EMBED_BATCH_SIZE
from ..errors import DocumentCapacityError, InvalidDocumentError, NoIndexableTextError
from ..models.document import Document, DocumentChunks, DocumentPages, leaf_chunks
from ..repositories.ingestion import ClaimedIngestionJob, IngestionRepository
from .chunking import ChunkingService
from .embedding import get_embedding_tokenizer
from .pdf_layout import PageBlock

logger = logging.getLogger(__name__)


class _StopSignal:
    def __init__(self, *events):
        self.events = events

    def is_set(self):
        return any(event.is_set() for event in self.events)


class IngestionProcessor:
    """Construct model/parser dependencies only after the worker has claimed work."""

    def __init__(self, settings=None):
        self.settings = settings

    def _setting(self, name, default):
        return getattr(self.settings, name, default)

    @staticmethod
    def document_from_claim(claim: ClaimedIngestionJob) -> Document:
        return Document(
            id=claim.id,
            name=claim.filename,
            content=claim.source,
            collection_id=claim.collection_id,
            uploaded_at=None,
        )

    def chunk_pages(
        self,
        pages: DocumentPages,
        tokenizer: Tokenizer,
        progress: Callable[[str, int, int | None], None],
        *,
        blocks: Sequence[PageBlock] = (),
    ) -> tuple[ChunkingService, DocumentChunks]:
        chunker = ChunkingService.from_tokenizer(tokenizer)
        chunks = chunker.chunk(
            pages,
            blocks=blocks,
            embed=False,
            progress=lambda done, total: progress("chunking", done, total),
            max_chunks=self._setting("ingestion_max_chunks", 20_000),
        )
        return chunker, chunks

    def embed_chunks(
        self,
        chunker: ChunkingService,
        chunks: DocumentChunks,
        progress: Callable[[str, int, int | None], None],
        *,
        check: Callable[[], None] | None = None,
    ) -> None:
        from .embedding import get_embedding_service

        chunker.embedding_service = get_embedding_service()
        if check is not None:
            check()
        chunker.embed_chunks(
            chunks,
            batch_size=self._setting(
                "ingestion_embedding_batch_size", EMBED_BATCH_SIZE
            ),
            progress=lambda done, total: progress("embedding", done, total),
        )

    def prepare(self, claim, progress, check):
        from .pdf_extractor import PdfExtractorService

        document = self.document_from_claim(claim)
        check()
        progress("extracting", 0, None)
        pages = PdfExtractorService().extract(
            document,
            progress=lambda done, total: progress("extracting", done, total),
            max_pages=self._setting("ingestion_max_pages", 1000),
            max_text_chars=self._setting("ingestion_max_text_chars", 10_000_000),
        )
        check()
        progress("chunking", 0, None)

        chunker, chunks = self.chunk_pages(pages, get_embedding_tokenizer(), progress)
        leaves = leaf_chunks(chunks)
        if not leaves:
            raise NoIndexableTextError("This PDF has no searchable text.")
        check()
        progress("embedding", 0, len(leaves))
        self.embed_chunks(chunker, chunks, progress, check=check)
        check()
        return document, pages, chunks


class IngestionJobRunner:
    def __init__(self, engine, *, settings=None, processor_factory=None):
        if settings is None:
            settings = get_settings()
        self.repository = IngestionRepository(engine, settings=settings)
        self.processor_factory = processor_factory or (
            lambda: IngestionProcessor(settings)
        )

    def _heartbeat(self, claim, finished, lost, stop):
        while not finished.wait(30):
            if stop.is_set():
                return
            try:
                if not self.repository.heartbeat(claim):
                    lost.set()
                    return
            except SQLAlchemyError:
                # A failed heartbeat is conservatively treated as lease loss.
                logger.warning("Ingestion heartbeat unavailable job=%s", claim.id)
                lost.set()
                return

    def run_once(
        self, stop_event=None, *, job_id=None, revision=None, execution_token=None
    ) -> bool:
        external_stop = stop_event if stop_event is not None else Event()
        if external_stop.is_set():
            return False
        self.repository.cleanup()
        claim = self.repository.claim(
            **(
                {
                    "job_id": job_id,
                    "revision": revision,
                    "execution_token": execution_token,
                }
                if job_id is not None
                else {}
            )
        )
        if claim is None:
            return False
        finished, lost = Event(), Event()
        stop = _StopSignal(external_stop, lost)

        def check():
            if stop.is_set() or not self.repository.current(claim):
                raise InterruptedError("Ingestion work was revoked or stopped.")

        def progress(stage, completed, total):
            # The progress UPDATE checks the same lease fence atomically.
            if stop.is_set():
                raise InterruptedError("Ingestion stopped.")
            if not self.repository.progress(claim, stage, completed, total):
                raise InterruptedError("Ingestion lease was lost.")
            if stop.is_set():
                raise InterruptedError("Ingestion stopped.")

        heartbeat = Thread(
            target=self._heartbeat, args=(claim, finished, lost, stop), daemon=True
        )
        heartbeat.start()
        try:
            check()
            document, pages, chunks = self.processor_factory().prepare(
                claim, progress, check
            )
            check()
            progress("persisting", 0, None)
            self.repository.publish(claim, document, pages, chunks, stop_event=stop)
        except InterruptedError:
            # Cancellation already persisted its outcome; stopped work is reclaimed
            # after lease expiry. Neither is a parser/provider failure.
            pass
        except Exception as exc:  # noqa: BLE001 - durable worker records safe failures, never provider text
            if isinstance(exc, DocumentCapacityError):
                code, error, transient, retained = (
                    "document_capacity_exceeded",
                    str(exc),
                    False,
                    False,
                )
            elif isinstance(exc, NoIndexableTextError):
                code, error, transient, retained = (
                    "no_indexable_text",
                    "This PDF has no searchable text.",
                    False,
                    False,
                )
            elif isinstance(exc, InvalidDocumentError):
                code, error, transient, retained = "invalid_pdf", str(exc), False, False
            else:
                transient = isinstance(
                    exc, (TimeoutError, ConnectionError, OSError, SQLAlchemyError)
                )
                code = "processing_unavailable" if transient else "processing_failed"
                error = (
                    "Document processing is temporarily unavailable."
                    if transient
                    else "Document processing failed. Retry or upload the file again."
                )
                retained = True
            logger.warning(
                "Ingestion failed job=%s error=%s", claim.id, type(exc).__name__
            )
            if not stop.is_set():
                self.repository.fail(
                    claim,
                    error_code=code,
                    error=error,
                    transient=transient,
                    retain_source=retained,
                )
        finally:
            finished.set()
            heartbeat.join(timeout=2)
        return True
