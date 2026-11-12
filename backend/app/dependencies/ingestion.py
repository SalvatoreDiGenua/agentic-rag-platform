"""Acceptance/status dependencies deliberately exclude parser and embedding services."""

from fastapi import Depends
from sqlalchemy import Engine

from ..config import Settings
from ..repositories.ingestion import IngestionRepository
from .config import get_settings
from .database import get_engine


def get_ingestion_repository(
    engine: Engine = Depends(get_engine), settings: Settings = Depends(get_settings)
) -> IngestionRepository:
    return IngestionRepository(engine, settings=settings)
