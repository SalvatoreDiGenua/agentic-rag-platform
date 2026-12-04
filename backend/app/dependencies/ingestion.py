"""Acceptance/status dependencies deliberately exclude parser and embedding services."""

from fastapi import Depends
from sqlalchemy import Engine

from ..config import Settings, get_settings
from ..repositories.ingestion import IngestionRepository
from .database import get_engine


# Accettazione e consultazione dei job richiedono il database, senza caricare i modelli
# usati dal worker.
def get_ingestion_repository(
    engine: Engine = Depends(get_engine), settings: Settings = Depends(get_settings)
) -> IngestionRepository:
    return IngestionRepository(engine, settings=settings)
