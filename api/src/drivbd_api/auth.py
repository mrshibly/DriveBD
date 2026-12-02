"""Authentication: JWT issue/verify, magic link, Google ID token, and /me endpoints."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, field_validator

from drivbd_api.config import Settings
from drivbd_api.db import StoreProtocol
from drivbd_api.deps import get_app_settings, get_notifications, get_storage, get_store
from drivbd_api.notifications import NotificationService
from drivbd_api.storage import StorageService

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
GOOGLE_TOKENINFO_URL = "https://oauth2.googleapis.com/tokeninfo"

router = APIRouter(tags=["auth"])
bearer_scheme = HTTPBearer(auto_error=False)


class MagicLinkRequest(BaseModel):
    email: str

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not EMAIL_REGEX.match(cleaned):
            raise ValueError("Invalid email address")
        return cleaned


class VerifyMagicLinkRequest(BaseModel):
    token: str


class GoogleAuthRequest(BaseModel):
    id_token: str


def create_access_token(
    user_id: str,
    email: str,
    settings: Settings,
    expires_delta: timedelta | None = None,
) -> str:
    now = datetime.now(timezone.utc)
    exp = now + (expires_delta or timedelta(hours=settings.jwt_expire_hours))
    payload = {
        "sub": user_id,
        "email": email,
        "purpose": "access",
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def create_magic_token(email: str, settings: Settings) -> str:
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=settings.magic_token_expire_minutes)
    payload = {
        "email": email.strip().lower(),
        "purpose": "magic_link",
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_token(token: str, settings: Settings, expected_purpose: str) -> dict[str, Any]:
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        ) from exc

    if payload.get("purpose") != expected_purpose:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token purpose",
        )
    return payload


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    settings: Settings = Depends(get_app_settings),
    store: StoreProtocol = Depends(get_store),
) -> dict[str, Any]:
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authentication credentials",
        )

    payload = decode_token(credentials.credentials, settings, expected_purpose="access")
    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token subject",
        )

    user = store.get_user(user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
        )
    return user


async def verify_google_id_token(
    id_token: str, google_client_id: str | None
) -> dict[str, Any]:
    """Verify a Google ID token via Google's tokeninfo endpoint."""
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(GOOGLE_TOKENINFO_URL, params={"id_token": id_token})
    if resp.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Google ID token",
        )
    data = resp.json()
    if google_client_id and data.get("aud") != google_client_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google token audience mismatch",
        )
    email = data.get("email")
    email_verified = str(data.get("email_verified", "")).lower() == "true"
    if not email or not email_verified:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google account email is not verified",
        )
    return data


@router.post("/auth/magic-link")
async def request_magic_link(
    body: MagicLinkRequest,
    settings: Settings = Depends(get_app_settings),
    notifications: NotificationService = Depends(get_notifications),
) -> dict[str, Any]:
    token = create_magic_token(body.email, settings)
    magic_url = f"{settings.frontend_url.rstrip('/')}/auth/verify?token={token}"
    delivery = await notifications.send_magic_link(body.email, magic_url)

    response: dict[str, Any] = {
        "message": "Magic link sent if email is valid",
        "delivery": delivery.get("mode"),
    }
    if settings.environment != "production":
        response["dev_token"] = token
        response["magic_url"] = magic_url
    return response


@router.post("/auth/verify")
async def verify_magic_link(
    body: VerifyMagicLinkRequest,
    settings: Settings = Depends(get_app_settings),
    store: StoreProtocol = Depends(get_store),
) -> dict[str, Any]:
    payload = decode_token(body.token, settings, expected_purpose="magic_link")
    email = payload.get("email")
    if not email:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid magic token",
        )

    user = store.upsert_user(email=email, auth_provider="magic_link")
    access_token = create_access_token(user["id"], user["email"], settings)
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": user,
    }


@router.post("/auth/google")
async def google_auth(
    body: GoogleAuthRequest,
    settings: Settings = Depends(get_app_settings),
    store: StoreProtocol = Depends(get_store),
) -> dict[str, Any]:
    token_info = await verify_google_id_token(body.id_token, settings.google_client_id)
    user = store.upsert_user(email=token_info["email"], auth_provider="google")
    access_token = create_access_token(user["id"], user["email"], settings)
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": user,
    }


@router.get("/me")
async def get_me(
    current_user: dict[str, Any] = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
    store: StoreProtocol = Depends(get_store),
) -> dict[str, Any]:
    used_today = store.count_user_jobs_today(current_user["id"])
    return {
        "user": current_user,
        "builds_used_today": used_today,
        "builds_remaining_today": max(0, settings.max_builds_per_day - used_today),
        "max_builds_per_day": settings.max_builds_per_day,
    }


@router.delete("/me")
async def delete_me(
    current_user: dict[str, Any] = Depends(get_current_user),
    store: StoreProtocol = Depends(get_store),
    storage: StorageService = Depends(get_storage),
) -> dict[str, Any]:
    deleted_jobs = store.delete_user(current_user["id"])
    for job in deleted_jobs:
        zip_key = job.get("zip_key")
        if zip_key:
            storage.delete_object(zip_key)
    return {"deleted": True, "deleted_jobs_count": len(deleted_jobs)}
