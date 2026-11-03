from dataclasses import dataclass, field
from uuid import UUID

from ..models.document import (
    DocumentPageDetails,
    DocumentRetrievedChunk,
    DocumentRetrievedChunks,
)
from ..services.retrieval import RetrievalService
from ..services.validation import ValidationService


def _parse_uuid(raw: object) -> UUID | None:
    try:
        return UUID(str(raw).strip())
    except ValueError:
        return None


@dataclass
class KnowledgeBaseContext:
    """Contesto di UNA richiesta, passato ai tool dal runtime dell'agent.

    Oltre ai servizi, tiene il "registro" delle fonti viste nella richiesta:
    - `retrieved`: i chunk restituiti dalle ricerche;
    - `pages_read`: le pagine lette con `read_page`, che per la verifica sono
      evidenza a tutti gli effetti (l'LLM ha basato la risposta anche su di esse).
    I tool di validazione ricevono dall'LLM solo gli id (non il testo, che
    costerebbe token e rischierebbe di essere alterato) e li risolvono qui.
    Essendo creato a ogni richiesta, il registro non si mescola tra utenti.
    """

    retrieval_service: RetrievalService
    validation_service: ValidationService
    retrieved: dict[UUID, DocumentRetrievedChunk] = field(default_factory=dict)
    pages_read: dict[UUID, DocumentRetrievedChunk] = field(default_factory=dict)
    rejected_chunk_ids: set[UUID] = field(default_factory=set)
    verified_draft: str | None = None
    verified_evidence_ids: set[UUID] = field(default_factory=set)
    verification_status: str = "not_required"
    search_attempted: bool = False
    search_count: int = 0
    max_searches: int = 2
    # Per-request budgeting and recovery; never shared between conversations.
    grounding_checks: int = 0
    # Two agent-submitted drafts, plus one reserved judge call that may
    # validate a shorter answer proposed by the judge on a negative verdict.
    max_grounding_checks: int = 3
    grounding_submissions: int = 0
    max_grounding_submissions: int = 2
    covers_question: bool | None = None
    missing_aspects: list[str] = field(default_factory=list)
    last_unsupported_claims: list[str] = field(default_factory=list)
    last_failed_draft: str | None = None

    @property
    def has_verified_answer(self) -> bool:
        return (
            bool(self.verified_draft)
            and self.verification_status in ("verified", "partial_verified")
            and not any(
                cid in self.rejected_chunk_ids
                for cid in self.verified_evidence_ids
                if cid in self.retrieved
            )
        )

    def record_coverage(self, *, covers_question: bool, missing_aspects: list[str]) -> None:
        self.covers_question = covers_question
        self.missing_aspects = list(missing_aspects)


    def mark_verification_failed(self, status: str = "failed") -> None:
        # A later rejected draft must not discard an earlier positively
        # checked answer from the same request.
        if not self.has_verified_answer:
            self.verification_status = status
            self.verified_draft = None
            self.verified_evidence_ids.clear()

    def mark_verified(self, draft: str, evidence: DocumentRetrievedChunks) -> None:
        self.verification_status = (
            "partial_verified" if self.covers_question is False else "verified"
        )
        self.verified_draft = draft
        self.verified_evidence_ids = {chunk.chunk_id for chunk in evidence}

    def verified_retrieved_chunks(self) -> DocumentRetrievedChunks:
        # Page reads use synthetic chunk IDs, so do not persist page IDs
        # into the conversation_message_chunks foreign key.
        return [
            chunk for cid, chunk in self.retrieved.items()
            if cid in self.verified_evidence_ids
            and cid not in self.rejected_chunk_ids
        ]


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

    def register_page(self, page: DocumentPageDetails, shown_text: str) -> None:
        """Registra una pagina letta. `shown_text` è il testo che l'LLM ha visto
        davvero (anche se troncato): è quello contro cui si verifica."""
        self.pages_read[page.page_id] = DocumentRetrievedChunk(
            document_id=page.document_id,
            document_name=page.document_name,
            page_id=page.page_id,
            chunk_id=page.page_id,  # per la verifica la pagina si identifica col suo id
            text=shown_text,
            score=1.0,
        )

    def _usable_chunks(self) -> DocumentRetrievedChunks:
        return [
            chunk
            for chunk_id, chunk in self.retrieved.items()
            if chunk_id not in self.rejected_chunk_ids
        ]

    def resolve(
        self, chunk_ids: list[str] | None
    ) -> tuple[DocumentRetrievedChunks, list[str]]:
        """Trasforma gli id passati dall'LLM in chunk. Ritorna (chunk, id non validi).

        Un identificatore può essere il chunk_id, oppure il page_id di un
        chunk già recuperato: in quel caso sono inclusi tutti i chunk della
        pagina. Se NESSUN id è valido (refusi, id inventati), si ripiega
        sui chunk non scartati; un refuso non blocca la valutazione.
        """
        if not chunk_ids:
            return self._usable_chunks(), []

        selected: DocumentRetrievedChunks = []
        invalid: list[str] = []
        for raw_id in chunk_ids:
            parsed = _parse_uuid(raw_id)
            if parsed is None:
                invalid.append(str(raw_id))
                continue
            matches = (
                [self.retrieved[parsed]]
                if parsed in self.retrieved
                else [
                    chunk for chunk in self.retrieved.values()
                    if chunk.page_id == parsed
                ]
            )
            if not matches:
                invalid.append(str(raw_id))
            else:
                for chunk in matches:
                    if chunk not in selected:
                        selected.append(chunk)

        return (selected or self._usable_chunks()), invalid

    def resolve_evidence(
        self, chunk_ids: list[str] | None
    ) -> tuple[DocumentRetrievedChunks, list[str]]:
        """Evidenza per la verifica del grounding: chunk scelti + TUTTE le pagine lette.

        Le pagine lette entrano sempre: se l'LLM ha letto una pagina per
        completare un chunk troncato, la verifica deve poterla vedere.
        Gli id possono essere chunk_id oppure id di pagine lette.
        """
        pages = list(self.pages_read.values())
        if not chunk_ids:
            return self._usable_chunks() + pages, []

        selected: DocumentRetrievedChunks = []
        invalid: list[str] = []
        for raw_id in chunk_ids:
            parsed = _parse_uuid(raw_id)
            if parsed is None:
                invalid.append(str(raw_id))
                continue
            # Accept identifiers of retrieved pages as well as chunk UUIDs;
            # this prevents the model from accidentally dropping evidence.
            if parsed in self.retrieved:
                matches = [self.retrieved[parsed]]
            elif parsed in self.pages_read:
                matches = [self.pages_read[parsed]]
            else:
                matches = [
                    chunk for chunk in self.retrieved.values()
                    if chunk.page_id == parsed
                ]
            usable = [
                source for source in matches
                if not (
                    source.chunk_id in self.retrieved
                    and source.chunk_id in self.rejected_chunk_ids
                )
            ]
            if not usable:
                invalid.append(str(raw_id))
            else:
                for source in usable:
                    if source not in selected:
                        selected.append(source)

        # Nessun id valido (refusi): si ripiega su tutti i chunk non scartati.
        selected_chunks = (
            [c for c in selected if c.chunk_id in self.retrieved]
            if selected
            else self._usable_chunks()
        )
        return [c for c in selected_chunks if c.chunk_id not in self.rejected_chunk_ids] + pages, invalid


def ignored_ids_note(invalid_ids: list[str]) -> str:
    """Avvisa l'LLM quando un id non corrisponde a chunk o pagine viste."""
    return (
        "Attenzione: ignorati identificatori non presenti nei risultati di "
        f"ricerca: {', '.join(invalid_ids)}. Sono accettati `chunk_id` e "
        "`page_id` delle pagine con chunk già recuperati. "
        "Se nessun id era valido, ho usato tutti i chunk recuperati."
    )
