from __future__ import annotations

import hashlib
import json
import os
from copy import deepcopy
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn


ROOT = Path(__file__).resolve().parents[3]
AUDIT_DIR = ROOT / "docs/tesi/audit/remove-ai-marks-layer-b-2026-11-20-205929"


UPDATES = {
    "docs/tesi/capitolo-01/capitolo-01-rag-fondamenti-applicazioni-implementazione.docx": {
        14: {
            "segments": [
                "Questa notazione definisce ",
                " come procedura di recupero, ",
                " come generatore e ",
                " come risposta generata. Si tratta di uno schema funzionale della pipeline, e non della formulazione probabilistica completa del modello originale proposto da Lewis et al.",
            ],
            "math_count": 3,
        },
        18: "La Figura 1.1 illustra un'architettura modulare con due percorsi che utilizzano una base documentale indicizzata comune. Nel primo, il servizio di ingestione acquisisce i documenti, estrae il testo e lo divide in segmenti. Ogni segmento riceve un identificatore e metadati per risalire alla fonte, come documento e pagina. Nel flusso RAG vettoriale, un modello di embedding converte i segmenti in vettori e l'indice li rende ricercabili. L'archivio dei segmenti e l'indice hanno funzioni diverse e possono essere gestiti dallo stesso servizio [16].",
    },
    "docs/tesi/capitolo-02/capitolo-02-conoscenza-semantica-graphrag.docx": {
        12: "Nella formula, s, p e o rappresentano i tre elementi della tripla; G indica il grafo mentre n corrisponde al numero di triple che lo costituiscono. La sequenza con cui vengono scritte nel file non definisce un ordine di esecuzione.",
        14: "La sintassi Turtle serializza grafi RDF in forma testuale. I prefissi consentono di abbreviare gli IRI; il punto conclude ogni istruzione, mentre il punto e virgola mantiene il soggetto consentendo di variare il predicato. L'abbreviazione a equivale a rdf:type [2]. Nel listato 2.1 vengono serializzate in Turtle le triple dell'esempio.",
        30: "RDF Schema (RDFS) definisce un vocabolario per rappresentare classi e proprietà. La proprietà rdf:type collega una risorsa a una classe; rdfs:subClassOf indica che le istanze di una classe sono anche istanze di un'altra. Per mostrare l'inferenza, prendiamo un modello diverso da quello nel listato 2.1. In questo contesto ProceduraCritica rappresenta una classe. L'enunciato «Aurora è un'istanza di ProceduraCritica» assegna un tipo a un individuo, mentre «ProceduraCritica è una sottoclasse di Procedura» pone in relazione due classi [3]. Utilizzando A e B per le classi e x per un individuo, la conseguenza si può formulare come:",
        37: "La presente tesi utilizza un Knowledge Graph (KG) per rappresentare entità e relazioni attraverso uno schema interpretabile, collegandole alle evidenze. Tale definizione consente modelli differenti da RDF nonché schemi formulati in linguaggi ontologici distinti.",
        67: "Per rappresentare l'espansione, si prenda un insieme di partenza S e si stabilisca N(X) come l'insieme dei nodi adiacenti ai nodi di X secondo le direzioni e le proprietà permesse. Un modello esemplificativo dell'insieme raggiungibile è:",
        86: "Il parametro c non corrisponde al numero di risultati top-k. Nell'esempio originale della tabella 2.3, c viene impostato uguale a 60 e si considerano due liste ordinate: A seguita da B per il vettoriale e B seguita da C per il grafo. I valori vengono calcolati mediante la formula e arrotondati a sei cifre decimali; non rappresentano risultati sperimentali.",
    },
    "docs/tesi/capitolo-03/capitolo-03-agentic-rag-affidabilita-risposte.docx": {
        22: "Il retriever ordina i passaggi candidati. La valutazione strutturata del prototipo identifica quelli pertinenti, registra se il loro insieme copre la domanda e segnala gli aspetti ancora scoperti. I nuovi risultati diventano utilizzabili soltanto dopo questa valutazione; se il controllo fallisce, rimangono in sospeso. Il giudizio di pertinenza stabilisce quali passaggi conservare, mentre quello di copertura può motivare un ulteriore tentativo di ricerca o delimitare il contenuto della bozza.",
    },
    "docs/tesi/capitolo-04/capitolo-04-progettazione-implementazione.docx": {
        1: "All’interno di Agentic RAG Platform, documento e pagina costituiscono il riferimento condiviso per il recupero, il grafo e le citazioni. L’identificatore assegnato a ciascuna pagina in fase di ingestione può successivamente figurare tra le evidenze di una relazione, tra le fonti collegate a una risposta e nella vista del PDF. Seguire tale riferimento consente di ricostruire il percorso attraverso cui il sistema giunge dai documenti alla risposta.",
        31: "La creazione di una proposta avviene in modo asincrono. Gli estratti della raccolta vengono inviati al modello, che produce uno schema strutturato. Tale schema può includere etichette, descrizioni, sinonimi, classi superiori e riferimenti documentali per le definizioni. Il backend controlla l’unicità degli identificatori, l’assenza di cicli nella gerarchia e l’esistenza delle classi dichiarate come dominio e codominio. Quando un termine contiene un’evidenza, il servizio verifica che la pagina appartenga a un documento della stessa raccolta e contenga il testo citato. La proposta viene quindi tradotta in Turtle dal compilatore, che assegna le risorse a uno spazio di nomi della raccolta mantenendo il vocabolario generico.",
        46: "Entro un limite di byte, il recupero a grafo carica gli snapshot compatibili. Collega la query a entità candidate mediante nomi ed etichette oppure, dopo averli verificati nel grafo, usa gli identificatori forniti dal planner. Interroga le relazioni asserite adiacenti e percorre al massimo due passaggi. L’ordinamento considera la distanza dalle entità iniziali e la pertinenza dei predicati. Il recupero può usare menzioni documentate e promuovere un contesto definitorio quando lo richiede il tipo di domanda. In entrambi i casi, il risultato viene ricondotto ai chunk e ai passaggi sorgente; il testo incluso nella risposta rimane verificabile nelle pagine.",
        53: "La verifica della bozza avviene dopo aver valutato i passaggi. Un controllo iniziale stima la pertinenza degli estratti recuperati e identifica quali parti della domanda sono coperte. Un secondo controllo analizza le affermazioni della risposta proposta confrontandole con passaggi numerati. Il contesto di esecuzione tiene traccia delle fonti rese disponibili dagli strumenti e risolve i riferimenti del verificatore usando quel registro. L’attribuzione può quindi collegare ciascuna affermazione a chunk e pagine compresi nel perimetro del turno.",
    },
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def first_run_properties(paragraph):
    for child in paragraph._p:
        if child.tag == qn("w:r"):
            rpr = child.find(qn("w:rPr"))
            return deepcopy(rpr) if rpr is not None else None
    return None


def append_text_run(paragraph, text: str, rpr) -> None:
    run = OxmlElement("w:r")
    if rpr is not None:
        run.append(deepcopy(rpr))
    node = OxmlElement("w:t")
    if text.startswith(" ") or text.endswith(" "):
        node.set(qn("xml:space"), "preserve")
    node.text = text
    run.append(node)
    paragraph._p.append(run)


def replace_plain_paragraph(paragraph, text: str) -> None:
    rpr = first_run_properties(paragraph)
    for child in list(paragraph._p):
        if child.tag != qn("w:pPr"):
            paragraph._p.remove(child)
    append_text_run(paragraph, text, rpr)


def replace_around_math(paragraph, segments: list[str], expected_math: int) -> None:
    rpr = first_run_properties(paragraph)
    math_nodes = [
        deepcopy(child)
        for child in paragraph._p
        if child.tag in {qn("m:oMath"), qn("m:oMathPara")}
    ]
    if len(math_nodes) != expected_math or len(segments) != expected_math + 1:
        raise RuntimeError(
            f"Unexpected math structure: {len(math_nodes)} math nodes, {len(segments)} text segments"
        )
    for child in list(paragraph._p):
        if child.tag != qn("w:pPr"):
            paragraph._p.remove(child)
    for index, segment in enumerate(segments):
        append_text_run(paragraph, segment, rpr)
        if index < len(math_nodes):
            paragraph._p.append(math_nodes[index])


def main() -> None:
    results = []
    for relative, paragraph_updates in UPDATES.items():
        path = ROOT / relative
        before = sha256(path)
        document = Document(path)
        for index, update in paragraph_updates.items():
            paragraph = document.paragraphs[index]
            if isinstance(update, dict):
                replace_around_math(paragraph, update["segments"], update["math_count"])
            else:
                replace_plain_paragraph(paragraph, update)
        temporary = path.with_suffix(".syncing.docx")
        document.save(temporary)
        os.replace(temporary, path)

        verified = Document(path)
        checks = []
        for index, update in paragraph_updates.items():
            paragraph = verified.paragraphs[index]
            if isinstance(update, dict):
                math_count = sum(
                    1
                    for child in paragraph._p
                    if child.tag in {qn("m:oMath"), qn("m:oMathPara")}
                )
                checks.append(
                    {
                        "paragraph_index": index,
                        "math_count": math_count,
                        "math_preserved": math_count == update["math_count"],
                        "text_segments_present": all(
                            segment in paragraph.text for segment in update["segments"]
                        ),
                    }
                )
            else:
                checks.append(
                    {
                        "paragraph_index": index,
                        "matches": paragraph.text == update,
                    }
                )
        if not all(
            check.get("matches", True)
            and check.get("math_preserved", True)
            and check.get("text_segments_present", True)
            for check in checks
        ):
            raise RuntimeError(f"Verification failed for {relative}: {checks}")
        results.append(
            {
                "docx": relative,
                "sha256_before": before,
                "sha256_after": sha256(path),
                "updated_paragraphs": sorted(paragraph_updates),
                "checks": checks,
            }
        )

    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    report_path = AUDIT_DIR / "docx-sync.json"
    report_path.write_text(
        json.dumps({"documents": results}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(report_path)
    print(json.dumps({"documents": results}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
