import asyncio
import os
from contextlib import asynccontextmanager
from threading import Event

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .api import (
    agent_settings,
    auth,
    chat,
    collections,
    conversations,
    documents,
    health,
    ingestion,
    knowledge_graph,
    retrieval,
)
from .dependencies.auth import require_user
from .dependencies.database import get_engine
from .errors import DocumentTooLargeError, InvalidDocumentError
from .services.collection_jobs import CollectionJobRunner
from .services.ingestion import IngestionJobRunner

load_dotenv()


@asynccontextmanager
async def lifespan(app: FastAPI):
    stop = Event()
    engine = get_engine()
    workers = [
        asyncio.create_task(CollectionJobRunner(engine, stop_event=stop).run()),
        asyncio.create_task(IngestionJobRunner(engine).run(stop_event=stop)),
    ]
    try:
        yield
    finally:
        stop.set()
        _, pending = await asyncio.wait(workers, timeout=5)
        for worker in pending:
            worker.cancel()
        await asyncio.gather(*workers, return_exceptions=True)


app = FastAPI(lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in os.getenv(
            "CORS_ORIGINS", "http://localhost:4200,http://localhost:5200"
        ).split(",")
        if origin.strip()
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Accept"],
)


@app.exception_handler(DocumentTooLargeError)
async def document_too_large_handler(request: Request, exc: DocumentTooLargeError):
    return JSONResponse(status_code=413, content={"detail": str(exc)})


@app.exception_handler(InvalidDocumentError)
async def invalid_document_handler(request: Request, exc: InvalidDocumentError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


app.include_router(health.router, prefix="/health")
app.include_router(ingestion.router, dependencies=[Depends(require_user)])
app.include_router(
    collections.router, prefix="/collections", dependencies=[Depends(require_user)]
)
app.include_router(auth.router, prefix="/auth")
app.include_router(agent_settings.router, prefix="/agent-settings")
app.include_router(
    documents.router, prefix="/documents", dependencies=[Depends(require_user)]
)
app.include_router(
    retrieval.router, prefix="/retrieval", dependencies=[Depends(require_user)]
)
app.include_router(
    knowledge_graph.router,
    prefix="/knowledge-graph",
    dependencies=[Depends(require_user)],
)
app.include_router(chat.router, prefix="/chat", dependencies=[Depends(require_user)])
app.include_router(
    conversations.router, prefix="/conversations", dependencies=[Depends(require_user)]
)
