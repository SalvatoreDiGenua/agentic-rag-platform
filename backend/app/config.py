# Il modello delle impostazioni convalida la configurazione dei servizi esterni e i
# limiti operativi del backend.
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    embedding_model: str = Field(
        default="jina-ai/jina-embeddings-v5-text-small",
        min_length=1,
        validation_alias="EMBEDDING_MODEL",
    )
    chunking_tokenizer_path: str | None = Field(
        default=None, validation_alias="CHUNKING_TOKENIZER_PATH"
    )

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
    agent_turn_metrics: bool = Field(
        default=False, validation_alias="AGENT_TURN_METRICS"
    )
    agent_tool_reuse: Literal["off", "langchain", "langgraph", "both"] = Field(
        default="off", validation_alias="AGENT_TOOL_REUSE"
    )
    query_understanding_enabled: bool = Field(
        default=False, validation_alias="QUERY_UNDERSTANDING_ENABLED"
    )
    single_query_plan: bool = Field(default=False, validation_alias="SINGLE_QUERY_PLAN")
    retrieval_lexical: bool = Field(default=False, validation_alias="RETRIEVAL_LEXICAL")
    retrieval_rerank_after_fusion: bool = Field(
        default=False, validation_alias="RETRIEVAL_RERANK_AFTER_FUSION"
    )
    reranker_model: str | None = Field(
        default="jina-ai/jina-reranker-v2-base-multilingual",
        validation_alias="RERANKER_MODEL",
    )
    llm_reasoning_effort: str | None = Field(
        default="medium", validation_alias="LLM_REASONING_EFFORT"
    )
    ontology_model: str = Field(
        default="auto/best-reasoning", min_length=1, validation_alias="ONTOLOGY_MODEL"
    )
    ontology_reasoning_effort: str = Field(
        default="medium", min_length=1, validation_alias="ONTOLOGY_REASONING_EFFORT"
    )
    ontology_timeout_seconds: float = Field(
        default=180, gt=0, le=600, validation_alias="ONTOLOGY_TIMEOUT_SECONDS"
    )
    ontology_max_tokens: int = Field(
        default=8192, ge=256, le=65536, validation_alias="ONTOLOGY_MAX_TOKENS"
    )
    ontology_max_classes: int = Field(
        default=12, ge=1, le=100, validation_alias="ONTOLOGY_MAX_CLASSES"
    )
    ontology_max_relations: int = Field(
        default=20, ge=0, le=200, validation_alias="ONTOLOGY_MAX_RELATIONS"
    )
    ontology_diversify_samples: bool = Field(
        default=False, validation_alias="ONTOLOGY_DIVERSIFY_SAMPLES"
    )
    ontology_shacl_validate: bool = Field(
        default=False, validation_alias="ONTOLOGY_SHACL_VALIDATE"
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
    graph_hybrid_allow_partial: bool = Field(
        default=False, validation_alias="GRAPH_HYBRID_ALLOW_PARTIAL"
    )
    graph_verify_paths: bool = Field(
        default=False, validation_alias="GRAPH_VERIFY_PATHS"
    )
    graph_auto_index: bool = Field(default=True, validation_alias="GRAPH_AUTO_INDEX")
    graph_index_model: str = Field(default="", validation_alias="GRAPH_INDEX_MODEL")
    graph_index_reasoning_effort: str | None = Field(
        default="low", validation_alias="GRAPH_INDEX_REASONING_EFFORT"
    )
    graph_index_max_concurrency: int = Field(
        default=5, ge=1, le=8, validation_alias="GRAPH_INDEX_MAX_CONCURRENCY"
    )
    graph_index_slice_seconds: int = Field(
        default=120, ge=10, le=600, validation_alias="GRAPH_INDEX_SLICE_SECONDS"
    )
    graph_resolve_document_aliases: bool = Field(
        default=False, validation_alias="GRAPH_RESOLVE_DOCUMENT_ALIASES"
    )

    ingestion_max_active_jobs: int = Field(
        default=20, ge=1, le=50, validation_alias="INGESTION_MAX_ACTIVE_JOBS"
    )
    ingestion_max_retained_bytes: int = Field(
        default=200 * 1024 * 1024, ge=1, validation_alias="INGESTION_MAX_RETAINED_BYTES"
    )
    ingestion_max_running: int = Field(
        default=1, ge=1, le=4, validation_alias="INGESTION_MAX_RUNNING"
    )
    ingestion_embedding_batch_size: int = Field(
        default=64, ge=1, le=64, validation_alias="INGESTION_EMBEDDING_BATCH_SIZE"
    )
    ingestion_max_pages: int = Field(
        default=1000, ge=1, validation_alias="INGESTION_MAX_PAGES"
    )
    ingestion_max_text_chars: int = Field(
        default=10_000_000, ge=1, validation_alias="INGESTION_MAX_TEXT_CHARS"
    )
    ingestion_max_chunks: int = Field(
        default=20_000, ge=1, validation_alias="INGESTION_MAX_CHUNKS"
    )
    ingestion_source_retention_hours: int = Field(
        default=24, ge=1, validation_alias="INGESTION_SOURCE_RETENTION_HOURS"
    )
    ingestion_job_retention_days: int = Field(
        default=7, ge=1, validation_alias="INGESTION_JOB_RETENTION_DAYS"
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

    @property
    def graph_extraction_model(self) -> str:
        # Un valore vuoto eredita il modello generale del gateway.
        return self.graph_index_model.strip() or self.omniroute_model


@lru_cache
def get_settings() -> Settings:
    return Settings()
