"""Tests for 30-day expired map cleanup."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from drivbd_api.db import InMemoryStore
from drivbd_api.storage import StorageService


def test_cleanup_expired_maps_deletes_old_objects_and_records(
    store: InMemoryStore, storage: StorageService
) -> None:
    now = datetime(2026, 12, 2, 12, 0, 0, tzinfo=timezone.utc)
    user = store.upsert_user("cleanup@example.com")

    # Expired job (>30 days old)
    expired_key = "maps/job_old/old_map.zip"
    storage.put_bytes(expired_key, b"old-zip")
    expired_job = store.create_job(
        {
            "id": "job_old",
            "user_id": user["id"],
            "map_name": "old_map",
            "mode": "road",
            "corridor_half_width_m": 300,
            "geometry_json": {"type": "LineString", "coordinates": [[90.4, 23.7], [90.41, 23.71]]},
            "options_json": {},
            "status": "completed",
            "zip_key": expired_key,
            "created_at": now - timedelta(days=31),
            "expires_at": now - timedelta(days=1),
        }
    )

    # Active job (not yet expired)
    active_key = "maps/job_new/new_map.zip"
    storage.put_bytes(active_key, b"new-zip")
    active_job = store.create_job(
        {
            "id": "job_new",
            "user_id": user["id"],
            "map_name": "new_map",
            "mode": "road",
            "corridor_half_width_m": 300,
            "geometry_json": {"type": "LineString", "coordinates": [[90.4, 23.7], [90.41, 23.71]]},
            "options_json": {},
            "status": "completed",
            "zip_key": active_key,
            "created_at": now - timedelta(days=5),
            "expires_at": now + timedelta(days=25),
        }
    )

    cleaned = storage.cleanup_expired_maps(store, now=now)
    assert cleaned == 1

    assert not storage.exists(expired_key)
    assert store.get_job(expired_job["id"]) is None

    assert storage.exists(active_key)
    assert store.get_job(active_job["id"]) is not None
