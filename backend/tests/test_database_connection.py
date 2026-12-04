# La password con caratteri riservati riproduce il caso in cui una stringa di
# connessione assemblata a mano altererebbe le credenziali.

"""Database connection URL must preserve passwords with special characters."""

from types import SimpleNamespace

from pydantic import SecretStr
from sqlalchemy.engine import URL

from app.database.connection import database_url


def test_url_uses_container_db_hostname_and_port():
    settings = SimpleNamespace(
        postgres_host="db",
        postgres_port=5432,
        postgres_user="agentic_rag",
        postgres_password=SecretStr("simple-password"),
        postgres_db="agentic_rag",
    )
    url = database_url(settings)

    assert isinstance(url, URL)
    assert url.drivername == "postgresql+psycopg"
    assert url.host == "db"
    assert url.port == 5432
    assert url.database == "agentic_rag"


def test_url_preserves_special_characters_in_password():
    password = "a@b:/?#\\quoted"
    settings = SimpleNamespace(
        postgres_host="db",
        postgres_port=5432,
        postgres_user="demo",
        postgres_password=SecretStr(password),
        postgres_db="demo",
    )
    url = database_url(settings)

    assert url.password == password
    assert url.username == "demo"
    # String conversion masks the password instead of logging secrets.
    assert password not in str(url)
