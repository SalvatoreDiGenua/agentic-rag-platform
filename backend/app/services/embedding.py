from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path

from fastembed import TextEmbedding
from fastembed.common.preprocessor_utils import load_tokenizer
from fastembed.common.utils import define_cache_dir
from huggingface_hub.errors import LocalEntryNotFoundError


@lru_cache(maxsize=2)
def load_embedding_tokenizer(model_name: str):
    description = next(
        (
            item.copy()
            for item in TextEmbedding.list_supported_models()
            if item["model"].casefold() == model_name.casefold()
        ),
        None,
    )
    if description is None:
        raise ValueError("Embedding model has no supported tokenizer configuration.")
    source = description["sources"].get("hf")
    if source is None:
        raise ValueError("Embedding tokenizer requires a Hugging Face model source.")
    try:
        directory = TextEmbedding.download_files_from_huggingface(
            source, str(define_cache_dir()), [], local_files_only=True
        )
    except LocalEntryNotFoundError:
        directory = TextEmbedding.download_files_from_huggingface(
            source, str(define_cache_dir()), []
        )
    tokenizer, _ = load_tokenizer(Path(directory))
    return tokenizer


class EmbeddingService:
    def __init__(self, embedding_model: TextEmbedding):
        self.embedding_model = embedding_model

    @property
    def vector_size(self) -> int:
        return self.embedding_model.embedding_size

    def embed(self, text: str) -> list[float]:
        return self.embed_many([text])[0]

    def embed_many(self, texts: list[str]) -> list[list[float]]:
        """Embedding di più testi in una sola chiamata (batch): molto più
        veloce che chiamare `embed` in un ciclo."""
        if not texts:
            return []
        return self.__to_float_lists(self.embedding_model.embed(texts))

    def __to_float_lists(self, vectors: Iterable[Iterable[float]]) -> list[list[float]]:
        return [[float(value) for value in vector] for vector in vectors]
