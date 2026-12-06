from collections.abc import Generator
from typing import Any

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

from aiops.config import AIOpsSettings, get_aiops_settings


class AIOpsBase(DeclarativeBase):
    """Base declarative class for AIOps control-plane tables."""


def build_aiops_engine(settings: AIOpsSettings) -> Engine:
    url = settings.database_url
    if url.startswith("sqlite"):
        kwargs: dict[str, Any] = {"connect_args": {"check_same_thread": False}}
        if ":memory:" in url:
            kwargs["poolclass"] = StaticPool
        return create_engine(url, **kwargs)
    return create_engine(url, pool_size=5, max_overflow=5, pool_pre_ping=True)


aiops_engine = build_aiops_engine(get_aiops_settings())
AIOpsSessionLocal = sessionmaker(
    bind=aiops_engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
)


def init_aiops_db(target_engine: Engine | None = None) -> None:
    """Create all AIOps control-plane tables if they do not already exist."""
    from aiops import models  # noqa: F401

    AIOpsBase.metadata.create_all(bind=target_engine or aiops_engine)


def get_aiops_db() -> Generator[Session]:
    db = AIOpsSessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_aiops_db(target_engine: Engine | None = None) -> tuple[bool, str | None]:
    eng = target_engine or aiops_engine
    try:
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True, None
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)
