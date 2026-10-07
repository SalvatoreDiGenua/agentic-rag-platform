from functools import lru_cache
from fastapi import Depends
from sqlalchemy import create_engine, Engine
from ..config import Settings
from .config import get_settings
from sqlalchemy.orm import Session


@lru_cache
def get_engine() -> Engine:
    settings: Settings = get_settings()
    url: str = _get_database_url(settings)
    engine: Engine = create_engine(url)
    return engine


def get_session(
    engine: Engine = Depends(get_engine),
):
    with Session(engine) as session:
        yield session


def _get_database_url(settings: Settings) -> str:
    return (
        f"postgresql+psycopg://"
        f"{settings.postgres_user}:"
        f"{settings.postgres_password.get_secret_value()}@"
        f"{settings.postgres_host}:"
        f"{settings.postgres_port}/"
        f"{settings.postgres_db}"
    )
