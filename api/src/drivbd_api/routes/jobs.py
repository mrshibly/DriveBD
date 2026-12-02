"""Job submission, status, deletion, and download routes."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from fastapi.responses import FileResponse

from drivbd_api.auth import get_current_user
from drivbd_api.config import Settings
from drivbd_api.db import InMemoryStore, StoreProtocol
from drivbd_api.deps import get_app_settings, get_storage, get_store
from drivbd_api.limits import (
    BuildJobRequest,
    enforce_daily_quota,
    validate_build_request,
)
from drivbd_api.storage import StorageService

router = APIRouter(prefix="/jobs", tags=["jobs"])


def _resolve_worker_python() -> str:
    repo_root = Path(__file__).resolve().parents[4]
    win_py = repo_root / "worker" / ".venv" / "Scripts" / "python.exe"
    if win_py.is_file():
        return str(win_py)
    posix_py = repo_root / "worker" / ".venv" / "bin" / "python"
    if posix_py.is_file():
        return str(posix_py)
    return sys.executable


def _run_local_worker_job(
    job_id: str,
    job_spec: dict[str, Any],
    store: StoreProtocol,
    storage: StorageService,
) -> None:
    store.update_job_status(
        job_id,
        "running",
        progress_step="building",
        started_at=datetime.now(timezone.utc),
    )
    map_name = job_spec["map_name"]
    try:
        with tempfile.TemporaryDirectory(prefix=f"drivbd_{job_id}_") as tmp:
            tmp_path = Path(tmp)
            job_file = tmp_path / "job.json"
            out_dir = tmp_path / "out"
            job_file.write_text(json.dumps(job_spec), encoding="utf-8")

            env = os.environ.copy()
            env["OPENBLAS_NUM_THREADS"] = "1"
            env["OMP_NUM_THREADS"] = "1"

            proc = subprocess.run(
                [_resolve_worker_python(), "-m", "drivbd_worker.cli", "--job", str(job_file), "--out", str(out_dir)],
                capture_output=True,
                text=True,
                timeout=600,
                env=env,
            )
            if proc.returncode != 0:
                err = (proc.stderr or proc.stdout or "Worker build failed").strip()
                store.update_job_status(
                    job_id,
                    "failed",
                    progress_step="failed",
                    error_message=err[-500:],
                    completed_at=datetime.now(timezone.utc),
                )
                return

            zip_path = out_dir / f"{map_name}.zip"
            if not zip_path.is_file():
                store.update_job_status(
                    job_id,
                    "failed",
                    progress_step="failed",
                    error_message="Worker did not produce output zip",
                    completed_at=datetime.now(timezone.utc),
                )
                return

            data = zip_path.read_bytes()
            zip_key = f"maps/{job_id}/{map_name}.zip"
            storage.put_bytes(zip_key, data, content_type="application/zip")
            store.update_job_status(
                job_id,
                "completed",
                progress_step="completed",
                zip_key=zip_key,
                zip_size_bytes=len(data),
                log_summary=(proc.stdout or "Build completed").strip()[-500:],
                completed_at=datetime.now(timezone.utc),
            )
    except Exception as exc:
        store.update_job_status(
            job_id,
            "failed",
            progress_step="failed",
            error_message=str(exc)[:500],
            completed_at=datetime.now(timezone.utc),
        )


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_job(
    payload: BuildJobRequest,
    background_tasks: BackgroundTasks,
    current_user: dict[str, Any] = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
    store: StoreProtocol = Depends(get_store),
    storage: StorageService = Depends(get_storage),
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
    if isinstance(store, InMemoryStore) and "PYTEST_CURRENT_TEST" not in os.environ:
        background_tasks.add_task(
            _run_local_worker_job,
            job["id"],
            payload.model_dump(),
            store,
            storage,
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


@router.get("/{job_id}/file")
async def download_job_file(
    job_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    store: StoreProtocol = Depends(get_store),
    storage: StorageService = Depends(get_storage),
) -> FileResponse:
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
    if storage.use_r2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Use presigned download_url for R2 storage",
        )
    local_path = storage._local_path(job["zip_key"])
    if not local_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Map archive not found",
        )
    return FileResponse(
        path=local_path,
        media_type="application/zip",
        filename=f"{job['map_name']}.zip",
    )
