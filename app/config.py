from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "aiops-target-service"
    app_env: str = "development"
    app_host: str = "127.0.0.1"
    app_port: int = 8000

    # Local PostgreSQL connection string (psycopg v3 driver)
    database_url: str = "postgresql+psycopg://darhs@localhost:5432/aiops_app"

    # SQLAlchemy pool parameters (used for Postgres; ignored for SQLite in tests)
    db_pool_size: int = 5
    db_max_overflow: int = 5
    db_pool_timeout: int = 5

    # Native structured logging (no Docker/Loki required)
    log_level: str = "INFO"
    log_file: str = "logs/app.jsonl"

    # Toggle chaos / fault-injection endpoints
    chaos_enabled: bool = True
    # Directory used by the bounded disk_fill fault (deleted on /chaos/reset)
    chaos_disk_dir: str = "logs/chaos_disk"


@lru_cache
def get_settings() -> Settings:
    return Settings()
