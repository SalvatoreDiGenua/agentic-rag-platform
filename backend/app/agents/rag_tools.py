# Il catalogo registra gli strumenti di LangChain. LangGraph riutilizza il limite di
# lettura delle pagine.

from .tools.check_answer_grounding import check_answer_grounding
from .tools.grade_retrieved_chunks import grade_retrieved_chunks
from .tools.list_documents import list_documents
from .tools.read_page import read_page
from .tools.search_knowledge_base import search_knowledge_base

CONVERSATION_TOOLS = (
    list_documents,
    search_knowledge_base,
    grade_retrieved_chunks,
    read_page,
    check_answer_grounding,
)

TOOL_RUN_LIMITS = {
    "search_knowledge_base": 3,
    "grade_retrieved_chunks": 4,
    "read_page": 3,
    "list_documents": 1,
}
