"""Object storage service supporting Cloudflare R2 (S3) and local filesystem fallback."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import boto3
from botocore.config import Config as BotoConfig
from botocore.exceptions import ClientError

from drivbd_api.config import Settings
from drivbd_api.db import StoreProtocol


class StorageService:
    """Manage map zips and report screenshots in R2 or local filesystem."""

    def __init__(self, settings: Settings, s3_client: Any | None = None) -> None:
        self.settings = settings
        self.use_r2 = settings.is_r2_configured
        self.bucket = settings.r2_bucket or ""
        self.local_root = settings.local_storage_path.resolve()

        if s3_client is not None:
            self._s3 = s3_client
            self.use_r2 = True
        elif self.use_r2:
            self._s3 = boto3.client(
                "s3",
                endpoint_url=settings.r2_endpoint,
                aws_access_key_id=settings.r2_access_key_id,
                aws_secret_access_key=settings.r2_secret_access_key,
                region_name="auto",
                config=BotoConfig(signature_version="s3v4"),
            )
        else:
            self._s3 = None
            self.local_root.mkdir(parents=True, exist_ok=True)

    def _local_path(self, key: str) -> Path:
        clean = key.lstrip("/\\")
        target = (self.local_root / clean).resolve()
        if not target.is_relative_to(self.local_root):
            raise ValueError(f"Invalid storage key: {key}")
        return target

    def put_bytes(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> str:
        if self.use_r2:
            self._s3.put_object(
                Bucket=self.bucket,
                Key=key,
                Body=data,
                ContentType=content_type,
            )
        else:
            path = self._local_path(key)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        return key

    def get_bytes(self, key: str) -> bytes | None:
        if self.use_r2:
            try:
                resp = self._s3.get_object(Bucket=self.bucket, Key=key)
                return resp["Body"].read()
            except ClientError:
                return None
        path = self._local_path(key)
        if not path.is_file():
            return None
        return path.read_bytes()

    def exists(self, key: str) -> bool:
        if self.use_r2:
            try:
                self._s3.head_object(Bucket=self.bucket, Key=key)
                return True
            except ClientError:
                return False
        return self._local_path(key).is_file()

    def delete_object(self, key: str) -> None:
        if not key:
            return
        if self.use_r2:
            self._s3.delete_object(Bucket=self.bucket, Key=key)
        else:
            path = self._local_path(key)
            if path.is_file():
                path.unlink()

    def create_presigned_download_url(self, key: str, expires_in: int = 3600) -> str:
        if self.use_r2:
            return self._s3.generate_presigned_url(
                "get_object",
                Params={"Bucket": self.bucket, "Key": key},
                ExpiresIn=expires_in,
            )
        return f"local://{key}"

    def create_presigned_upload_url(
        self,
        key: str,
        expires_in: int = 3600,
        content_type: str = "application/octet-stream",
    ) -> str:
        if self.use_r2:
            return self._s3.generate_presigned_url(
                "put_object",
                Params={
                    "Bucket": self.bucket,
                    "Key": key,
                    "ContentType": content_type,
                },
                ExpiresIn=expires_in,
            )
        return f"local://{key}"

    def cleanup_expired_maps(
        self, store: StoreProtocol, now: datetime | None = None
    ) -> int:
        """Delete expired (>30-day) map objects from storage and their DB records."""
        expired_jobs = store.delete_expired_jobs(now=now)
        for job in expired_jobs:
            zip_key = job.get("zip_key")
            if zip_key:
                self.delete_object(zip_key)
        return len(expired_jobs)
