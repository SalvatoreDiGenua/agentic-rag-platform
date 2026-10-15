from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, SecretStr


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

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

    # --- Agent /conversations ---
    # Quanti messaggi recenti della conversazione passare all'agent.
    agent_history_window: int = Field(default=12, validation_alias="AGENT_HISTORY_WINDOW", ge=1)
    # Modello cross-encoder per il reranking (opzionale: se vuoto il reranking è spento).
    reranker_model: str | None = Field(default=None, validation_alias="RERANKER_MODEL")
