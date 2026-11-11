from unittest.mock import Mock
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableLambda

from app.agents.langgraph_rag import build_langgraph_conversation_agent
from app.models.document import DocumentSourceSpan
from app.models.retrieval import RetrievalMode
from app.models.validation import GroundingVerdict, RelevanceGrade, SupportedClaim
from app.services.retrieval import RetrievalOutcome, RetrievalService
from app.services.validation import ValidationService
from tests.helpers import (
    FakeRetrievalService,
    ScriptedChatModel,
    make_chunk,
    make_context,
    make_validation_service,
    page_details,
    question_route_message,
    summary,
    tool_call_message,
)


@pytest.mark.parametrize("mode", [RetrievalMode.VECTOR, RetrievalMode.GRAPH])
def test_document_answer_uses_one_draft_and_two_judgments_with_only_accepted_evidence(
    mode,
):
    question = "Qual è il preavviso?"
    answer = "Il preavviso è di trenta giorni."
    relevant = make_chunk(answer)
    rejected = make_chunk("Il menu della mensa è disponibile online.")
    retrieval = FakeRetrievalService([relevant, rejected])
    grades, checks = [], []

    def grade(messages):
        grades.append(messages[-1][1])
        return RelevanceGrade(relevant_chunk_numbers=[1], covers_question=True)

    def check(messages):
        checks.append(messages[-1][1])
        return GroundingVerdict(
            grounded=True,
            supported_claims=[SupportedClaim(claim=answer, evidence_numbers=[1])],
        )

    context = make_context(
        retrieval, ValidationService(RunnableLambda(grade), RunnableLambda(check))
    )
    context.retrieval_mode = mode
    retrieval.retrieve_mode = Mock(
        return_value=RetrievalOutcome([relevant, rejected], mode)
    )
    model = ScriptedChatModel(
        responses=[question_route_message(), AIMessage(content=answer)]
    )
    graph = build_langgraph_conversation_agent(model)

    result = graph.invoke({"messages": [HumanMessage(question)]}, context=context)

    assert len(model.seen_calls) == 2
    assert len(grades) == len(checks) == 1
    if mode == RetrievalMode.VECTOR:
        assert retrieval.calls[0]["query"] == question
    else:
        assert retrieval.retrieve_mode.call_args.kwargs["mode"] == RetrievalMode.GRAPH
        assert not retrieval.calls
    assert rejected.text in grades[0]
    assert rejected.text not in model.seen_calls[-1][-1].text
    assert rejected.text not in checks[0]
    assert answer in model.seen_calls[-1][-1].text and answer in checks[0]
    assert result["messages"][-1].text == context.verified_draft == answer
    assert not any(isinstance(message, ToolMessage) for message in result["messages"])
    assert context.verified_retrieved_chunks() == [relevant]
    assert [step.name for step in result["tool_activity"]] == [
        "search_knowledge_base",
        "grade_retrieved_chunks",
        "check_answer_grounding",
    ]


@pytest.mark.parametrize(
    ("question", "heading", "english"),
    [
        ("Quali PDF hai a disposizione?", "Documenti nella knowledge base:", False),
        ("Could you show me your files?", "Documents in the knowledge base:", True),
    ],
)
def test_catalog_is_rendered_after_only_the_routing_call(question, heading, english):
    retrieval = FakeRetrievalService(documents=[summary("contratto.pdf", 2)])
    model = ScriptedChatModel(
        responses=[question_route_message("catalog", catalog_in_english=english)]
    )
    context = make_context(retrieval)
    graph = build_langgraph_conversation_agent(model)

    result = graph.invoke({"messages": [HumanMessage(question)]}, context=context)

    assert len(model.seen_calls) == 1
    assert not retrieval.calls
    assert result["messages"][-1].text.startswith(heading)
    assert "contratto.pdf" in result["messages"][-1].text
    assert [step.name for step in result["tool_activity"]] == ["list_documents"]
    assert context.verification_status == "not_required"


def test_partial_coverage_triggers_one_targeted_search_before_grounding():
    question = "Quali sono il preavviso e le penali?"
    missing = "importo della penale per recesso"
    retrieval = FakeRetrievalService(
        [
            make_chunk("Il preavviso è di trenta giorni.", 0.9),
            make_chunk("La penale è pari al dieci per cento.", 0.4),
        ]
    )
    validation = make_validation_service(
        grade=RelevanceGrade(
            relevant_chunk_numbers=[1], covers_question=False, missing_aspects=[missing]
        )
    )
    context = make_context(retrieval, validation)
    model = ScriptedChatModel(
        responses=[
            question_route_message(),
            AIMessage(content="Il preavviso è di trenta giorni."),
        ]
    )
    graph = build_langgraph_conversation_agent(model)

    result = graph.invoke({"messages": [HumanMessage(question)]}, context=context)

    assert [call["score_threshold"] for call in retrieval.calls] == [0.5, 0.3]
    assert missing in retrieval.calls[1]["query"]
    assert len(model.seen_calls) == 2
    assert context.grounding_checks == 1
    assert context.verification_status == "partial_verified"
    assert [step.name for step in result["tool_activity"]] == [
        "search_knowledge_base",
        "grade_retrieved_chunks",
        "search_knowledge_base",
        "grade_retrieved_chunks",
        "check_answer_grounding",
    ]


def test_empty_retrieval_stops_without_draft_or_grounding():
    retrieval = FakeRetrievalService()
    context = make_context(retrieval)
    model = ScriptedChatModel(responses=[question_route_message()])
    graph = build_langgraph_conversation_agent(model)

    result = graph.invoke(
        {"messages": [HumanMessage("Qual è la sede legale?")]}, context=context
    )

    assert len(retrieval.calls) == 2
    assert len(model.seen_calls) == 1
    assert context.grounding_checks == 0
    assert context.verification_status == "insufficient_evidence"
    assert "passaggi sufficienti" in result["messages"][-1].text


def test_second_search_without_new_passages_does_not_repeat_relevance_judgment():
    answer = "Il preavviso è di trenta giorni."
    retrieval = FakeRetrievalService([make_chunk(answer)])
    validation = make_validation_service(
        grade=RelevanceGrade(relevant_chunk_numbers=[1], covers_question=False)
    )
    context = make_context(retrieval, validation)
    graph = build_langgraph_conversation_agent(
        ScriptedChatModel(responses=[question_route_message(), AIMessage(answer)])
    )

    result = graph.invoke(
        {"messages": [HumanMessage("Quali sono il preavviso e le penali?")]},
        context=context,
    )

    assert len(retrieval.calls) == 2
    assert [step.name for step in result["tool_activity"]].count(
        "grade_retrieved_chunks"
    ) == 1
    assert context.verification_status == "partial_verified"


def test_explicit_general_question_bypasses_document_search():
    retrieval = FakeRetrievalService()
    context = make_context(retrieval)
    model = ScriptedChatModel(
        responses=[
            question_route_message("direct", direct_reason="explicit_general"),
            AIMessage("Fa quattro."),
        ]
    )
    graph = build_langgraph_conversation_agent(model)

    result = graph.invoke(
        {"messages": [HumanMessage("Domanda generale: quanto fa due più due?")]},
        context=context,
    )

    assert not retrieval.calls
    assert result["messages"][-1].text == "Fa quattro."
    assert context.verification_status == "not_required"


def test_contextual_followup_is_rewritten_once_for_retrieval():
    query = "Qual è il preavviso per i contratti a termine?"
    answer = "Il preavviso è di dieci giorni."
    retrieval = FakeRetrievalService([make_chunk(answer)])
    model = ScriptedChatModel(
        responses=[
            question_route_message(standalone_question=query),
            AIMessage(answer),
        ]
    )
    graph = build_langgraph_conversation_agent(model)

    graph.invoke(
        {
            "messages": [
                HumanMessage(
                    "Qual è il preavviso per i contratti a tempo indeterminato?"
                ),
                AIMessage("Trenta giorni."),
                HumanMessage("E per quelli a termine?"),
            ]
        },
        context=make_context(retrieval),
    )

    assert retrieval.calls[0]["query"] == query
    assert len(model.seen_calls) == 2
    assert query in model.seen_calls[-1][-1].text
    assert "E per quelli a termine?" in model.seen_calls[-1][-1].text
    assert "tempo indeterminato" not in model.seen_calls[-1][-1].text


def test_retry_recovers_the_previous_question_without_an_assistant_reply():
    question = "Parlami del documento CREAZIONE D'IMPRESA"
    answer = "Il documento descrive come avviare un’impresa."
    retrieval = FakeRetrievalService(
        [make_chunk(answer, document_name="CREAZIONE D'IMPRESA.pdf")]
    )
    model = ScriptedChatModel(
        responses=[
            question_route_message(standalone_question=question),
            AIMessage(answer),
        ]
    )

    result = build_langgraph_conversation_agent(model).invoke(
        {"messages": [HumanMessage(question), HumanMessage("riprova")]},
        context=make_context(retrieval),
    )

    assert retrieval.calls[0]["query"] == question
    assert [message.text for message in model.seen_calls[0][1:]] == [
        question,
        "riprova",
    ]
    assert len(model.seen_calls) == 2
    assert result["messages"][-1].text == answer


@pytest.mark.parametrize(
    "invalid_route",
    [AIMessage(""), question_route_message("unknown")],
)
def test_missing_or_invalid_route_falls_back_to_document_search(invalid_route):
    question = "Qual è il preavviso?"
    answer = "Il preavviso è di trenta giorni."
    retrieval = FakeRetrievalService([make_chunk(answer)])
    context = make_context(retrieval)
    model = ScriptedChatModel(responses=[invalid_route, AIMessage(answer)])

    result = build_langgraph_conversation_agent(model).invoke(
        {"messages": [HumanMessage(question)]}, context=context
    )

    assert [call["query"] for call in retrieval.calls] == [question]
    assert result["messages"][-1].text == answer
    assert context.verification_status == "verified"


@pytest.mark.parametrize("direct_reason", [None, "general"])
def test_ai_act_explanation_cannot_bypass_retrieval_with_an_unqualified_direct_route(
    direct_reason,
):
    question = "spiegami cosa vuole risolvere la normativa EU AI Act"
    answer = "La normativa tutela la sicurezza e i diritti fondamentali."
    chunk = make_chunk(answer)
    retrieval = FakeRetrievalService([chunk])
    context = make_context(
        retrieval,
        make_validation_service(
            verdict=GroundingVerdict(
                grounded=True,
                supported_claims=[SupportedClaim(claim=answer, evidence_numbers=[1])],
            )
        ),
    )
    context.collection_id = uuid4()
    route = {"intent": "direct"}
    if direct_reason is not None:
        route["direct_reason"] = direct_reason
    model = ScriptedChatModel(
        responses=[
            tool_call_message("QuestionRoute", route, "route"),
            AIMessage(answer),
        ]
    )

    result = build_langgraph_conversation_agent(model).invoke(
        {"messages": [HumanMessage(question)]},
        context=context,
    )

    assert retrieval.calls[0]["query"] == question
    assert context.verification_status == "verified"
    assert context.verified_retrieved_chunks() == [chunk]
    assert [step.name for step in result["tool_activity"]] == [
        "search_knowledge_base",
        "grade_retrieved_chunks",
        "check_answer_grounding",
    ]


@pytest.mark.parametrize(
    "question,reason,answer",
    [
        ("Ciao!", "social", "Ciao, come posso aiutarti?"),
        ("Spiegami quell'articolo", "clarification", "A quale articolo ti riferisci?"),
    ],
)
def test_service_messages_keep_a_qualified_direct_route(question, reason, answer):
    retrieval = FakeRetrievalService()
    context = make_context(retrieval)
    model = ScriptedChatModel(
        responses=[
            question_route_message("direct", direct_reason=reason),
            AIMessage(answer),
        ]
    )
    result = build_langgraph_conversation_agent(model).invoke(
        {"messages": [HumanMessage(question)]},
        context=context,
    )
    assert not retrieval.calls
    assert context.verification_status == "not_required"
    assert result["messages"][-1].text == answer


def test_truncated_relevant_chunks_on_the_same_page_trigger_one_read():
    page_id = uuid4()
    page_text = "La tabella stabilisce che il preavviso è di trenta giorni."
    retrieval = FakeRetrievalService(
        [
            make_chunk(
                "Il periodo di preavviso è stabilito dalla tabella", page_id=page_id
            ),
            make_chunk("I termini decorrono dalla data di notifica e", page_id=page_id),
            make_chunk("Il menu della mensa cambia ogni settimana"),
        ],
        pages={page_id: page_details(page_id, page_text)},
    )
    validation = make_validation_service(
        grade=RelevanceGrade(relevant_chunk_numbers=[1, 2], covers_question=True)
    )
    context = make_context(retrieval, validation)
    model = ScriptedChatModel(
        responses=[
            question_route_message(),
            AIMessage("Il preavviso è di trenta giorni."),
        ]
    )
    graph = build_langgraph_conversation_agent(model)

    result = graph.invoke(
        {"messages": [HumanMessage("Qual è il preavviso?")]}, context=context
    )

    reads = [step for step in result["tool_activity"] if step.name == "read_page"]
    assert len(reads) == 1 and str(page_id) in reads[0].arguments
    assert page_text in model.seen_calls[-1][-1].text
    assert context.verification_status == "verified"


def test_graph_grades_parent_context_and_keeps_its_page_spans():
    parent_id = uuid4()
    first_page, second_page = uuid4(), uuid4()
    before = "Gli output vengono concatenati"
    after = "e poi proiettati"
    complete = f"{before} {after}"
    first = make_chunk("Ogni testa calcola l’attenzione.").model_copy(
        update={"parent_id": parent_id}
    )
    second = make_chunk("Le teste lavorano in parallelo.").model_copy(
        update={"parent_id": parent_id}
    )
    parent = make_chunk(complete, score=0.0, page_id=first_page).model_copy(
        update={
            "chunk_id": parent_id,
            "source_spans": [
                DocumentSourceSpan(
                    page_id=page_id,
                    page_number=page_number,
                    start_offset=0,
                    end_offset=len(text),
                    text=text,
                )
                for page_id, page_number, text in (
                    (first_page, 4, before),
                    (second_page, 5, after),
                )
            ],
        }
    )
    repository = Mock()
    repository.search.return_value = [second, first]
    repository.get_parent_chunks.return_value = {parent_id: parent}
    retrieval = RetrievalService(Mock(), repository)
    grades = []

    def grade(messages):
        grades.append(messages[-1][1])
        return RelevanceGrade(relevant_chunk_numbers=[1], covers_question=True)

    validation = make_validation_service(
        verdict=GroundingVerdict(
            grounded=True,
            supported_claims=[SupportedClaim(claim=complete, evidence_numbers=[1])],
        )
    )
    validation.relevance_grader = RunnableLambda(grade)
    context = make_context(retrieval, validation)
    model = ScriptedChatModel(
        responses=[question_route_message(), AIMessage(complete + ".")]
    )

    result = build_langgraph_conversation_agent(model).invoke(
        {"messages": [HumanMessage("Come vengono combinati gli output delle teste?")]},
        context=context,
    )

    assert complete in grades[0]
    assert complete in model.seen_calls[-1][-1].text
    assert context.verified_retrieved_chunks() == [parent]
    assert [step.name for step in result["tool_activity"]] == [
        "search_knowledge_base",
        "grade_retrieved_chunks",
        "check_answer_grounding",
    ]


def test_rejected_draft_is_revised_within_the_grounding_budget():
    chunk = make_chunk("Il contratto prevede un preavviso di trenta giorni.")
    retrieval = FakeRetrievalService([chunk])
    validation = make_validation_service(
        verdict=GroundingVerdict(
            grounded=False,
            unsupported_claims=["La penale si applica sempre."],
            supported_answer="Bozza proposta dal giudice.",
        )
    )
    context = make_context(retrieval, validation)
    model = ScriptedChatModel(
        responses=[
            question_route_message(),
            AIMessage(
                "Il preavviso è di trenta giorni e si applica sempre una penale."
            ),
            AIMessage("Il preavviso è di trenta giorni e potrebbe esserci una penale."),
        ]
    )
    graph = build_langgraph_conversation_agent(model)

    result = graph.invoke(
        {"messages": [HumanMessage("Qual è il preavviso?")]}, context=context
    )

    assert len(retrieval.calls) == 1
    assert len(model.seen_calls) == 3
    assert context.grounding_checks == 3
    assert context.verification_status == "grounding_failed"
    assert context.verified_draft is None
    assert result["messages"][-1].text != "Bozza proposta dal giudice."
