from langchain.tools import tool, ToolRuntime
from loguru import logger
from pydantic import BaseModel, Field

from ...models.types import NonEmptyString
from ..context import KnowledgeBaseContext


class CheckAnswerGroundingRequest(BaseModel):
    draft_answer: NonEmptyString = Field(
        description="La bozza di risposta finale da verificare."
    )
    chunk_ids: list[str] | None = Field(
        default=None,
        description="Id dei chunk su cui si basa la bozza. Se omesso, si usano "
        "tutti i chunk recuperati e non scartati.",
    )


@tool(
    name_or_callable="check_answer_grounding",
    description="""Verifica che la bozza di risposta sia supportata dai chunk recuperati.
                    Chiamalo SEMPRE prima di dare la risposta finale quando hai usato informazioni
                    della knowledge base. Se segnala affermazioni non supportate, riscrivi la bozza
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
    chunks, invalid_ids = context.resolve(chunk_ids)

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
        return (
            "La verifica automatica non è disponibile in questo momento. "
            "Limita la risposta a ciò che compare esplicitamente nei chunk."
        )

    if verdict.grounded:
        return "Bozza VERIFICATA: ogni affermazione è supportata dai chunk. Puoi rispondere."

    claims = "\n".join(f"- {claim}" for claim in verdict.unsupported_claims) or "- (non specificate)"
    return (
        "Bozza NON verificata. Affermazioni non supportate dai chunk:\n"
        f"{claims}\n"
        "Riscrivi la risposta rimuovendo o correggendo queste affermazioni."
    )
