from fastapi import APIRouter, Depends
from ..dependencies.db_engine import get_db_engine
from sqlalchemy import Engine, text

router = APIRouter()


@router.get("", tags=["health"])
def health_check(engine: Engine = Depends(get_db_engine)) -> dict[str, str | int]:
    check_db: int = 0
    with engine.connect() as connection:
        check_db = connection.execute(text("SELECT 'check db ok'")).scalar()
    return {"backend": "check be ok", "check_db": check_db}
