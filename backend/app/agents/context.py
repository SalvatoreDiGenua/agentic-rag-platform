from dataclasses import dataclass, field
from uuid import UUID

from ..models.document import DocumentRetrievedChunk, DocumentRetrievedChunks
from ..services.retrieval import RetrievalService
from ..services.validation import ValidationService


@dataclass
class KnowledgeBaseContext:
    """Contesto di UNA richiesta, passato ai tool dal runtime dell'agent.

    Oltre ai servizi, tiene il "registro" dei chunk recuperati nella richiesta:
    i tool di validazione ricevono dall'LLM solo gli id dei chunk (non il testo,
    che costerebbe token e rischierebbe di essere alterato) e li risolvono qui.
    Essendo creato a ogni richiesta, il registro non si mescola tra utenti.
    """

    retrieval_service: RetrievalService
    validation_service: ValidationService
    retrieved: dict[UUID, DocumentRetrievedChunk] = field(default_factory=dict)
    rejected_chunk_ids: set[UUID] = field(default_factory=set)

    def register(
        self, chunks: DocumentRetrievedChunks
    ) -> tuple[DocumentRetrievedChunks, int]:
        """Registra i chunk di una ricerca. Ritorna (chunk nuovi, quanti già visti)."""
        new_chunks: DocumentRetrievedChunks = []
        already_seen = 0
        for chunk in chunks:
            if chunk.chunk_id in self.retrieved:
                already_seen += 1
                continue
            self.retrieved[chunk.chunk_id] = chunk
            new_chunks.append(chunk)
        return new_chunks, already_seen

    def resolve(
        self, chunk_ids: list[str] | None
    ) -> tuple[DocumentRetrievedChunks, list[str]]:
        """Trasforma gli id passati dall'LLM in chunk. Ritorna (chunk, id non validi).

        Con `chunk_ids=None` restituisce tutti i chunk della richiesta non ancora
        scartati dal giudice.
        """
        if chunk_ids is None:
            return (
                [
                    chunk
                    for chunk_id, chunk in self.retrieved.items()
                    if chunk_id not in self.rejected_chunk_ids
                ],
                [],
            )

        chunks: DocumentRetrievedChunks = []
        invalid: list[str] = []
        for raw_id in chunk_ids:
            try:
                chunk = self.retrieved.get(UUID(str(raw_id).strip()))
            except ValueError:
                chunk = None
            if chunk is None:
                invalid.append(str(raw_id))
            elif chunk not in chunks:
                chunks.append(chunk)
        return chunks, invalid
