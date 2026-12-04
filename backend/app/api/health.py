# La sonda controlla anche la raggiungibilità del database con una query che non dipende
# dalle tabelle applicative.
from fastapi import APIRouter, Depends
from ..dependencies.database import get_engine
from sqlalchemy import Engine, text

router = APIRouter()


@router.get("", tags=["health"])
def health_check(engine: Engine = Depends(get_engine)) -> dict[str, str | int]:
    check_engine: int = 0
    with engine.connect() as connection:
        check_engine = connection.execute(text("SELECT 'check db ok'")).scalar()
    return {"backend": "check be ok", "check_db": check_engine}
