from langchain.tools import tool, ToolRuntime
from loguru import logger
from pydantic import BaseModel, Field
from ...models.types import NonEmptyString
from ..context import KnowledgeBaseContext, ignored_ids_note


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
    context = runtime.context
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
        return (
            "Limite di bozze/verifiche raggiunto. Non è possibile approvare "
            "una risposta non verificata. Concludi senza aggiungere fatti."
        )

    if context.has_pending_grading:
        return (
            "Grounding BLOCCATO: ci sono risultati di ricerca non ancora "
            "valutati. Chiama prima grade_retrieved_chunks con la domanda "
            "autonoma, preferibilmente SENZA chunk_ids: il tool includerà "
            "tutti i nuovi passaggi, anche quelli di una ricerca relaxed. "
            "Questa richiesta NON ha consumato il budget di grounding."
        )

    chunks, invalid_ids = context.resolve_evidence(chunk_ids)
    context.mark_verification_failed("missing_evidence")

    if not chunks:
        detail = f" Id non validi: {', '.join(invalid_ids)}." if invalid_ids else ""
        return (
            "Nessun chunk con cui confrontare la bozza: senza evidenza "
            "documentale la risposta non è verificabile." + detail
        )

    context.grounding_submissions += 1
    context.grounding_checks += 1
    try:
        verdict = context.validation_service.check_grounding(draft_answer, chunks)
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
        context.last_failed_draft = draft_answer
        context.last_unsupported_claims = list(verdict.unsupported_claims)
        context.mark_verification_failed("grounding_failed")

        # Reserve at most one judge-only recovery call, including after the
        # agent's SECOND draft. Never trust the proposed text without a
        # separate positive check. The agent itself submits at most 2 drafts.
        candidate = (verdict.supported_answer or "").strip()
        if candidate and candidate != draft_answer and context.grounding_checks < context.max_grounding_checks:
            context.grounding_checks += 1
            try:
                second = context.validation_service.check_grounding(candidate, chunks)
            except Exception:
                logger.exception("check_answer_grounding: verifica della risposta parziale fallita")
                context.mark_verification_failed("unavailable")
            else:
                if second.grounded:
                    context.mark_verified(candidate, chunks, second.supported_claims)
                    message = (
                        "Bozza VERIFICATA (ridotta): le affermazioni non supportate "
                        "sono state eliminate. Rispondi ESATTAMENTE con la bozza "
                        "verificata; non aggiungere dettagli."
                    )
                    if invalid_ids:
                        message += "\n" + ignored_ids_note(invalid_ids)
                    return message
                context.last_failed_draft = candidate
                context.last_unsupported_claims = list(second.unsupported_claims)
                context.mark_verification_failed("grounding_failed")

        claims = "\n".join(f"- {claim}" for claim in context.last_unsupported_claims) or "- (non specificate)"
        remaining = min(
            context.max_grounding_submissions - context.grounding_submissions,
            context.max_grounding_checks - context.grounding_checks,
        )
        message = (
            "Bozza NON verificata. Affermazioni non supportate dai chunk:\n"
            f"{claims}\n"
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
