import pytest
from fastapi.testclient import TestClient

from app import main
from app.agent import LoadDriverAgent
from app.config import Settings
from app.llm import OfflineWriter
from app.seed import seed
from app.store import MemoryStore


@pytest.fixture
def settings():
    return Settings()


@pytest.fixture
def store():
    s = MemoryStore()
    seed(s)
    return s


@pytest.fixture
def agent(store, settings):
    return LoadDriverAgent(store, OfflineWriter(), settings)


@pytest.fixture
def client():
    with TestClient(main.app) as c:
        yield c
