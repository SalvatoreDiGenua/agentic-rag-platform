# La verifica confronta la bozza con le fonti ammesse nel turno e registra quali
# passaggi sostengono ogni affermazione.

from time import monotonic

from langchain.tools import ToolRuntime, tool
from loguru import logger
from pydantic import BaseModel, Field

from ...models.document import DocumentRetrievedChunks
from ...models.types import NonEmptyString
from ...models.validation import GroundingVerdict
from ..context import KnowledgeBaseContext, ignored_ids_note
from ..tool_activity import GROUNDING_UNSUPPORTED_HEADER


def _unsupported_claims_report(claims: list[str]) -> str:
    # Keep one entry per line so the public tool activity can extract just the list.
    normalized = dict.fromkeys(" ".join(claim.split()) for claim in claims)
    items = "\n".join(f"- {claim}" for claim in normalized if claim)
    return f"\n{GROUNDING_UNSUPPORTED_HEADER}\n{items or '- (non specificate)'}\n"


def _check_grounding(
    context: KnowledgeBaseContext,
    draft: str,
    chunks: DocumentRetrievedChunks,
    *,
    phase: str,
) -> GroundingVerdict:
    started = monotonic()
    if (
        context.grounding_deadline is None
        and context.grounding_timeout_seconds is not None
    ):
        context.grounding_deadline = started + context.grounding_timeout_seconds
    timeout = None
    if context.grounding_deadline is not None:
        timeout = context.grounding_deadline - started
        if timeout <= 0:
            raise TimeoutError("Budget di grounding esaurito")

    context.grounding_checks += 1
    try:
        return context.validation_service.check_grounding(
            draft, chunks, timeout=timeout
        )
    finally:
        elapsed = monotonic() - started
        context.grounding_ms += elapsed * 1000
        logger.debug(
            "check_answer_grounding: phase={} check={} elapsed_s={:.3f} passages={}",
            phase,
            context.grounding_checks,
            elapsed,
            len(chunks),
        )


class CheckAnswerGroundingRequest(BaseModel):
    draft_answer: NonEmptyString = Field(
        description="La bozza di risposta finale da verificare."
    )
    chunk_ids: list[str] | None = Field(
        default=None,
        description="Id dei chunk su cui si basa la bozza. Se omesso (consigliato), "
        "si usano soltanto passaggi valutati come rilevanti, "
        "mai risultati della ricerca ancora non classificati.",
    )


@tool(
    name_or_callable="check_answer_grounding",
    description="""Verifica che la bozza di risposta sia supportata dai chunk recuperati.
                    Chiamalo SEMPRE prima di dare la risposta finale quando hai usato informazioni
                    della knowledge base. La verifica considera anche le pagine che hai letto con
                    `read_page`. Per evitare errori di copiatura degli id, di norma omettili. Se segnala affermazioni non supportate, riscrivi la bozza
                    eliminandole o correggendole (oppure fai un'altra ricerca se mancano informazioni)
                    e verifica di nuovo, al massimo una volta come modello.
                    Il sistema riserva una verifica automatica aggiuntiva
                    per un'eventuale versione ridotta proposta dal giudice.
                    Non effettuare nuove ricerche dopo la prima verifica.
                """,
    args_schema=CheckAnswerGroundingRequest,
)
def check_answer_grounding(
    draft_answer: NonEmptyString,
    runtime: ToolRuntime[KnowledgeBaseContext],
    chunk_ids: list[str] | None = None,
) -> str:
    return verify_draft(draft_answer, runtime.context, chunk_ids=chunk_ids)


def verify_draft(
    draft_answer: str,
    context: KnowledgeBaseContext,
    *,
    chunk_ids: list[str] | None = None,
    evidence: DocumentRetrievedChunks | None = None,
) -> str:
    with context.grounding_lock:
        return _verify_draft(draft_answer, context, chunk_ids, evidence)


def _verify_draft(
    draft_answer: str,
    context: KnowledgeBaseContext,
    chunk_ids: list[str] | None,
    evidence: DocumentRetrievedChunks | None,
) -> str:
    if context.has_verified_answer:
        return (
            "Una risposta è già stata verificata. Non chiamare altri tool: "
            "restituisci la bozza verificata senza modificarla."
        )
    if (
        context.grounding_submissions >= context.max_grounding_submissions
        or context.grounding_checks >= context.max_grounding_checks
    ):
        context.mark_verification_failed("execution_limit_reached")
        return "Limite di bozze/verifiche raggiunto. Concludi senza aggiungere fatti."

    if context.has_pending_grading:
        return (
            "Grounding BLOCCATO: ci sono risultati di ricerca non ancora "
            "valutati. Chiama prima grade_retrieved_chunks con la domanda "
            "autonoma, preferibilmente SENZA chunk_ids: il tool includerà "
            "tutti i nuovi passaggi, anche quelli di una ricerca relaxed. "
            "Questa richiesta NON ha consumato il budget di grounding."
        )

    chunks, invalid_ids = (
        context.resolve_evidence(chunk_ids) if evidence is None else (evidence, [])
    )
    context.mark_verification_failed("missing_evidence")

    if not chunks:
        detail = f" Id non validi: {', '.join(invalid_ids)}." if invalid_ids else ""
        return (
            "Nessun chunk con cui confrontare la bozza: senza evidenza "
            "documentale la risposta non è verificabile." + detail
        )

    context.grounding_submissions += 1
    context.last_grounding_draft = draft_answer
    try:
        verdict = _check_grounding(context, draft_answer, chunks, phase="draft")
    except Exception:
        logger.exception("check_answer_grounding: verifica fallita")
        context.mark_verification_failed("unavailable")
        return (
            "La verifica automatica non è disponibile in questo momento. "
            "Limita la risposta a ciò che compare esplicitamente nei chunk."
        )

    if verdict.grounded:
        context.mark_verified(draft_answer, chunks, verdict.supported_claims)
        message = (
            "Bozza VERIFICATA: ogni affermazione è supportata dai chunk. "
            "Rispondi con questa versione, senza aggiungere affermazioni nuove."
        )
    else:
        reported_claims = list(verdict.unsupported_claims)
        context.last_unsupported_claims = reported_claims.copy()
        context.mark_verification_failed("grounding_failed")

        # Reserve at most one judge-only recovery call, including after the
        # agent's SECOND draft. Never trust the proposed text without a
        # separate positive check. The agent itself submits at most 2 drafts.
        candidate = (verdict.supported_answer or "").strip()
        if (
            candidate
            and candidate != draft_answer
            and context.grounding_checks < context.max_grounding_checks
        ):
            try:
                second = _check_grounding(context, candidate, chunks, phase="recovery")
            except Exception:
                logger.exception(
                    "check_answer_grounding: verifica della risposta parziale fallita"
                )
                context.mark_verification_failed("unavailable")
            else:
                if second.grounded:
                    context.mark_verified(candidate, chunks, second.supported_claims)
                    message = (
                        "Bozza VERIFICATA (ridotta): le affermazioni non supportate "
                        "sono state eliminate. Rispondi ESATTAMENTE con la bozza "
                        "verificata; non aggiungere dettagli."
                    )
                    if reported_claims:
                        message += _unsupported_claims_report(reported_claims)
                    if invalid_ids:
                        message += "\n" + ignored_ids_note(invalid_ids)
                    return message
                context.last_unsupported_claims = list(second.unsupported_claims)
                reported_claims.extend(second.unsupported_claims)
                context.mark_verification_failed("grounding_failed")

        remaining = min(
            context.max_grounding_submissions - context.grounding_submissions,
            context.max_grounding_checks - context.grounding_checks,
        )
        message = (
            "Bozza NON verificata."
            f"{_unsupported_claims_report(reported_claims)}"
            "Non ricercare nuovi documenti. Elimina le affermazioni contestate "
            "e mantieni SOLO quelle esplicitamente supportate."
        )
        if remaining:
            message += (
                " Hai UN SOLO invio di bozza rimasto: prepara una risposta "
                "PARZIALE breve e richiama check_answer_grounding UNA volta."
            )
        else:
            message += (
                " Il budget di verifica è esaurito: non aggiungere "
                "altre affermazioni e non richiamare tool."
            )

    if invalid_ids:
        message += "\n" + ignored_ids_note(invalid_ids)
    return message
