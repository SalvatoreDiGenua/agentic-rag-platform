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
        "si usano tutti i chunk recuperati e non scartati.",
    )


@tool(
    name_or_callable="check_answer_grounding",
    description="""Verifica che la bozza di risposta sia supportata dai chunk recuperati.
                    Chiamalo SEMPRE prima di dare la risposta finale quando hai usato informazioni
                    della knowledge base. La verifica considera anche le pagine che hai letto con
                    `read_page`. Per evitare errori di copiatura degli id, di norma omettili. Se segnala affermazioni non supportate, riscrivi la bozza
                    eliminandole o correggendole (oppure fai un'altra ricerca se mancano informazioni)
                    e verifica di nuovo, al massimo una volta.
                """,
    args_schema=CheckAnswerGroundingRequest,
)
def check_answer_grounding(
    draft_answer: NonEmptyString,
    runtime: ToolRuntime[KnowledgeBaseContext],
    chunk_ids: list[str] | None = None,
) -> str:
    context = runtime.context
    chunks, invalid_ids = context.resolve_evidence(chunk_ids)

    context.mark_verification_failed("missing_evidence")

    if not chunks:
        detail = f" Id non validi: {', '.join(invalid_ids)}." if invalid_ids else ""
        return (
            "Nessun chunk con cui confrontare la bozza: senza evidenza "
            "documentale la risposta non è verificabile." + detail
        )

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
        context.mark_verified(draft_answer, chunks)
        message = (
            "Bozza VERIFICATA: ogni affermazione è supportata dai chunk. "
            "Rispondi con questa versione, senza aggiungere affermazioni nuove."
        )
    else:
        context.mark_verification_failed("failed")
        claims = "\n".join(f"- {claim}" for claim in verdict.unsupported_claims) or "- (non specificate)"
        message = (
            "Bozza NON verificata. Affermazioni non supportate dai chunk:\n"
            f"{claims}\n"
            "Non scartare le informazioni gia supportate: prepara una risposta "
            "PARZIALE con i soli fatti dimostrabili dai passaggi, eliminando "
            "ogni affermazione sopra elencata. Chiama di nuovo "
            "check_answer_grounding con la nuova bozza, poi usa esattamente "
            "il testo verificato come risposta finale. Se la domanda e ampia, "
            "preferisci una risposta breve ma fondata, non un rifiuto generico."
        )

    if invalid_ids:
        message += "\n" + ignored_ids_note(invalid_ids)
    return message
