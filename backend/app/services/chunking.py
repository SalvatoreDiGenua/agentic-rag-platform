# La suddivisione gerarchica genera passaggi brevi ricercabili e conserva il contesto
# dei segmenti più ampi.

from collections import Counter
from collections.abc import Callable, Sequence
from functools import cached_property, lru_cache
from itertools import pairwise
from math import isfinite
from uuid import UUID

from llama_index.core.node_parser import HierarchicalNodeParser, SentenceSplitter
from llama_index.core.schema import Document as LlamaDocument
from llama_index.core.utils import get_tokenizer
from nltk.tokenize import PunktSentenceTokenizer
from tokenizers import Tokenizer

from ..constants import EMBED_BATCH_SIZE
from ..errors import DocumentCapacityError
from ..models.document import DocumentChunk, DocumentChunks, DocumentPages, leaf_chunks
from .document_structure import document_sources, normalize_text, structured_sources
from .embedding import EmbeddingService
from .pdf_layout import PageBlock

DEFAULT_CHILD_TOKENS = 192
_PARENT_TOKENS = 480
_SENTENCE_TOKENIZER = PunktSentenceTokenizer()


@lru_cache(maxsize=2)
def _token_budget(tokenizer: Tokenizer) -> tuple[Callable[[str], list[int]], int]:
    child_limit = DEFAULT_CHILD_TOKENS
    if truncation := tokenizer.truncation:
        child_limit = min(
            child_limit,
            truncation["max_length"] - tokenizer.num_special_tokens_to_add(False),
        )
    # Count the complete embedding input without mutating the shared tokenizer.
    counter = Tokenizer.from_str(tokenizer.to_str())
    counter.no_truncation()
    counter.no_padding()

    def encode(text: str) -> list[int]:
        return counter.encode(text, add_special_tokens=False).ids

    return encode, child_limit


def _split_sentences(text: str) -> list[str]:
    # Use Punkt without a corpus and preserve whitespace for PDF source offsets.
    starts = [start for start, _ in _SENTENCE_TOKENIZER.span_tokenize(text)]
    return [text[start:end] for start, end in pairwise([0, *starts[1:], len(text)])]


class ChunkingService:
    @classmethod
    def from_tokenizer(
        cls, tokenizer: Tokenizer, embedding_service=None
    ) -> "ChunkingService":
        return cls(embedding_service, tokenizer_factory=lambda: tokenizer)

    def __init__(
        self,
        embedding_service: EmbeddingService | None,
        *,
        tokenizer: Callable[[str], Sequence[int | str]] | None = None,
        child_token_limit: int = DEFAULT_CHILD_TOKENS,
        tokenizer_factory: Callable[[], Tokenizer] | None = None,
    ):
        self.embedding_service = embedding_service
        self._tokenizer = tokenizer
        self._child_token_limit = child_token_limit
        self._tokenizer_factory = tokenizer_factory

    @cached_property
    def token_budget(self) -> tuple[Callable[[str], Sequence[int | str]], int]:
        if self._tokenizer_factory is not None:
            return _token_budget(self._tokenizer_factory())
        return self._tokenizer or get_tokenizer(), self._child_token_limit

    @cached_property
    def parser(self) -> HierarchicalNodeParser:
        tokenizer, child_token_limit = self.token_budget

        def split_tokens(text: str) -> Sequence[int | str]:
            # Leaves expose normalized PDF text after splitting. The embedding
            # budget separately measures the exact payload, including any prefix.
            if self._tokenizer_factory is not None:
                text = normalize_text(text)
            return tokenizer(text)

        return HierarchicalNodeParser.from_defaults(
            node_parser_ids=["parent", "leaf"],
            node_parser_map={
                name: SentenceSplitter(
                    chunk_size=size,
                    chunk_overlap=0,
                    paragraph_separator="\n\n",
                    tokenizer=split_tokens,
                    chunking_tokenizer_fn=_split_sentences,
                    include_metadata=False,
                    include_prev_next_rel=False,
                )
                for name, size in (
                    ("parent", _PARENT_TOKENS),
                    ("leaf", child_token_limit),
                )
            },
        )

    def chunk(
        self,
        document_pages: DocumentPages,
        *,
        blocks: Sequence[PageBlock] = (),
        embed: bool = True,
        progress: Callable[[int, int], None] | None = None,
        max_chunks: int = 20_000,
    ) -> DocumentChunks:
        indices: Counter[UUID] = Counter()
        chunks: DocumentChunks = []
        sources = structured_sources(document_pages, blocks) or list(
            document_sources(document_pages)
        )
        for source_index, source in enumerate(sources, start=1):
            document = LlamaDocument(text=source.text)
            nodes = self.parser.get_nodes_from_documents([document])
            containers = {document.node_id: (document.text, 0)}
            next_offsets: Counter[str] = Counter()
            parent_ids: dict[str, UUID] = {}
            for node in nodes:
                related_parent = node.parent_node
                container_id = (
                    related_parent.node_id if related_parent else document.node_id
                )
                container, offset = containers[container_id]
                text = node.get_content()
                # With no overlap, the next occurrence after the previous node
                # distinguishes repeated excerpts inside the same parent.
                start = container.index(text, next_offsets[container_id])
                next_offsets[container_id] = start + len(text)
                children = node.child_nodes or []
                if children:
                    containers[node.node_id] = (text, offset + start)
                normalized = normalize_text(text)
                if not normalized or len(children) == 1:
                    continue
                if children:
                    parent_ids[node.node_id] = UUID(node.node_id)
                spans = source.page_spans(offset + start, offset + start + len(text))
                page_id = spans[0].page_id
                embedding_text = None
                if not children and source.embedding_prefix:
                    contextual = source.embedding_prefix + normalized
                    tokenizer, limit = self.token_budget
                    if len(tokenizer(contextual)) <= limit:
                        embedding_text = contextual
                chunk = DocumentChunk(
                    id=UUID(node.node_id),
                    page_id=page_id,
                    chunk_index=indices[page_id],
                    text=normalized,
                    embedding_text=embedding_text,
                    embedding=None,
                    parent_id=parent_ids.get(container_id),
                    source_spans=spans,
                )
                indices[page_id] += 1
                chunks.append(chunk)
                if len(chunks) > max_chunks:
                    raise DocumentCapacityError("PDF exceeds the indexed chunk limit.")
            if progress is not None:
                progress(source_index, len(sources))
        if embed:
            self.embed_chunks(chunks)
        return chunks

    def embed_chunks(
        self,
        chunks: DocumentChunks,
        *,
        batch_size: int = EMBED_BATCH_SIZE,
        progress: Callable[[int, int], None] | None = None,
    ) -> None:
        if not 1 <= batch_size <= 64:
            raise ValueError("Embedding batch size must be between 1 and 64.")
        leaves = leaf_chunks(chunks)
        expected_size = getattr(self.embedding_service, "vector_size", None)
        if progress is not None:
            progress(0, len(leaves))
        for start in range(0, len(leaves), batch_size):
            batch = leaves[start : start + batch_size]
            embeddings = self.embedding_service.embed_many(
                [leaf.embedding_text or leaf.text for leaf in batch]
            )
            if len(embeddings) != len(batch):
                raise ValueError(
                    "Embedding batch cardinality does not match its input."
                )
            for leaf, embedding in zip(batch, embeddings, strict=True):
                if expected_size is None:
                    expected_size = len(embedding)
                if (
                    not embedding
                    or len(embedding) != expected_size
                    or not all(isfinite(v) for v in embedding)
                ):
                    raise ValueError(
                        "Embedding vector has an invalid dimension or value."
                    )
                leaf.embedding = embedding
            if progress is not None:
                progress(start + len(batch), len(leaves))
