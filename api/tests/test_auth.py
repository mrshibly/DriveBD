"""Tests for authentication: magic link, Google ID token, /me, and DELETE /me."""

from __future__ import annotations

from fastapi.testclient import TestClient

from drivbd_api import auth as auth_module
from drivbd_api.config import Settings
from drivbd_api.db import InMemoryStore
from drivbd_api.main import create_app
from drivbd_api.storage import StorageService
from tests.conftest import authenticate_user


def test_health_endpoint(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "database": "memory", "storage": "local"}


def test_magic_link_auth_flow_and_me(client: TestClient) -> None:
    resp = client.post("/auth/magic-link", json={"email": "Driver@Example.com"})
    assert resp.status_code == 200
    body = resp.json()
    assert "dev_token" in body
    assert body["delivery"] == "log_fallback"

    verify_resp = client.post("/auth/verify", json={"token": body["dev_token"]})
    assert verify_resp.status_code == 200
    verify_data = verify_resp.json()
    assert verify_data["token_type"] == "bearer"
    assert verify_data["user"]["email"] == "driver@example.com"

    me_resp = client.get(
        "/me", headers={"Authorization": f"Bearer {verify_data['access_token']}"}
    )
    assert me_resp.status_code == 200
    me_data = me_resp.json()
    assert me_data["user"]["email"] == "driver@example.com"
    assert me_data["builds_used_today"] == 0
    assert me_data["builds_remaining_today"] == 2


def test_magic_link_hides_dev_token_in_production(tmp_path) -> None:
    prod_settings = Settings(
        local_storage_dir=str(tmp_path / "storage"),
        jwt_secret="prod-secret-key-for-test-minimum-32-bytes",
        environment="production",
    )
    prod_app = create_app(settings=prod_settings, store=InMemoryStore())
    prod_client = TestClient(prod_app)

    resp = prod_client.post("/auth/magic-link", json={"email": "user@example.com"})
    assert resp.status_code == 200
    assert "dev_token" not in resp.json()


def test_verify_invalid_magic_token_returns_401(client: TestClient) -> None:
    resp = client.post("/auth/verify", json={"token": "not-a-valid-jwt"})
    assert resp.status_code == 401


def test_google_auth_upserts_user(client: TestClient, monkeypatch) -> None:
    async def fake_verify(id_token: str, google_client_id: str | None):
        assert id_token == "valid-google-token"
        return {"email": "googleuser@example.com", "email_verified": "true"}

    monkeypatch.setattr(auth_module, "verify_google_id_token", fake_verify)

    resp = client.post("/auth/google", json={"id_token": "valid-google-token"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["user"]["email"] == "googleuser@example.com"
    assert data["user"]["auth_provider"] == "google"
    assert data["access_token"]


def test_delete_me_removes_user_jobs_and_storage_objects(
    client: TestClient, store: InMemoryStore, storage: StorageService
) -> None:
    headers, user = authenticate_user(client, "delete_me@example.com")

    # Create a job and simulate a stored zip artifact
    job_resp = client.post(
        "/jobs",
        headers=headers,
        json={
            "map_name": "dhaka_test_map",
            "mode": "road",
            "corridor_half_width_m": 300,
            "game_target": "beamng",
            "geometry": {
                "type": "LineString",
                "coordinates": [[90.400, 23.790], [90.410, 23.810]],
            },
        },
    )
    assert job_resp.status_code == 201
    job_id = job_resp.json()["id"]
    zip_key = f"maps/{job_id}/dhaka_test_map.zip"
    storage.put_bytes(zip_key, b"fake-zip-content")
    store.update_job_status(job_id, "completed", zip_key=zip_key, zip_size_bytes=16)
    assert storage.exists(zip_key)

    del_resp = client.delete("/me", headers=headers)
    assert del_resp.status_code == 200
    assert del_resp.json()["deleted"] is True
    assert del_resp.json()["deleted_jobs_count"] == 1

    assert not storage.exists(zip_key)
    assert store.get_user(user["id"]) is None
    assert store.get_job(job_id) is None

    # Token is now rejected because user no longer exists
    me_after = client.get("/me", headers=headers)
    assert me_after.status_code == 401
