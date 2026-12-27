import os
import uuid
from pathlib import Path

TEST_DB_NAME = f"test_twiggy_{uuid.uuid4().hex}.db"
os.environ["DATABASE_URL"] = f"sqlite:///./{TEST_DB_NAME}"
os.environ["JWT_SECRET"] = "test-secret-with-more-than-thirty-two-characters"

import pytest
from fastapi.testclient import TestClient

from main import app


@pytest.fixture(scope="module")
def client():
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        from backend.database import engine

        engine.dispose()
        Path(TEST_DB_NAME).unlink(missing_ok=True)
