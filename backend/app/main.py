from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .api import conversations, documents, health, retrieval, chat
from .errors import DocumentTooLargeError, InvalidDocumentError

app = FastAPI()


@app.exception_handler(DocumentTooLargeError)
async def document_too_large_handler(request: Request, exc: DocumentTooLargeError):
    return JSONResponse(status_code=413, content={"detail": str(exc)})


@app.exception_handler(InvalidDocumentError)
async def invalid_document_handler(request: Request, exc: InvalidDocumentError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


app.include_router(health.router, prefix="/health")
app.include_router(documents.router, prefix="/documents")
app.include_router(retrieval.router, prefix="/retrieval")
app.include_router(chat.router, prefix="/chat")
app.include_router(conversations.router, prefix="/conversations")
