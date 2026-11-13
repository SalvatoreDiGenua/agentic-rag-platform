"""Polling ingestion worker with cooperative page/batch cancellation and leases."""

import asyncio
import logging
from threading import Event, Thread

from sqlalchemy.exc import SQLAlchemyError

from ..dependencies.embedding import get_embedding_tokenizer
from .chunking import ChunkingService
from ..errors import DocumentCapacityError, InvalidDocumentError, NoIndexableTextError
from ..models.document import Document
from ..repositories.ingestion import IngestionRepository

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

    def prepare(self, claim, progress, check):
        from .pdf_extractor import PdfExtractorService

        document = Document(
            id=claim.id,
            name=claim.filename,
            content=claim.source,
            collection_id=claim.collection_id,
            uploaded_at=None,
        )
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

        # Chunk preparation does not need or initialize an embedding model.
        chunker = ChunkingService.from_tokenizer(get_embedding_tokenizer())
        chunks = chunker.chunk(
            pages,
            embed=False,
            progress=lambda done, total: progress("chunking", done, total),
            max_chunks=self._setting("ingestion_max_chunks", 20_000),
        )
        parents = {chunk.parent_id for chunk in chunks if chunk.parent_id is not None}
        if not any(chunk.id not in parents for chunk in chunks):
            raise NoIndexableTextError("This PDF has no searchable text.")
        check()
        progress("embedding", 0, sum(chunk.id not in parents for chunk in chunks))
        from ..dependencies.embedding import get_embedding_service

        chunker.embedding_service = get_embedding_service()
        check()
        chunker.embed_chunks(
            chunks,
            batch_size=self._setting("ingestion_embedding_batch_size", 16),
            progress=lambda done, total: progress("embedding", done, total),
        )
        check()
        return document, pages, chunks


class IngestionJobRunner:
    def __init__(self, engine, *, settings=None, processor_factory=None):
        if settings is None:
            from ..dependencies.config import get_settings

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

    def run_once(self, stop_event=None) -> bool:
        external_stop = stop_event if stop_event is not None else Event()
        if external_stop.is_set():
            return False
        self.repository.cleanup()
        claim = self.repository.claim()
        if claim is None:
            return False
        finished, lost = Event(), Event()
        stop = _StopSignal(external_stop, lost)

        def check():
            if stop.is_set() or not self.repository.current(claim):
                raise InterruptedError("Ingestion work was revoked or stopped.")

        def progress(stage, completed, total):
            check()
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

    async def run(self, stop_event=None):
        stop = stop_event if stop_event is not None else Event()
        while not stop.is_set():
            try:
                worked = await asyncio.to_thread(self.run_once, stop)
            except asyncio.CancelledError:
                stop.set()
                raise
            except Exception as exc:  # noqa: BLE001 - recover from unavailable bootstrap/database
                logger.warning(
                    "Ingestion worker unavailable error=%s", type(exc).__name__
                )
                worked = False
            if not worked and not stop.is_set():
                await asyncio.sleep(2)
