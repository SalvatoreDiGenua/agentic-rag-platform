# Il riordinamento usa i punteggi del gateway e conserva quelli del recupero originario
# nei risultati.

from abc import ABC, abstractmethod
from math import isfinite

import httpx
from loguru import logger
from pydantic import SecretStr

from ..models.document import DocumentRetrievedChunks


class RerankerService(ABC):
    @abstractmethod
    def rerank(
        self, query: str, chunks: DocumentRetrievedChunks, top_n: int
    ) -> DocumentRetrievedChunks: ...


class OmniRouteRerankerService(RerankerService):
    """Reorder candidates through the gateway while preserving retrieval scores."""

    def __init__(
        self, client: httpx.Client, *, url: str, api_key: SecretStr, model: str
    ):
        self.client = client
        self.url = url
        self.api_key = api_key
        self.model = model

    def rerank(
        self, query: str, chunks: DocumentRetrievedChunks, top_n: int
    ) -> DocumentRetrievedChunks:
        result_count = min(len(chunks), top_n)
        if len(chunks) <= 1 or result_count <= 0:
            return chunks[: max(result_count, 0)]

        try:
            response = self.client.post(
                self.url,
                headers={"Authorization": f"Bearer {self.api_key.get_secret_value()}"},
                json={
                    "model": self.model,
                    "query": query,
                    "documents": [chunk.text for chunk in chunks],
                    "top_n": result_count,
                },
            )
            response.raise_for_status()
            results = response.json()["results"]
            if not isinstance(results, list) or len(results) != result_count:
                raise ValueError("Unexpected reranking result count.")
            positions: dict[int, float] = {}
            for result in results:
                index, score = result["index"], result["relevance_score"]
                if (
                    type(index) is not int
                    or not 0 <= index < len(chunks)
                    or index in positions
                    or type(score) not in (int, float)
                    or not isfinite(score)
                ):
                    raise ValueError("Invalid reranking result.")
                positions[index] = score
            return [
                chunks[index]
                for index in sorted(positions, key=positions.__getitem__, reverse=True)
            ]
        except httpx.HTTPStatusError as exc:
            logger.warning(
                "OmniRoute reranking unavailable, HTTP {}", exc.response.status_code
            )
        except (httpx.RequestError, KeyError, TypeError, ValueError, OverflowError):
            logger.warning("OmniRoute reranking failed or returned invalid results")
        # Se il gateway non risponde correttamente, l'ordine prodotto dal recupero resta
        # utilizzabile.
        return chunks[:result_count]
