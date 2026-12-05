# La pertinenza dei passaggi e la fedeltà della bozza sono valutate separatamente con
# risposte strutturate.

from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import Runnable

from ..models.document import DocumentRetrievedChunks
from ..models.validation import GroundingVerdict, RelevanceGrade

GRADER_SYSTEM_PROMPT = """Sei un valutatore rigoroso di risultati di ricerca (retrieval) per un sistema RAG.
Ricevi una domanda e dei passaggi numerati [1], [2], ...
Il tuo compito:
1. indicare quali passaggi contengono informazioni utili per rispondere alla domanda
   (un passaggio solo vagamente collegato all'argomento NON è rilevante);
2. stabilire se i passaggi rilevanti, insieme, coprono tutti gli aspetti della domanda;
3. elencare gli aspetti della domanda che restano scoperti.
Valuta solo ciò che è scritto nei passaggi: non usare la tua conoscenza generale."""

GROUNDING_SYSTEM_PROMPT = """Sei un verificatore di fedeltà alle fonti per un sistema RAG.
Ricevi una bozza di risposta e i passaggi da cui dovrebbe derivare.
Controlla ogni affermazione della bozza: è supportata dai passaggi?
Segnala come non supportata ogni affermazione che compare nella bozza ma non si
ricava dai passaggi (informazioni inventate, dettagli aggiunti, conclusioni non
giustificate). Non usare la tua conoscenza generale per "completare" le fonti.
Fai particolare attenzione a:
- data di pubblicazione di un articolo NON implica data di creazione del sistema;
- autori di un articolo NON implica automaticamente che ne siano gli inventori;
- una categoria generica (es. una dozzina di linguaggi) NON autorizza esempi
  specifici se questi non compaiono tra i passaggi forniti;
- un giudizio o una conclusione non deve essere dedotto da testi soltanto affini.
Se la bozza contiene sia fatti supportati sia affermazioni non supportate,
restituisci grounded=false e indica SOLO le affermazioni non supportate;
non rigettare indiscriminatamente tutta la risposta.
In unsupported_claims cita le frasi o le porzioni minime della bozza che
contengono le affermazioni non supportate, mantenendo le parole originali.
Quando grounded=false e rimangono almeno alcune informazioni attendibili,
DEVI proporre supported_answer: una versione ridotta, autonoma e fedele alla richiesta,
senza le affermazioni non supportate, basata ESCLUSIVAMENTE sui passaggi.
Non aggiungere dettagli nuovi. La tua proposta sarà sottoposta a una NUOVA
verifica indipendente, quindi non considerarla già verificata.
Quando grounded=true lascia supported_answer null e compila supported_claims:
per OGNI affermazione fattuale individua i numeri [N] dei passaggi che
la dimostrano direttamente. Non associare testi solo tematicamente simili.
Non riportare passaggi irrilevanti e non citare documenti che non sostengono
l'affermazione. Se non riesci a identificare il supporto di una
affermazione, grounded deve essere false.
Attenzione ai verbi e ai quantificatori: una chiamata open/create che RESTITUISCE
un file descriptor non significa che tutte le chiamate read/write/close
RESTITUISCANO un descriptor; controlla la proposizione completa, non solo
le parole chiave. Distingui sempre le chiamate che restituiscono un valore
dalle chiamate che consumano quel valore.
Considera soltanto i passaggi effettivamente inclusi nella richiesta di verifica."""


# I numeri sono locali alla richiesta e permettono di risalire al testo immutato della
# fonte.
def format_numbered_passages(chunks: DocumentRetrievedChunks) -> str:
    return "\n\n".join(
        f"[{number}] (da: {chunk.document_name})\n{chunk.text}"
        for number, chunk in enumerate(chunks, start=1)
    )


class ValidationService:
    """'LLM-as-judge': usa il modello per validare retrieval e risposta.

    Riceve due Runnable già configurati con output strutturato, così nei test
    si possono sostituire con finti giudici senza chiamare nessun LLM.
    """

    def __init__(
        self,
        relevance_grader: Runnable,
        grounding_checker: Runnable,
    ):
        self.relevance_grader = relevance_grader
        self.grounding_checker = grounding_checker

    @classmethod
    def from_model(
        cls, model: BaseChatModel, *, grounding_model: BaseChatModel | None = None
    ) -> "ValidationService":
        if grounding_model is None:
            grounding_model = model
        return cls(
            relevance_grader=model.with_structured_output(
                RelevanceGrade, method="function_calling"
            ),
            grounding_checker=grounding_model.with_structured_output(
                GroundingVerdict, method="function_calling"
            ),
        )

    def grade_relevance(
        self,
        question: str,
        chunks: DocumentRetrievedChunks,
        *,
        graph_passages: tuple[tuple[int, ...], ...] = (),
    ) -> RelevanceGrade:
        passages = format_numbered_passages(chunks)
        if graph_passages:
            paths = "\n".join(
                " → ".join(f"[{number}]" for number in path) for path in graph_passages
            )
            passages += (
                "\n\nPassaggi associati ai cammini RDF. Verifica che il testo "
                "sostenga ogni premessa prima di usarli insieme.\n" + paths
            )
        grade: RelevanceGrade = self.relevance_grader.invoke(
            [
                ("system", GRADER_SYSTEM_PROMPT),
                (
                    "human",
                    f"Domanda:\n{question}\n\nPassaggi:\n{passages}",
                ),
            ]
        )
        # Il modello potrebbe restituire numeri fuori range o ripetuti: si
        # ripulisce qui, così chi usa il risultato può fidarsi.
        valid_numbers = sorted(
            {n for n in grade.relevant_chunk_numbers if 1 <= n <= len(chunks)}
        )
        return grade.model_copy(update={"relevant_chunk_numbers": valid_numbers})

    def check_grounding(
        self,
        answer: str,
        chunks: DocumentRetrievedChunks,
        *,
        timeout: float | None = None,
    ) -> GroundingVerdict:
        options = {"timeout": timeout} if timeout is not None else {}
        verdict = self.grounding_checker.invoke(
            [
                ("system", GROUNDING_SYSTEM_PROMPT),
                (
                    "human",
                    f"Bozza di risposta:\n{answer}\n\nPassaggi:\n{format_numbered_passages(chunks)}",
                ),
            ],
            **options,
        )
        return GroundingVerdict.model_validate(verdict)
