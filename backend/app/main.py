from fastapi import FastAPI
from .api import documents, health, retrieval, chat

app = FastAPI()

app.include_router(health.router, prefix="/health")
app.include_router(documents.router, prefix="/documents")
app.include_router(retrieval.router, prefix="/retrieval")
app.include_router(chat.router, prefix="/chat")
