import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.support import api as api  # noqa: F401  pytest fixture used by API tests


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)
