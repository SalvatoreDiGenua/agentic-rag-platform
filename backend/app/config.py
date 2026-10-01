from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    qdrant_url: str = Field(validation_alias="QDRANT_URL")
    qdrant_collection: str = Field(validation_alias="QDRANT_COLLECTION")
    embedding_model: str = Field(validation_alias="EMBEDDING_MODEL")
