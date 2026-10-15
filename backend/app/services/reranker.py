from abc import ABC, abstractmethod
from fastembed.rerank.cross_encoder import TextCrossEncoder
from ..models.document import DocumentRetrievedChunks


class RerankerService(ABC):
    @abstractmethod
    def rerank(
        self, query: str, chunks: DocumentRetrievedChunks, top_n: int
    ) -> DocumentRetrievedChunks: ...


class FastembedRerankerService(RerankerService):
    """Riordina i chunk con un cross-encoder (query e chunk letti insieme).

    La ricerca vettoriale confronta due vettori calcolati separatamente; il
    cross-encoder legge domanda e passaggio insieme ed è più preciso, ma più
    lento: per questo si applica solo ai pochi candidati già recuperati.
    Lo `score` di similarità originale NON viene modificato: i punteggi del
    cross-encoder hanno una scala diversa e servono solo per l'ordinamento.
    """

    def __init__(self, cross_encoder: TextCrossEncoder):
        self.cross_encoder = cross_encoder

    def rerank(
        self, query: str, chunks: DocumentRetrievedChunks, top_n: int
    ) -> DocumentRetrievedChunks:
        if len(chunks) <= 1:
            return chunks[:top_n]

        scores = list(self.cross_encoder.rerank(query, [c.text for c in chunks]))
        ranked = sorted(zip(chunks, scores), key=lambda pair: pair[1], reverse=True)
        return [chunk for chunk, _ in ranked[:top_n]]
