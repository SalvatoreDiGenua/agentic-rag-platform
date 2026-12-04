# I campi che usano NonEmptyString condividono la stessa normalizzazione degli spazi e
# il rifiuto di testi vuoti.
from typing import Annotated
from pydantic import AfterValidator


def normalize_content(value: str | None) -> str:
    if value is None:
        raise ValueError("string must be defined")

    _value: str = value.strip()
    if _value == "":
        raise ValueError("string must not be empty")
    return _value


NonEmptyString = Annotated[str, AfterValidator(normalize_content)]
