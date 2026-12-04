from fastapi import Depends
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from ..database.connection import get_engine

__all__ = ["get_engine", "get_session"]


# L'uscita dalla dipendenza chiude la sessione e restituisce la connessione al pool.
def get_session(engine: Engine = Depends(get_engine)):
    with Session(engine) as session:
        yield session
