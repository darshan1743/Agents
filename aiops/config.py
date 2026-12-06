from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class AIOpsSettings(BaseSettings):
    """Configuration for the zero-Docker AIOps Control Plane (port 8001)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    aiops_host: str = "127.0.0.1"
    aiops_port: int = 8001

    # Shared local PostgreSQL database
    database_url: str = "postgresql+psycopg://darhs@localhost:5432/aiops_app"

    # Monitored target FastAPI service
    target_app_url: str = "http://127.0.0.1:8000"
    target_log_file: str = "logs/app.jsonl"
    knowledge_base_dir: str = "knowledge_base"

    # Hybrid RAG embeddings ("fastembed" for local ONNX, "hash" for fast offline tests)
    embedding_backend: str = "fastembed"
    embedding_model: str = "BAAI/bge-small-en-v1.5"

    # Pluggable RAG vector backend ("postgres" or "pinecone")
    rag_backend: str = "postgres"
    pinecone_api_key: str | None = None
    pinecone_index_name: str = "aiops-runbooks"
    pinecone_namespace: str = "knowledge-base"
    pinecone_cloud: str = "aws"
    pinecone_region: str = "us-east-1"
    pinecone_dimension: int = 384

    # Native Alert Watcher settings
    watcher_enabled: bool = True
    watcher_interval_seconds: int = 10
    alert_error_count_threshold: int = 3
    alert_pool_utilization_threshold: float = 0.75
    alert_latency_ms_threshold: float = 1000.0

    # Multi-model LLM Gateway (LiteLLM: DeepSeek primary + optional Gemini fallback)
    primary_llm_model: str = "deepseek/deepseek-chat"
    reasoning_llm_model: str = "deepseek/deepseek-reasoner"
    fallback_llm_model: str = "gemini/gemini-2.5-flash"
    deepseek_api_key: str | None = None
    gemini_api_key: str | None = None
    llm_timeout_seconds: int = 30

    # Stage 4: Deterministic Policy Guardrails & Safe Remediation
    auto_remediate_tier1_enabled: bool = True
    auto_remediate_min_confidence: float = 0.80
    post_check_wait_seconds: float = 1.0
    post_check_max_pool_utilization: float = 0.50

    log_level: str = "INFO"


@lru_cache
def get_aiops_settings() -> AIOpsSettings:
    return AIOpsSettings()
