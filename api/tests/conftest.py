"""Shared pytest fixtures for DrivBD API tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from drivbd_api.config import Settings
from drivbd_api.db import InMemoryStore
from drivbd_api.main import create_app
from drivbd_api.storage import StorageService


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    return Settings(
        database_url=None,
        local_storage_dir=str(tmp_path / "storage"),
        jwt_secret="test-secret-key-for-drivbd-tests-only",
        environment="test",
        max_builds_per_day=2,
        map_retention_days=30,
    )


@pytest.fixture
def store() -> InMemoryStore:
    return InMemoryStore()


@pytest.fixture
def storage(test_settings: Settings) -> StorageService:
    return StorageService(test_settings)


@pytest.fixture
def app(test_settings: Settings, store: InMemoryStore, storage: StorageService):
    return create_app(settings=test_settings, store=store, storage=storage)


@pytest.fixture
def client(app) -> TestClient:
    return TestClient(app)


def authenticate_user(client: TestClient, email: str = "driver@example.com") -> tuple[dict[str, str], dict]:
    """Authenticate a user via magic link flow and return (headers, user_dict)."""
    resp = client.post("/auth/magic-link", json={"email": email})
    assert resp.status_code == 200, resp.text
    dev_token = resp.json()["dev_token"]

    verify_resp = client.post("/auth/verify", json={"token": dev_token})
    assert verify_resp.status_code == 200, verify_resp.text
    data = verify_resp.json()
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    return headers, data["user"]
