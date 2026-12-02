"""Tests for job submission, geometry limits, daily quota, and downloads."""

from __future__ import annotations

from fastapi.testclient import TestClient

from drivbd_api.db import InMemoryStore
from drivbd_api.storage import StorageService
from tests.conftest import authenticate_user

VALID_ROAD_GEOM = {
    "type": "LineString",
    "coordinates": [[90.400, 23.790], [90.410, 23.820]],  # ~3.5 km in Dhaka
}

OVERSIZED_ROAD_GEOM = {
    "type": "LineString",
    "coordinates": [[90.400, 23.700], [90.400, 23.950]],  # ~27.7 km > 15 km
}

VALID_AREA_GEOM = {
    "type": "Polygon",
    "coordinates": [
        [
            [90.395, 23.750],
            [90.415, 23.750],
            [90.415, 23.770],
            [90.395, 23.770],
            [90.395, 23.750],
        ]
    ],  # ~4.5 km² <= 36 km²
}

OVERSIZED_AREA_GEOM = {
    "type": "Polygon",
    "coordinates": [
        [
            [90.350, 23.700],
            [90.450, 23.700],
            [90.450, 23.800],
            [90.350, 23.800],
            [90.350, 23.700],
        ]
    ],  # ~110 km² > 36 km²
}


def test_submit_valid_road_and_area_jobs(client: TestClient) -> None:
    headers, _ = authenticate_user(client)

    road_resp = client.post(
        "/jobs",
        headers=headers,
        json={
            "map_name": "dhaka_road_01",
            "mode": "road",
            "corridor_half_width_m": 250,
            "geometry": VALID_ROAD_GEOM,
        },
    )
    assert road_resp.status_code == 201, road_resp.text
    assert road_resp.json()["status"] == "queued"
    assert road_resp.json()["game_target"] == "beamng"

    area_resp = client.post(
        "/jobs",
        headers=headers,
        json={
            "map_name": "dhaka_area_01",
            "mode": "area",
            "geometry": VALID_AREA_GEOM,
        },
    )
    assert area_resp.status_code == 201, area_resp.text
    assert area_resp.json()["mode"] == "area"


def test_reject_assetto_corsa_with_400(client: TestClient) -> None:
    headers, _ = authenticate_user(client)
    resp = client.post(
        "/jobs",
        headers=headers,
        json={
            "map_name": "dhaka_ac_test",
            "mode": "road",
            "game_target": "assetto_corsa",
            "geometry": VALID_ROAD_GEOM,
        },
    )
    assert resp.status_code == 400
    assert "beamng" in resp.json()["detail"].lower()


def test_reject_oversized_road_and_area_with_400(client: TestClient) -> None:
    headers, _ = authenticate_user(client)

    road_resp = client.post(
        "/jobs",
        headers=headers,
        json={
            "map_name": "too_long_road",
            "mode": "road",
            "geometry": OVERSIZED_ROAD_GEOM,
        },
    )
    assert road_resp.status_code == 400
    assert "15.0 km" in road_resp.json()["detail"]

    area_resp = client.post(
        "/jobs",
        headers=headers,
        json={
            "map_name": "too_big_area",
            "mode": "area",
            "geometry": OVERSIZED_AREA_GEOM,
        },
    )
    assert area_resp.status_code == 400
    assert "36.0 km" in area_resp.json()["detail"]


def test_daily_quota_excludes_failed_jobs(
    client: TestClient, store: InMemoryStore
) -> None:
    headers, _ = authenticate_user(client, "quota@example.com")

    # 1st job succeeds/queued
    r1 = client.post(
        "/jobs",
        headers=headers,
        json={"map_name": "build_one", "mode": "road", "geometry": VALID_ROAD_GEOM},
    )
    assert r1.status_code == 201

    # 2nd job created then marked 'failed' -> should NOT count toward daily quota
    r2 = client.post(
        "/jobs",
        headers=headers,
        json={"map_name": "build_two_fail", "mode": "road", "geometry": VALID_ROAD_GEOM},
    )
    assert r2.status_code == 201
    store.update_job_status(r2.json()["id"], "failed", error_message="DEM fetch failed")

    # 3rd job should STILL be allowed because only 1 non-failed build exists today
    r3 = client.post(
        "/jobs",
        headers=headers,
        json={"map_name": "build_three", "mode": "road", "geometry": VALID_ROAD_GEOM},
    )
    assert r3.status_code == 201

    # 4th job hits the 2/day limit -> 429
    r4 = client.post(
        "/jobs",
        headers=headers,
        json={"map_name": "build_four", "mode": "road", "geometry": VALID_ROAD_GEOM},
    )
    assert r4.status_code == 429


def test_job_lifecycle_download_and_isolation(
    client: TestClient, store: InMemoryStore, storage: StorageService
) -> None:
    headers_a, _ = authenticate_user(client, "alice@example.com")
    headers_b, _ = authenticate_user(client, "bob@example.com")

    create_resp = client.post(
        "/jobs",
        headers=headers_a,
        json={"map_name": "alice_map", "mode": "road", "geometry": VALID_ROAD_GEOM},
    )
    assert create_resp.status_code == 201
    job_id = create_resp.json()["id"]

    # Queued job cannot be downloaded yet
    dl_early = client.get(f"/jobs/{job_id}/download", headers=headers_a)
    assert dl_early.status_code == 409

    # Mark completed with zip
    zip_key = f"maps/{job_id}/alice_map.zip"
    storage.put_bytes(zip_key, b"PK\x03\x04")
    store.update_job_status(job_id, "completed", zip_key=zip_key, zip_size_bytes=4)

    dl_ok = client.get(f"/jobs/{job_id}/download", headers=headers_a)
    assert dl_ok.status_code == 200
    assert dl_ok.json()["download_url"].startswith("local://")

    # Bob cannot access or delete Alice's job
    assert client.get(f"/jobs/{job_id}", headers=headers_b).status_code == 404
    assert client.delete(f"/jobs/{job_id}", headers=headers_b).status_code == 404

    # Alice can list and delete her job
    list_resp = client.get("/jobs", headers=headers_a)
    assert list_resp.status_code == 200
    assert len(list_resp.json()["jobs"]) == 1

    del_resp = client.delete(f"/jobs/{job_id}", headers=headers_a)
    assert del_resp.status_code == 200
    assert not storage.exists(zip_key)
