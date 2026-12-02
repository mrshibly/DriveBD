"""Job submission, status, deletion, and download routes."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status

from drivbd_api.auth import get_current_user
from drivbd_api.config import Settings
from drivbd_api.db import StoreProtocol
from drivbd_api.deps import get_app_settings, get_storage, get_store
from drivbd_api.limits import (
    BuildJobRequest,
    enforce_daily_quota,
    validate_build_request,
)
from drivbd_api.storage import StorageService

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_job(
    payload: BuildJobRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
    store: StoreProtocol = Depends(get_store),
) -> dict[str, Any]:
    metrics = validate_build_request(payload)
    enforce_daily_quota(
        store=store,
        user_id=current_user["id"],
        max_builds_per_day=settings.max_builds_per_day,
    )

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(days=settings.map_retention_days)
    job = store.create_job(
        {
            "user_id": current_user["id"],
            "map_name": payload.map_name,
            "mode": payload.mode,
            "corridor_half_width_m": payload.corridor_half_width_m,
            "geometry_json": payload.geometry,
            "options_json": {**payload.options, "metrics": metrics},
            "terrain_source": payload.terrain_source,
            "game_target": payload.game_target,
            "status": "queued",
            "progress_step": "queued",
            "created_at": now,
            "expires_at": expires_at,
        }
    )
    return job


@router.get("")
async def list_jobs(
    current_user: dict[str, Any] = Depends(get_current_user),
    store: StoreProtocol = Depends(get_store),
) -> dict[str, Any]:
    jobs = store.list_jobs(current_user["id"])
    return {"jobs": jobs}


@router.get("/{job_id}")
async def get_job(
    job_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    store: StoreProtocol = Depends(get_store),
) -> dict[str, Any]:
    job = store.get_job(job_id)
    if not job or job["user_id"] != current_user["id"]:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Job not found",
        )
    return job


@router.delete("/{job_id}")
async def delete_job(
    job_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    store: StoreProtocol = Depends(get_store),
    storage: StorageService = Depends(get_storage),
) -> dict[str, Any]:
    deleted = store.delete_job(job_id, current_user["id"])
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Job not found",
        )
    zip_key = deleted.get("zip_key")
    if zip_key:
        storage.delete_object(zip_key)
    return {"deleted": True, "id": job_id}


@router.get("/{job_id}/download")
async def download_job(
    job_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    store: StoreProtocol = Depends(get_store),
    storage: StorageService = Depends(get_storage),
) -> dict[str, Any]:
    job = store.get_job(job_id)
    if not job or job["user_id"] != current_user["id"]:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Job not found",
        )
    if job["status"] != "completed" or not job.get("zip_key"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Map build is not completed yet",
        )

    download_url = storage.create_presigned_download_url(job["zip_key"], expires_in=3600)
    return {
        "download_url": download_url,
        "zip_key": job["zip_key"],
        "zip_size_bytes": job.get("zip_size_bytes"),
        "expires_in": 3600,
    }
