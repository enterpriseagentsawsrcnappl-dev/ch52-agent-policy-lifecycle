import pytest
from fastapi.testclient import TestClient

from app import main
from app.agent import PolicyExplainerAgent
from app.llm import OfflineExplainer
from app.seed import QUALITY_POLICY, QUALITY_TESTS, seed
from app.store import MemoryStore


@pytest.fixture
def store():
    s = MemoryStore()
    seed(s)
    return s


@pytest.fixture
def explainer_agent(store):
    return PolicyExplainerAgent(store, OfflineExplainer())


@pytest.fixture
def principal(store):
    return lambda pid: store.get("principal", pid)


@pytest.fixture
def draft(store):
    """A new draft version of the quality policy written by author-01."""
    from app.tools import create_version

    return create_version(store, "quality-data-access", QUALITY_POLICY + "allow read_record when data_class=internal and role=auditor\n",
                          QUALITY_TESTS, "author-01")


@pytest.fixture
def client():
    with TestClient(main.app) as c:
        yield c
