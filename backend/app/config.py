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

    # Optional until authentication is configured by the operator.
    auth_username: str | None = Field(default="admin", validation_alias="AUTH_USERNAME")
    auth_password_hash: str | None = Field(
        default="pbkdf2_sha256$310000$b98f31e01efb5765d987a825045c4dc8$b06c92141f25771067fdb42b8c5de80d4f74c063a94f3f1ed3ad744d79bd0b82",
        validation_alias="AUTH_PASSWORD_HASH",
    )
    auth_session_secret: SecretStr | None = Field(
        default=SecretStr(
            "GpJYY-31sM4IW6ES-owiZfoC8Z9qCvM2b26I9oVMeg8jhIoS33JBbEC-aMgmpZFI"
        ),
        validation_alias="AUTH_SESSION_SECRET",
    )
    auth_cookie_secure: bool = Field(
        default=False, validation_alias="AUTH_COOKIE_SECURE"
    )
    cors_origins: str = Field(
        default="http://localhost:4200,http://localhost:5200",
        validation_alias="CORS_ORIGINS",
    )

    agent_history_window: int = Field(
        default=12, validation_alias="AGENT_HISTORY_WINDOW", ge=1
    )
    reranker_model: str | None = Field(
        default="jinaai/jina-reranker-v2-base-multilingual",
        validation_alias="RERANKER_MODEL",
    )
    llm_reasoning_effort: str | None = Field(
        default="medium", validation_alias="LLM_REASONING_EFFORT"
    )
    grounding_model: str | None = Field(
        default=None, validation_alias="GROUNDING_MODEL"
    )
    grounding_reasoning_effort: str | None = Field(
        default=None, validation_alias="GROUNDING_REASONING_EFFORT"
    )
    graph_retrieval_hops: int = Field(
        default=2, ge=1, le=2, validation_alias="GRAPH_RETRIEVAL_HOPS"
    )
    graph_auto_index: bool = Field(default=True, validation_alias="GRAPH_AUTO_INDEX")
    graph_index_reasoning_effort: str | None = Field(
        default="low", validation_alias="GRAPH_INDEX_REASONING_EFFORT"
    )
    graph_index_max_concurrency: int = Field(
        default=3, ge=1, le=8, validation_alias="GRAPH_INDEX_MAX_CONCURRENCY"
    )
    graph_retrieval_max_bytes: int = Field(
        default=4 * 1024 * 1024, ge=1, validation_alias="GRAPH_RETRIEVAL_MAX_BYTES"
    )
    grounding_timeout_seconds: float | None = Field(
        default=None,
        validation_alias="GROUNDING_TIMEOUT_SECONDS",
        gt=0,
        allow_inf_nan=False,
    )
