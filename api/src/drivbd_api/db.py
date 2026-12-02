"""Database repository interface with Postgres and InMemory implementations."""

from __future__ import annotations

import copy
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


def _utc_now(now: datetime | None = None) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    if now.tzinfo is None:
        return now.replace(tzinfo=timezone.utc)
    return now.astimezone(timezone.utc)


def _default_schema_path() -> Path:
    # api/src/drivbd_api/db.py -> repo_root/shared/schema.sql
    return Path(__file__).resolve().parents[3] / "shared" / "schema.sql"


@runtime_checkable
class StoreProtocol(Protocol):
    """Repository interface for users, jobs, and reports."""

    def ensure_schema(self) -> None: ...

    def upsert_user(self, email: str, auth_provider: str = "magic_link") -> dict[str, Any]: ...

    def get_user(self, user_id: str) -> dict[str, Any] | None: ...

    def get_user_by_email(self, email: str) -> dict[str, Any] | None: ...

    def delete_user(self, user_id: str) -> list[dict[str, Any]]: ...

    def create_job(self, job: dict[str, Any]) -> dict[str, Any]: ...

    def get_job(self, job_id: str) -> dict[str, Any] | None: ...

    def list_jobs(self, user_id: str, limit: int = 50) -> list[dict[str, Any]]: ...

    def delete_job(self, job_id: str, user_id: str) -> dict[str, Any] | None: ...

    def count_user_jobs_today(self, user_id: str, now: datetime | None = None) -> int: ...

    def update_job_status(
        self, job_id: str, status: str, **fields: Any
    ) -> dict[str, Any] | None: ...

    def list_expired_jobs(self, now: datetime | None = None) -> list[dict[str, Any]]: ...

    def delete_expired_jobs(self, now: datetime | None = None) -> list[dict[str, Any]]: ...

    def create_report(self, report: dict[str, Any]) -> dict[str, Any]: ...

    def list_reports(self, user_id: str) -> list[dict[str, Any]]: ...


class InMemoryStore:
    """In-memory repository for unit tests and zero-dependency local development."""

    def __init__(self) -> None:
        self.users: dict[str, dict[str, Any]] = {}
        self.users_by_email: dict[str, str] = {}
        self.jobs: dict[str, dict[str, Any]] = {}
        self.reports: dict[str, dict[str, Any]] = {}

    def ensure_schema(self) -> None:
        return None

    def upsert_user(self, email: str, auth_provider: str = "magic_link") -> dict[str, Any]:
        normalized = email.strip().lower()
        existing_id = self.users_by_email.get(normalized)
        if existing_id and existing_id in self.users:
            return copy.deepcopy(self.users[existing_id])

        user_id = f"usr_{uuid.uuid4().hex[:16]}"
        user = {
            "id": user_id,
            "email": normalized,
            "auth_provider": auth_provider,
            "created_at": _utc_now(),
        }
        self.users[user_id] = user
        self.users_by_email[normalized] = user_id
        return copy.deepcopy(user)

    def get_user(self, user_id: str) -> dict[str, Any] | None:
        user = self.users.get(user_id)
        return copy.deepcopy(user) if user else None

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        user_id = self.users_by_email.get(email.strip().lower())
        if not user_id:
            return None
        return self.get_user(user_id)

    def delete_user(self, user_id: str) -> list[dict[str, Any]]:
        user = self.users.pop(user_id, None)
        if user:
            self.users_by_email.pop(user["email"], None)

        user_jobs = [
            copy.deepcopy(self.jobs.pop(jid))
            for jid, j in list(self.jobs.items())
            if j["user_id"] == user_id
        ]
        for rid, r in list(self.reports.items()):
            if r["user_id"] == user_id:
                self.reports.pop(rid, None)
        return user_jobs

    def create_job(self, job: dict[str, Any]) -> dict[str, Any]:
        record = copy.deepcopy(job)
        record.setdefault("id", f"job_{uuid.uuid4().hex[:16]}")
        record.setdefault("terrain_source", "copernicus_glo30")
        record.setdefault("game_target", "beamng")
        record.setdefault("status", "queued")
        record.setdefault("progress_step", "queued")
        record.setdefault("retry_count", 0)
        record.setdefault("error_message", None)
        record.setdefault("zip_key", None)
        record.setdefault("zip_size_bytes", None)
        record.setdefault("log_summary", None)
        record.setdefault("created_at", _utc_now())
        record.setdefault("started_at", None)
        record.setdefault("completed_at", None)
        record.setdefault("expires_at", None)
        self.jobs[record["id"]] = record
        return copy.deepcopy(record)

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        job = self.jobs.get(job_id)
        return copy.deepcopy(job) if job else None

    def list_jobs(self, user_id: str, limit: int = 50) -> list[dict[str, Any]]:
        user_jobs = [j for j in self.jobs.values() if j["user_id"] == user_id]
        user_jobs.sort(key=lambda j: j["created_at"], reverse=True)
        return [copy.deepcopy(j) for j in user_jobs[:limit]]

    def delete_job(self, job_id: str, user_id: str) -> dict[str, Any] | None:
        job = self.jobs.get(job_id)
        if not job or job["user_id"] != user_id:
            return None
        return copy.deepcopy(self.jobs.pop(job_id))

    def count_user_jobs_today(self, user_id: str, now: datetime | None = None) -> int:
        ref = _utc_now(now)
        start_of_day = datetime(ref.year, ref.month, ref.day, tzinfo=timezone.utc)
        end_of_day = start_of_day + timedelta(days=1)
        count = 0
        for job in self.jobs.values():
            if job["user_id"] != user_id:
                continue
            if job["status"] == "failed":
                continue
            created = _utc_now(job["created_at"])
            if start_of_day <= created < end_of_day:
                count += 1
        return count

    def update_job_status(
        self, job_id: str, status: str, **fields: Any
    ) -> dict[str, Any] | None:
        job = self.jobs.get(job_id)
        if not job:
            return None
        job["status"] = status
        for key, value in fields.items():
            job[key] = value
        return copy.deepcopy(job)

    def list_expired_jobs(self, now: datetime | None = None) -> list[dict[str, Any]]:
        ref = _utc_now(now)
        expired = [
            copy.deepcopy(j)
            for j in self.jobs.values()
            if j.get("expires_at") is not None and _utc_now(j["expires_at"]) <= ref
        ]
        return expired

    def delete_expired_jobs(self, now: datetime | None = None) -> list[dict[str, Any]]:
        expired = self.list_expired_jobs(now)
        for job in expired:
            self.jobs.pop(job["id"], None)
        return expired

    def create_report(self, report: dict[str, Any]) -> dict[str, Any]:
        record = copy.deepcopy(report)
        record.setdefault("id", f"rep_{uuid.uuid4().hex[:16]}")
        record.setdefault("screenshot_keys_json", [])
        record.setdefault("created_at", _utc_now())
        self.reports[record["id"]] = record
        return copy.deepcopy(record)

    def list_reports(self, user_id: str) -> list[dict[str, Any]]:
        items = [r for r in self.reports.values() if r["user_id"] == user_id]
        items.sort(key=lambda r: r["created_at"], reverse=True)
        return [copy.deepcopy(r) for r in items]


class PostgresStore:
    """PostgreSQL repository backed by psycopg3 and shared/schema.sql."""

    def __init__(self, database_url: str, schema_path: Path | None = None) -> None:
        self.database_url = database_url
        self.schema_path = schema_path or _default_schema_path()

    def _connect(self) -> psycopg.Connection[dict[str, Any]]:
        return psycopg.connect(self.database_url, row_factory=dict_row)

    def ensure_schema(self) -> None:
        sql = self.schema_path.read_text(encoding="utf-8")
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(sql)
            conn.commit()

    def upsert_user(self, email: str, auth_provider: str = "magic_link") -> dict[str, Any]:
        normalized = email.strip().lower()
        user_id = f"usr_{uuid.uuid4().hex[:16]}"
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO users (id, email, auth_provider)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (email) DO UPDATE SET email = EXCLUDED.email
                    RETURNING id, email, auth_provider, created_at
                    """,
                    (user_id, normalized, auth_provider),
                )
                row = cur.fetchone()
            conn.commit()
        assert row is not None
        return dict(row)

    def get_user(self, user_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, email, auth_provider, created_at FROM users WHERE id = %s",
                    (user_id,),
                )
                row = cur.fetchone()
        return dict(row) if row else None

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, email, auth_provider, created_at FROM users WHERE email = %s",
                    (email.strip().lower(),),
                )
                row = cur.fetchone()
        return dict(row) if row else None

    def delete_user(self, user_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM jobs WHERE user_id = %s", (user_id,))
                jobs = [dict(r) for r in cur.fetchall()]
                cur.execute("DELETE FROM users WHERE id = %s", (user_id,))
            conn.commit()
        return jobs

    def create_job(self, job: dict[str, Any]) -> dict[str, Any]:
        job_id = job.get("id") or f"job_{uuid.uuid4().hex[:16]}"
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO jobs (
                        id, user_id, map_name, mode, corridor_half_width_m,
                        geometry_json, options_json, terrain_source, game_target,
                        status, progress_step, expires_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING *
                    """,
                    (
                        job_id,
                        job["user_id"],
                        job["map_name"],
                        job["mode"],
                        job.get("corridor_half_width_m", 300),
                        Jsonb(job["geometry_json"]),
                        Jsonb(job.get("options_json", {})),
                        job.get("terrain_source", "copernicus_glo30"),
                        job.get("game_target", "beamng"),
                        job.get("status", "queued"),
                        job.get("progress_step", "queued"),
                        job.get("expires_at"),
                    ),
                )
                row = cur.fetchone()
            conn.commit()
        assert row is not None
        return dict(row)

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM jobs WHERE id = %s", (job_id,))
                row = cur.fetchone()
        return dict(row) if row else None

    def list_jobs(self, user_id: str, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM jobs WHERE user_id = %s ORDER BY created_at DESC LIMIT %s",
                    (user_id, limit),
                )
                rows = cur.fetchall()
        return [dict(r) for r in rows]

    def delete_job(self, job_id: str, user_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM jobs WHERE id = %s AND user_id = %s RETURNING *",
                    (job_id, user_id),
                )
                row = cur.fetchone()
            conn.commit()
        return dict(row) if row else None

    def count_user_jobs_today(self, user_id: str, now: datetime | None = None) -> int:
        ref = _utc_now(now)
        start_of_day = datetime(ref.year, ref.month, ref.day, tzinfo=timezone.utc)
        end_of_day = start_of_day + timedelta(days=1)
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT COUNT(*) AS cnt
                    FROM jobs
                    WHERE user_id = %s
                      AND status != 'failed'
                      AND created_at >= %s
                      AND created_at < %s
                    """,
                    (user_id, start_of_day, end_of_day),
                )
                row = cur.fetchone()
        return int(row["cnt"]) if row else 0

    def update_job_status(
        self, job_id: str, status: str, **fields: Any
    ) -> dict[str, Any] | None:
        allowed_fields = {
            "progress_step",
            "retry_count",
            "error_message",
            "zip_key",
            "zip_size_bytes",
            "log_summary",
            "started_at",
            "completed_at",
            "expires_at",
        }
        assignments = ["status = %s"]
        values: list[Any] = [status]
        for key, value in fields.items():
            if key in allowed_fields:
                assignments.append(f"{key} = %s")
                values.append(value)
        values.append(job_id)

        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"UPDATE jobs SET {', '.join(assignments)} WHERE id = %s RETURNING *",
                    tuple(values),
                )
                row = cur.fetchone()
            conn.commit()
        return dict(row) if row else None

    def list_expired_jobs(self, now: datetime | None = None) -> list[dict[str, Any]]:
        ref = _utc_now(now)
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM jobs WHERE expires_at IS NOT NULL AND expires_at <= %s",
                    (ref,),
                )
                rows = cur.fetchall()
        return [dict(r) for r in rows]

    def delete_expired_jobs(self, now: datetime | None = None) -> list[dict[str, Any]]:
        ref = _utc_now(now)
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM jobs WHERE expires_at IS NOT NULL AND expires_at <= %s RETURNING *",
                    (ref,),
                )
                rows = cur.fetchall()
            conn.commit()
        return [dict(r) for r in rows]

    def create_report(self, report: dict[str, Any]) -> dict[str, Any]:
        report_id = report.get("id") or f"rep_{uuid.uuid4().hex[:16]}"
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO reports (id, user_id, job_id, category, description, screenshot_keys_json)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    RETURNING *
                    """,
                    (
                        report_id,
                        report["user_id"],
                        report.get("job_id"),
                        report["category"],
                        report["description"],
                        Jsonb(report.get("screenshot_keys_json", [])),
                    ),
                )
                row = cur.fetchone()
            conn.commit()
        assert row is not None
        return dict(row)

    def list_reports(self, user_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM reports WHERE user_id = %s ORDER BY created_at DESC",
                    (user_id,),
                )
                rows = cur.fetchall()
        return [dict(r) for r in rows]
