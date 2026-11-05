from collections import Counter
from collections.abc import Callable, Sequence
from itertools import pairwise
from uuid import UUID

from llama_index.core.node_parser import HierarchicalNodeParser, SentenceSplitter
from llama_index.core.schema import Document as LlamaDocument
from nltk.tokenize import PunktSentenceTokenizer

from ..constants import EMBED_BATCH_SIZE
from ..models.document import DocumentChunk, DocumentChunks, DocumentPages
from .document_structure import document_sources, normalize_text
from .embedding import EmbeddingService

DEFAULT_CHILD_TOKENS = 192
_PARENT_TOKENS = 480
_SENTENCE_TOKENIZER = PunktSentenceTokenizer()


def _split_sentences(text: str) -> list[str]:
    # Use Punkt without a corpus and preserve whitespace for PDF source offsets.
    starts = [start for start, _ in _SENTENCE_TOKENIZER.span_tokenize(text)]
    return [text[start:end] for start, end in pairwise([0, *starts[1:], len(text)])]


class ChunkingService:
    def __init__(
        self,
        embedding_service: EmbeddingService,
        *,
        tokenizer: Callable[[str], Sequence[int | str]] | None = None,
        child_token_limit: int = DEFAULT_CHILD_TOKENS,
    ):
        self.embedding_service = embedding_service
        self.parser = HierarchicalNodeParser.from_defaults(
            node_parser_ids=["parent", "leaf"],
            node_parser_map={
                name: SentenceSplitter(
                    chunk_size=size,
                    chunk_overlap=0,
                    paragraph_separator="\n\n",
                    tokenizer=tokenizer,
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

    def chunk(self, document_pages: DocumentPages) -> DocumentChunks:
        indices: Counter[UUID] = Counter()
        chunks: DocumentChunks = []
        leaves: DocumentChunks = []
        for source in document_sources(document_pages):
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
                chunk = DocumentChunk(
                    id=UUID(node.node_id),
                    page_id=page_id,
                    chunk_index=indices[page_id],
                    text=normalized,
                    embedding=None,
                    parent_id=parent_ids.get(container_id),
                    source_spans=spans,
                )
                indices[page_id] += 1
                chunks.append(chunk)
                if not children:
                    leaves.append(chunk)

        for start in range(0, len(leaves), EMBED_BATCH_SIZE):
            batch = leaves[start : start + EMBED_BATCH_SIZE]
            embeddings = self.embedding_service.embed_many(
                [leaf.text for leaf in batch]
            )
            for leaf, embedding in zip(batch, embeddings, strict=True):
                leaf.embedding = embedding
        return chunks
