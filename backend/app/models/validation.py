# La valutazione dei passaggi misura la copertura della domanda. La verifica associa le
# affermazioni alle evidenze numerate.
from pydantic import BaseModel, Field


class SupportedClaim(BaseModel):
    """An answer claim with 1-based supporting passage numbers from the judge."""

    claim: str = Field(description="Single factual claim from the verified answer.")
    evidence_numbers: list[int] = Field(
        default_factory=list,
        description="1-based indexes of passages directly supporting this claim. "
        "Never cite loosely related or contradicting passages.",
    )


class RelevanceGrade(BaseModel):
    """Esito del 'giudice' sui passaggi recuperati (output strutturato dell'LLM)."""

    relevant_chunk_numbers: list[int] = Field(
        description="Numeri [N] dei passaggi che contengono informazioni utili "
        "a rispondere alla domanda."
    )
    covers_question: bool = Field(
        description="True solo se i passaggi rilevanti, insieme, bastano a "
        "rispondere a TUTTI gli aspetti della domanda."
    )
    missing_aspects: list[str] = Field(
        default_factory=list,
        description="Aspetti della domanda NON coperti dai passaggi. "
        "Lista vuota se la copertura è completa.",
    )


class GroundingVerdict(BaseModel):
    """Esito della verifica 'la risposta è supportata dai passaggi?'."""

    grounded: bool = Field(
        description="True solo se OGNI affermazione della risposta è "
        "supportata dai passaggi forniti."
    )
    unsupported_claims: list[str] = Field(
        default_factory=list,
        description="Affermazioni della risposta non supportate dai passaggi.",
    )
    supported_claims: list[SupportedClaim] = Field(
        default_factory=list,
        description="When grounded=true, map EACH factual claim to the exact "
        "1-based passages that support it. Do not return irrelevant passages. "
        "If an assertion cannot be mapped, set grounded=false.",
    )
    supported_answer: str | None = Field(
        default=None,
        description=(
            "Quando grounded=false e il testo contiene almeno un fatto "
            "documentato, proponi SEMPRE una risposta PARZIALE autonoma "
            "e breve, composta solo da affermazioni supportate dai passaggi. "
            "Se non c'è alcun fatto documentato, restituisci null. "
            "La proposta non è approvata finché non supera un nuovo controllo."
        ),
    )
