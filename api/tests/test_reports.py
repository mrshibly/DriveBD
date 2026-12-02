"""Tests for report submission (JSON & multipart with max 4 screenshots)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from drivbd_api.storage import StorageService
from tests.conftest import authenticate_user


def test_submit_report_json(client: TestClient) -> None:
    headers, _ = authenticate_user(client)
    resp = client.post(
        "/reports",
        headers=headers,
        json={
            "category": "roads",
            "description": "Missing bridge deck near Kanchpur",
            "job_id": None,
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["category"] == "roads"
    assert data["screenshot_keys_json"] == []


def test_submit_report_multipart_up_to_4_screenshots(
    client: TestClient, storage: StorageService
) -> None:
    headers, _ = authenticate_user(client)
    files = [
        ("screenshots", (f"shot_{i}.png", b"png-bytes", "image/png"))
        for i in range(4)
    ]
    resp = client.post(
        "/reports",
        headers=headers,
        data={"category": "terrain", "description": "Spikes near river bank"},
        files=files,
    )
    assert resp.status_code == 201, resp.text
    keys = resp.json()["screenshot_keys_json"]
    assert len(keys) == 4
    for key in keys:
        assert storage.exists(key)


def test_submit_report_more_than_4_screenshots_rejected(client: TestClient) -> None:
    headers, _ = authenticate_user(client)
    files = [
        ("screenshots", (f"shot_{i}.png", b"png-bytes", "image/png"))
        for i in range(5)
    ]
    resp = client.post(
        "/reports",
        headers=headers,
        data={"category": "buildings", "description": "Too many files"},
        files=files,
    )
    assert resp.status_code == 400
    assert "4" in resp.json()["detail"]


def test_submit_report_invalid_category_rejected(client: TestClient) -> None:
    headers, _ = authenticate_user(client)
    resp = client.post(
        "/reports",
        headers=headers,
        json={"category": "invalid_cat", "description": "Bad category"},
    )
    assert resp.status_code == 400
