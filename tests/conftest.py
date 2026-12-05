import os
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient

# Configure isolated in-memory database before importing the app module
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["LOG_FILE"] = ""
os.environ["CHAOS_ENABLED"] = "true"

from app.chaos_state import chaos_manager  # noqa: E402
from app.db import Base, engine, init_db  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def clean_state() -> Generator[None]:
    Base.metadata.drop_all(bind=engine)
    init_db(engine)
    chaos_manager.reset_all()
    yield
    chaos_manager.reset_all()


@pytest.fixture
def client() -> Generator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client
