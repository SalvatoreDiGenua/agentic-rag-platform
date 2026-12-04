from functools import lru_cache

from sqlalchemy import URL, Engine, create_engine

from ..config import Settings, get_settings


def database_url(settings: Settings) -> URL:
    """Build a safe DSN, even when credentials contain @, /, # or :."""
    return URL.create(
        drivername="postgresql+psycopg",
        username=settings.postgres_user,
        password=settings.postgres_password.get_secret_value(),
        host=settings.postgres_host,
        port=settings.postgres_port,
        database=settings.postgres_db,
    )


# Il motore mantiene un pool condiviso. Il controllo prima del riuso scarta le
# connessioni interrotte.
@lru_cache
def get_engine() -> Engine:
    return create_engine(
        database_url(get_settings()),
        pool_pre_ping=True,
        connect_args={"connect_timeout": 10},
    )
