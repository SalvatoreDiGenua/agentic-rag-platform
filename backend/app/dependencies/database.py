from functools import lru_cache

from fastapi import Depends
from sqlalchemy import Engine, URL, create_engine
from sqlalchemy.orm import Session

from ..config import Settings
from .config import get_settings


@lru_cache
def get_engine() -> Engine:
    settings: Settings = get_settings()
    return create_engine(
        _get_database_url(settings),
        pool_pre_ping=True,
        connect_args={"connect_timeout": 10},
    )


def get_session(engine: Engine = Depends(get_engine)):
    with Session(engine) as session:
        yield session


def _get_database_url(settings: Settings) -> URL:
    """Build a safe DSN, even when credentials contain @, /, # or :."""
    return URL.create(
        drivername="postgresql+psycopg",
        username=settings.postgres_user,
        password=settings.postgres_password.get_secret_value(),
        host=settings.postgres_host,
        port=settings.postgres_port,
        database=settings.postgres_db,
    )
