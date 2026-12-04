from sqlalchemy.orm import DeclarativeBase


# Tutti i modelli condividono questi metadati, usati per creare e confrontare lo schema.
class Base(DeclarativeBase):
    pass
