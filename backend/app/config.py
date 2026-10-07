from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, SecretStr


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    qdrant_url: str = Field(validation_alias="QDRANT_URL")
    qdrant_collection: str = Field(validation_alias="QDRANT_COLLECTION")
    embedding_model: str = Field(validation_alias="EMBEDDING_MODEL")

    omniroute_url: str = Field(validation_alias="OMNIROUTE_URL")
    omniroute_api_key: SecretStr = Field(validation_alias="OMNIROUTE_API_KEY")
    omniroute_model: str = Field(validation_alias="OMNIROUTE_MODEL")

    open_ai_url: str = Field(validation_alias="OPEN_AI_URL")

    postgres_host: str = Field(validation_alias="POSTGRES_HOST")
    postgres_port: int = Field(validation_alias="POSTGRES_PORT")
    postgres_db: str = Field(validation_alias="POSTGRES_DB")
    postgres_user: str = Field(validation_alias="POSTGRES_USER")
    postgres_password: SecretStr = Field(validation_alias="POSTGRES_PASSWORD")
