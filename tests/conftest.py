import os
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient

# Configure isolated in-memory database and offline embeddings before importing app/aiops
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["LOG_FILE"] = ""
os.environ["CHAOS_ENABLED"] = "true"
os.environ["EMBEDDING_BACKEND"] = "hash"
os.environ["RAG_BACKEND"] = "postgres"
os.environ["WATCHER_ENABLED"] = "false"
os.environ["POST_CHECK_WAIT_SECONDS"] = "0.0"

from aiops.api import app as aiops_app  # noqa: E402
from aiops.db import AIOpsBase, aiops_engine, init_aiops_db  # noqa: E402
from app.chaos_state import chaos_manager  # noqa: E402
from app.db import Base, engine, init_db  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def clean_state() -> Generator[None]:
    Base.metadata.drop_all(bind=engine)
    init_db(engine)
    AIOpsBase.metadata.drop_all(bind=aiops_engine)
    init_aiops_db(aiops_engine)
    chaos_manager.reset_all()
    yield
    chaos_manager.reset_all()


@pytest.fixture
def client() -> Generator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def aiops_client() -> Generator[TestClient]:
    with TestClient(aiops_app) as test_client:
        yield test_client
