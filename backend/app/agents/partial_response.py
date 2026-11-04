from .context import KnowledgeBaseContext


def best_effort_document_response(
    context: KnowledgeBaseContext, final_answer: str = ""
) -> str:
    draft = final_answer if final_answer.strip() else context.last_grounding_draft
    if draft and not context.has_pending_grading:
        evidence, _ = context.resolve_evidence(None)
        if evidence:
            return draft
    return partial_document_response(context)


def partial_document_response(context: KnowledgeBaseContext) -> str:
    """Return source excerpts when there is no usable draft."""
    evidence, _ = context.resolve_evidence(None)
    if not evidence:
        return (
            "## Informazioni disponibili\n\n"
            "Non ho trovato passaggi sufficienti per rispondere alla domanda. "
            "Puoi indicare un documento o un argomento più specifico."
        )
    sections = [
        "## Informazioni dai documenti",
        "> **Risposta parziale:** la verifica automatica non è stata completata "
        "con esito positivo. Di seguito trovi estratti delle fonti recuperate, "
        "che non costituiscono una panoramica esaustiva dei documenti.",
    ]
    for chunk in evidence[:5]:
        # Quote source content as data, including multiline Markdown.
        title = chunk.document_name.replace("\n", " ").replace("\r", " ")
        excerpt = chunk.text.strip()[:1000]
        sections.append(f"### {title}\n\n" + "\n".join(
            f"> {line}" for line in excerpt.splitlines()
        ))
    return "\n\n".join(sections)
