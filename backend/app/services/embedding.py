# Il servizio produce vettori per domande e passaggi e controlla che il gateway rispetti
# dimensione e ordine attesi.

from functools import lru_cache
from math import isfinite

import httpx
import huggingface_hub
from huggingface_hub.errors import LocalEntryNotFoundError
from pydantic import SecretStr
from tokenizers import Tokenizer

from ..config import get_settings
from ..constants import VECTOR_DIMENSIONS

_TOKENIZER_REPO = "Xenova/paraphrase-multilingual-mpnet-base-v2"
_TOKENIZER_REVISION = "e5d116277351513fd260955ece953ecddde7046e"


@lru_cache(maxsize=2)
def load_embedding_tokenizer(tokenizer_path: str | None = None) -> Tokenizer:
    if tokenizer_path is None:
        try:
            tokenizer_path = huggingface_hub.hf_hub_download(
                repo_id=_TOKENIZER_REPO,
                filename="tokenizer.json",
                revision=_TOKENIZER_REVISION,
                token=False,
                local_files_only=True,
            )
        except LocalEntryNotFoundError:
            tokenizer_path = huggingface_hub.hf_hub_download(
                repo_id=_TOKENIZER_REPO,
                filename="tokenizer.json",
                revision=_TOKENIZER_REVISION,
                token=False,
            )
    return Tokenizer.from_file(tokenizer_path)


class EmbeddingUnavailableError(ConnectionError):
    """The ingestion worker can retry when OmniRoute is temporarily unavailable."""


class EmbeddingService:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: SecretStr,
        model: str,
        client: httpx.Client | None = None,
    ):
        self._url = f"{base_url.rstrip('/')}/embeddings"
        self._api_key = api_key
        self._model = model
        self._client = client if client is not None else httpx.Client(timeout=30.0)

    @property
    def vector_size(self) -> int:
        return VECTOR_DIMENSIONS

    # Il gateway riceve compiti diversi per vettorizzare una query o un passaggio del
    # corpus.
    def embed(self, text: str) -> list[float]:
        return self._embed([text], task="retrieval.query")[0]

    def embed_many(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        return self._embed(texts, task="retrieval.passage")

    def _embed(self, texts: list[str], *, task: str) -> list[list[float]]:
        try:
            response = self._client.post(
                self._url,
                headers={"Authorization": f"Bearer {self._api_key.get_secret_value()}"},
                json={
                    "model": self._model,
                    "input": texts,
                    "task": task,
                    "dimensions": self.vector_size,
                },
            )
        except httpx.TransportError:
            raise EmbeddingUnavailableError(
                "Embedding gateway connection failed."
            ) from None
        except (httpx.DecodingError, httpx.InvalidURL):
            raise ValueError("Invalid embedding gateway request or response.") from None

        if not response.is_success:
            status = response.status_code
            message = f"Embedding gateway returned HTTP {status}."
            if status in (408, 429) or response.is_server_error:
                raise EmbeddingUnavailableError(message)
            raise ValueError(message)

        try:
            payload = response.json()
        except ValueError:
            raise ValueError("Embedding gateway returned invalid JSON.") from None
        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, list) or len(data) != len(texts):
            raise ValueError("Embedding batch cardinality does not match its input.")

        vectors: list[list[float]] = [[] for _ in texts]
        for item in data:
            index = item.get("index") if isinstance(item, dict) else None
            if (
                type(index) is not int
                or not 0 <= index < len(vectors)
                or vectors[index]
            ):
                raise ValueError("Embedding gateway returned an invalid item index.")
            embedding = item.get("embedding")
            if not isinstance(embedding, list) or len(embedding) != self.vector_size:
                raise ValueError("Embedding vector has an invalid dimension.")
            try:
                vector = [
                    float(value) for value in embedding if type(value) in (int, float)
                ]
            except OverflowError:
                raise ValueError("Embedding vector has an invalid value.") from None
            if len(vector) != self.vector_size or not all(isfinite(v) for v in vector):
                raise ValueError("Embedding vector has an invalid value.")
            vectors[index] = vector
        return vectors


def get_embedding_tokenizer() -> Tokenizer:
    return load_embedding_tokenizer(get_settings().chunking_tokenizer_path)


@lru_cache
def get_embedding_service() -> EmbeddingService:
    settings = get_settings()
    return EmbeddingService(
        base_url=settings.open_ai_url,
        api_key=settings.omniroute_api_key,
        model=settings.embedding_model,
    )
