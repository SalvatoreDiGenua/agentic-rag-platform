# Lo stato del turno collega i passaggi mostrati al modello alle citazioni che potranno
# essere salvate.

from dataclasses import dataclass, field
from threading import Lock
from uuid import UUID

from langchain_core.messages import BaseMessage

from ..knowledge_graph.graph_retrieval import GraphPath
from ..models.conversation import VerificationStatus
from ..models.document import (
    DocumentPageDetails,
    DocumentRetrievedChunk,
    DocumentRetrievedChunks,
)
from ..models.query_understanding import QueryInterpretation, SearchAttempt
from ..models.retrieval import RetrievalMode
from ..models.validation import SupportedClaim
from ..services.query_understanding import (
    QueryUnderstandingService,
    format_evidence_question,
)
from ..services.retrieval import RetrievalService
from ..services.validation import ValidationService


def _parse_uuid(raw: object) -> UUID | None:
    try:
        return UUID(str(raw).strip())
    except ValueError:
        return None


@dataclass(frozen=True)
class GradeInputs:
    question: str
    chunk_ids: tuple[UUID, ...]
    graph_passages: tuple[tuple[int, ...], ...]
    search_count: int
    max_searches: int
    policy_stop_reason: str | None


@dataclass(frozen=True)
class GradeState:
    covers_question: bool | None
    missing_aspects: tuple[str, ...]
    rejected_ids: frozenset[UUID]
    graph_paths: tuple[GraphPath, ...]


@dataclass(frozen=True)
class GradeCacheEntry:
    inputs: GradeInputs
    state_after: GradeState
    message: str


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
    # New search results are quarantined until a successful relevance grade.
    pending_grade_ids: set[UUID] = field(default_factory=set)
    # Claim -> actual DB chunks that support it (never page synthetic IDs).
    verified_claims: list[dict[str, object]] = field(default_factory=list)
    verified_draft: str | None = None
    verified_evidence_ids: set[UUID] = field(default_factory=set)
    verification_status: VerificationStatus = "not_required"
    search_attempted: bool = False
    search_count: int = 0
    search_requests: set[tuple[str, str]] = field(default_factory=set)
    search_lock: Lock = field(default_factory=Lock, repr=False, compare=False)
    model_calls: int = 0
    routing_calls: int = 0
    routing_duration_ms: float = 0.0
    grading_calls: int = 0
    grading_duration_ms: float = 0.0
    max_searches: int = 2
    # Per-request budgeting and recovery; never shared between conversations.
    grounding_checks: int = 0
    # Two agent-submitted drafts, plus one reserved judge call that may
    # validate a shorter answer proposed by the judge on a negative verdict.
    max_grounding_checks: int = 3
    grounding_submissions: int = 0
    max_grounding_submissions: int = 2
    grounding_timeout_seconds: float | None = None
    grounding_deadline: float | None = None
    grounding_lock: Lock = field(default_factory=Lock, repr=False, compare=False)
    covers_question: bool | None = None
    missing_aspects: list[str] = field(default_factory=list)
    last_unsupported_claims: list[str] = field(default_factory=list)
    last_grounding_draft: str | None = None
    fallback_answer: str | None = None
    retrieval_mode: RetrievalMode = RetrievalMode.VECTOR
    collection_id: UUID | None = None
    query_understanding_enabled: bool = False
    single_query_plan: bool = False
    retrieval_lexical: bool = False
    retrieval_rerank_after_fusion: bool = False
    graph_paths: list[GraphPath] = field(default_factory=list)
    supplemental_parents: dict[UUID, str] = field(default_factory=dict)
    planner: QueryUnderstandingService | None = None
    interpretation: QueryInterpretation | None = None
    original_question: str = ""
    prior_messages: list[BaseMessage] = field(default_factory=list)
    routed_standalone_question: str | None = None
    search_attempts: list[SearchAttempt] = field(default_factory=list)
    planner_call_count: int = 0
    planner_status: str = "not_called"
    planner_duration_ms: float = 0.0
    conversation_id: UUID | None = None
    agent_type: str = "unknown"
    policy_stop_reason: str | None = None
    turn_metrics_enabled: bool = False
    tool_reuse_enabled: bool = False
    read_page_outputs: dict[UUID, str] = field(default_factory=dict)
    last_grade: GradeCacheEntry | None = None
    page_reads: int = 0
    page_read_ms: float = 0.0
    grounding_ms: float = 0.0
    langgraph_model_calls: int = 0
    page_reuse_hits: int = 0
    grade_reuse_hits: int = 0
    page_reuse_eligible: int = 0
    grade_reuse_eligible: int = 0

    def grade_state(self) -> GradeState:
        return GradeState(
            self.covers_question,
            tuple(self.missing_aspects),
            frozenset(self.rejected_chunk_ids),
            tuple(self.graph_paths),
        )

    # Il giudice riceve anche la domanda originale per preservare i vincoli del turno.
    def evidence_question(self, supplied_question: str = "") -> str:
        if not self.query_understanding_enabled:
            return supplied_question or self.original_question
        original = self.original_question or supplied_question
        if self.planner_status == "success" and self.interpretation:
            substantive = self.interpretation.standalone_question
        elif self.single_query_plan:
            substantive = original
        else:
            substantive = (
                self.routed_standalone_question or supplied_question or original
            )
        return format_evidence_question(original, substantive)

    def supplemental_context(self, chunks: DocumentRetrievedChunks) -> str:
        parent_ids = dict.fromkeys(chunk.parent_id for chunk in chunks)
        remaining = 4000
        texts = []
        for parent_id in parent_ids:
            if parent_id is None:
                continue
            text = self.supplemental_parents.get(parent_id)
            if text and len(text) <= remaining:
                texts.append(text)
                remaining -= len(text) + 2
        if not texts:
            return ""
        return (
            "\n\nContesto aggiuntivo per orientarti. Fonda le affermazioni "
            "sui passaggi citabili.\n" + "\n\n".join(texts)
        )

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

    def record_coverage(
        self, *, covers_question: bool, missing_aspects: list[str]
    ) -> None:
        self.covers_question = covers_question
        self.missing_aspects = list(missing_aspects)

    def require_grading(self, chunks: DocumentRetrievedChunks) -> None:
        self.pending_grade_ids.update(chunk.chunk_id for chunk in chunks)

    def mark_graded(self, chunks: DocumentRetrievedChunks) -> None:
        self.pending_grade_ids.difference_update(chunk.chunk_id for chunk in chunks)

    @property
    def has_pending_grading(self) -> bool:
        return bool(self.pending_grade_ids)

    def mark_verification_failed(self, status: VerificationStatus = "failed") -> None:
        # A later rejected draft must not discard an earlier positively
        # checked answer from the same request.
        if not self.has_verified_answer:
            self.verification_status = status
            self.verified_draft = None
            self.verified_evidence_ids.clear()
            self.verified_claims.clear()

    def mark_verified(
        self,
        draft: str,
        evidence: DocumentRetrievedChunks,
        supported_claims: list[SupportedClaim] | None = None,
    ) -> None:
        self.verification_status = (
            "partial_verified" if self.covers_question is False else "verified"
        )
        self.verified_draft = draft
        self.verified_claims.clear()

        if supported_claims is None:
            # Backward-compatible use by internal tests/direct callers; the
            # production tool always supplies the judge's explicit mapping.
            self.verified_evidence_ids = {
                source.chunk_id
                for source in evidence
                if source.chunk_id in self.retrieved
                and source.chunk_id not in self.rejected_chunk_ids
            }
            return

        cited: set[UUID] = set()
        for mapping in supported_claims:
            claim_ids: set[UUID] = set()
            claim_page_ids: set[UUID] = set()
            for number in mapping.evidence_numbers:
                if not (1 <= number <= len(evidence)):
                    continue
                passage = evidence[number - 1]
                if passage.chunk_id in self.retrieved:
                    chunk = self.retrieved[passage.chunk_id]
                    if (
                        chunk.chunk_id not in self.rejected_chunk_ids
                        and chunk.chunk_id not in self.pending_grade_ids
                    ):
                        claim_ids.add(chunk.chunk_id)
                elif passage.page_id in self.pages_read:
                    # A full-page quotation is not equivalent to any single
                    # retrieved DB chunk, so record a page citation instead.
                    claim_page_ids.add(passage.page_id)
            if mapping.claim.strip() and (claim_ids or claim_page_ids):
                self.verified_claims.append(
                    {
                        "claim": mapping.claim,
                        "chunk_ids": sorted(claim_ids, key=str),
                        "page_ids": sorted(claim_page_ids, key=str),
                    }
                )
                cited.update(claim_ids)
        # No valid attribution -> no sources in the HTTP response.
        self.verified_evidence_ids = cited

    def verified_retrieved_chunks(self) -> DocumentRetrievedChunks:
        # Page reads use synthetic chunk IDs, so do not persist page IDs
        # into the conversation_message_chunks foreign key.
        return [
            chunk
            for cid, chunk in self.retrieved.items()
            if cid in self.verified_evidence_ids
            and cid not in self.rejected_chunk_ids
            and cid not in self.pending_grade_ids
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
                    chunk
                    for chunk in self.retrieved.values()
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
        # Page reads are evidence only when they belong to a relevant,
        # graded retrieved chunk. This prevents a rejected page from
        # re-entering the grounding prompt via a synthetic page ID.
        usable = [
            c for c in self._usable_chunks() if c.chunk_id not in self.pending_grade_ids
        ]
        accepted_pages = {c.page_id for c in usable}
        pages = [
            page
            for page_id, page in self.pages_read.items()
            if page_id in accepted_pages
            or (not self.search_attempted and not self.retrieved)
        ]
        if not chunk_ids:
            return usable + pages, []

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
                matches = (
                    [self.pages_read[parsed]]
                    if self.pages_read[parsed] in pages
                    else []
                )
            else:
                matches = [
                    chunk
                    for chunk in self.retrieved.values()
                    if chunk.page_id == parsed
                ]
            eligible_matches = [
                source
                for source in matches
                if not (
                    source.chunk_id in self.retrieved
                    and source.chunk_id in self.rejected_chunk_ids
                )
                and source.chunk_id not in self.pending_grade_ids
            ]
            if not eligible_matches:
                invalid.append(str(raw_id))
            else:
                for source in eligible_matches:
                    if source not in selected:
                        selected.append(source)

        # Nessun id valido (refusi): si ripiega su tutti i chunk non scartati.
        selected_chunks = (
            [c for c in selected if c.chunk_id in self.retrieved]
            if selected
            else usable
        )
        return [
            c
            for c in selected_chunks
            if c.chunk_id not in self.rejected_chunk_ids
            and c.chunk_id not in self.pending_grade_ids
        ] + pages, invalid


def ignored_ids_note(invalid_ids: list[str]) -> str:
    """Avvisa l'LLM quando un id non corrisponde a chunk o pagine viste."""
    return (
        "Attenzione: ignorati identificatori non presenti nei risultati di "
        f"ricerca: {', '.join(invalid_ids)}. Sono accettati `chunk_id` e "
        "`page_id` delle pagine con chunk già recuperati. "
        "Se nessun id era valido, ho usato tutti i chunk recuperati."
    )
