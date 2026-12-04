# Le euristiche testuali eliminano passaggi quasi identici e segnalano estratti che
# sembrano interrompersi a metà frase.

import re

from ..models.document import DocumentRetrievedChunk, DocumentRetrievedChunks

_WORD_RE = re.compile(r"\w+", re.UNICODE)


def _tokens(text: str) -> frozenset[str]:
    return frozenset(_WORD_RE.findall(text.lower()))


def _jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def deduplicate_chunks(
    chunks: DocumentRetrievedChunks,
    similarity_threshold: float = 0.9,
) -> DocumentRetrievedChunks:
    """Rimuove i chunk quasi identici (controllo deterministico, senza LLM).

    Due chunk sono "quasi identici" se l'insieme delle loro parole ha una
    similarità di Jaccard >= `similarity_threshold`. L'ordine di ingresso è
    preservato: tra due duplicati resta il primo, cioè quello meglio
    posizionato nel ranking.
    """
    kept: list[tuple[DocumentRetrievedChunk, frozenset[str]]] = []

    for chunk in chunks:
        chunk_tokens = _tokens(chunk.text)
        is_duplicate = any(
            _jaccard(chunk_tokens, kept_tokens) >= similarity_threshold
            for _, kept_tokens in kept
        )
        if not is_duplicate:
            kept.append((chunk, chunk_tokens))

    return [chunk for chunk, _ in kept]


_MID_SENTENCE_ENDINGS = (",", ";", "-", "\u2013", "\u2014", "(")


def looks_truncated(text: str) -> bool:
    """True se il chunk sembra interrotto a metà frase.

    I chunk finiscono dove li taglia lo splitter, non dove finisce un concetto.
    Euristica: finisce con una lettera minuscola o con una virgola/trattino ->
    quasi certamente la frase continua nel chunk successivo. Chi termina con
    punto, due punti, numero (es. numero di pagina) o maiuscola NON è segnalato.
    """
    stripped = text.rstrip()
    if not stripped:
        return False
    last = stripped[-1]
    return (last.isalpha() and last.islower()) or last in _MID_SENTENCE_ENDINGS
