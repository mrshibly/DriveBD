"""Bug / map quality report submission route (JSON or multipart/form-data)."""

from __future__ import annotations

import os
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from starlette.datastructures import UploadFile

from drivbd_api.auth import get_current_user
from drivbd_api.db import StoreProtocol
from drivbd_api.deps import get_storage, get_store
from drivbd_api.storage import StorageService

VALID_REPORT_CATEGORIES = {"roads", "terrain", "buildings", "wont_load", "other"}
MAX_REPORT_SCREENSHOTS = 4

router = APIRouter(prefix="/reports", tags=["reports"])


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_report(
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    store: StoreProtocol = Depends(get_store),
    storage: StorageService = Depends(get_storage),
) -> dict[str, Any]:
    content_type = request.headers.get("content-type", "").lower()
    uploads: list[UploadFile] = []

    if "application/json" in content_type:
        try:
            body = await request.json()
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid JSON payload",
            ) from exc
        if not isinstance(body, dict):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="JSON body must be an object",
            )
        category = str(body.get("category", "")).strip()
        description = str(body.get("description", "")).strip()
        job_id = body.get("job_id")
    else:
        form = await request.form()
        category = str(form.get("category", "")).strip()
        description = str(form.get("description", "")).strip()
        raw_job_id = form.get("job_id")
        job_id = str(raw_job_id).strip() if raw_job_id else None

        raw_files = form.getlist("screenshots") or form.getlist("files")
        uploads = [item for item in raw_files if isinstance(item, UploadFile)]

    if category not in VALID_REPORT_CATEGORIES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Invalid category '{category}'. "
                f"Must be one of: {', '.join(sorted(VALID_REPORT_CATEGORIES))}"
            ),
        )
    if not description:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Description is required",
        )
    if len(uploads) > MAX_REPORT_SCREENSHOTS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"At most {MAX_REPORT_SCREENSHOTS} screenshots are allowed per report",
        )

    report_id = f"rep_{uuid.uuid4().hex[:16]}"
    screenshot_keys: list[str] = []
    for idx, upload in enumerate(uploads):
        data = await upload.read()
        filename = os.path.basename(upload.filename or f"screenshot_{idx}.png")
        key = f"reports/{report_id}/{idx}_{filename}"
        storage.put_bytes(
            key,
            data,
            content_type=upload.content_type or "application/octet-stream",
        )
        screenshot_keys.append(key)

    report = store.create_report(
        {
            "id": report_id,
            "user_id": current_user["id"],
            "job_id": job_id,
            "category": category,
            "description": description,
            "screenshot_keys_json": screenshot_keys,
        }
    )
    return report
