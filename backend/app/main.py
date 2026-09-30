from fastapi import FastAPI
from .api import documents, health

app = FastAPI()

app.include_router(health.router, prefix="/health")
app.include_router(documents.router, prefix="/documents")
