"""PostgreSQL job queue runner with FOR UPDATE SKIP LOCKED, retry, and S3/local upload."""

from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import threading
from typing import Any, Callable

import boto3
import psycopg

from drivbd_worker.beamng_exporter import export_beamng_level
from drivbd_worker.config import BuildJobSpec
from drivbd_worker.dem_fetch import build_terrain_grid, download_copernicus_dem
from drivbd_worker.geometry import prepare_region
from drivbd_worker.landcover_fetch import generate_landcover_masks
from drivbd_worker.osm_fetch import fetch_osm_bundle
from drivbd_worker.packager import package_level_zip
from drivbd_worker.road_processor import process_roads

PROGRESS_STEPS = (
    "osm",
    "dem",
    "landcover",
    "roads",
    "meshes",
    "export",
    "package",
    "upload",
)


def _parse_json_field(value: Any) -> dict[str, Any]:
    """Decode a JSONB dict or raw JSON string into a Python dict."""
    if isinstance(value, str):
        return json.loads(value)
    if isinstance(value, dict):
        return value
    return {}


def _default_s3_client() -> Any | None:
    """Create a boto3 S3/R2 client when S3_BUCKET is configured in environment."""
    if not os.environ.get("S3_BUCKET"):
        return None
    endpoint_url = os.environ.get("S3_ENDPOINT_URL") or None
    return boto3.client("s3", endpoint_url=endpoint_url)


def _upload_zip(
    zip_path: Path,
    zip_key: str,
    work_root: Path,
    storage_client: Any | None,
    s3_bucket: str | None,
) -> None:
    """Upload the packaged zip to S3/R2 or persist it under local work_root/storage."""
    client = storage_client if storage_client is not None else _default_s3_client()
    bucket = s3_bucket or os.environ.get("S3_BUCKET", "drivbd-maps")
    if client is not None:
        client.upload_file(str(zip_path), bucket, zip_key)
        return

    dest = work_root / "storage" / zip_key
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(zip_path, dest)


def run_job_once(
    job_row: dict[str, Any],
    work_root: Path,
    storage_client: Any | None = None,
    on_progress: Callable[[str], None] | None = None,
    s3_bucket: str | None = None,
) -> dict[str, Any]:
    """Execute the full DrivBD build pipeline for a single job row and return completion metadata."""
    def report(step: str) -> None:
        if on_progress is not None:
            on_progress(step)

    job_id = str(job_row["id"])
    spec = BuildJobSpec(
        map_name=job_row["map_name"],
        mode=job_row["mode"],
        corridor_half_width_m=int(job_row.get("corridor_half_width_m", 300)),
        geometry=_parse_json_field(job_row["geometry_json"]),
        options=_parse_json_field(job_row.get("options_json")),
        terrain_source=job_row.get("terrain_source", "copernicus_glo30"),
        game_target=job_row.get("game_target", "beamng"),
    )

    job_dir = work_root / job_id
    cache_dir = job_dir / "cache" / spec.map_name
    heightmap_path = job_dir / "heightmap.png"

    report("osm")
    region = prepare_region(spec)
    osm = fetch_osm_bundle(region, cache_dir=cache_dir)

    report("dem")
    dem_path = download_copernicus_dem(region, cache_dir=cache_dir)
    grid = build_terrain_grid(region, dem_tif_path=dem_path, out_png_path=heightmap_path)

    report("landcover")
    landcover = generate_landcover_masks(
        region,
        osm.water,
        size_px=grid.size_px,
        out_dir=cache_dir / "landcover",
        roads=osm.roads,
        buildings=osm.buildings,
        osm_trees=osm.trees,
        include_trees=spec.options.trees,
    )

    report("roads")
    roads = process_roads(osm.roads, grid)

    report("meshes")
    report("export")
    level_dir = export_beamng_level(
        spec,
        region,
        grid,
        roads,
        osm.buildings,
        out_root=job_dir,
        tree_points=landcover.tree_points,
        heightmap_path=heightmap_path,
        landcover=landcover,
    )

    report("package")
    zip_path = package_level_zip(level_dir, spec.map_name, job_dir / f"{spec.map_name}.zip")
    zip_size_bytes = zip_path.stat().st_size
    zip_key = f"jobs/{job_id}/{spec.map_name}.zip"

    report("upload")
    _upload_zip(zip_path, zip_key, work_root, storage_client, s3_bucket)

    completed_at = datetime.now(timezone.utc)
    expires_at = completed_at + timedelta(days=30)
    log_summary = (
        f"Built {spec.map_name}: {len(roads)} roads, {len(osm.buildings)} buildings, "
        f"{len(landcover.tree_points)} trees, {zip_size_bytes} bytes."
    )
    return {
        "job_id": job_id,
        "status": "completed",
        "progress_step": "completed",
        "zip_key": zip_key,
        "zip_size_bytes": zip_size_bytes,
        "completed_at": completed_at,
        "expires_at": expires_at,
        "log_summary": log_summary,
    }


class WorkerRunner:
    """PostgreSQL polling worker with FOR UPDATE SKIP LOCKED and bounded concurrency."""

    def __init__(
        self,
        dsn: str,
        work_root: Path,
        max_concurrency: int = 2,
        poll_interval_s: float = 2.0,
        storage_client: Any | None = None,
        s3_bucket: str | None = None,
        conn_factory: Callable[[], Any] | None = None,
    ) -> None:
        self.dsn = dsn
        self.work_root = work_root
        self.max_concurrency = max(1, max_concurrency)
        self.poll_interval_s = poll_interval_s
        self.storage_client = storage_client
        self.s3_bucket = s3_bucket
        self._conn_factory = conn_factory or (lambda: psycopg.connect(self.dsn))

    def claim_next_job(self) -> dict[str, Any] | None:
        """Atomically claim the oldest queued job using FOR UPDATE SKIP LOCKED."""
        with self._conn_factory() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, user_id, map_name, mode, corridor_half_width_m,
                           geometry_json, options_json, terrain_source, game_target, retry_count
                    FROM jobs
                    WHERE status = 'queued'
                    ORDER BY created_at ASC
                    LIMIT 1
                    FOR UPDATE SKIP LOCKED
                    """
                )
                row = cur.fetchone()
                if row is None:
                    conn.commit()
                    return None
                columns = [desc[0] for desc in cur.description]
                job = dict(zip(columns, row))
                cur.execute(
                    """
                    UPDATE jobs
                    SET status = 'running', started_at = NOW(), progress_step = 'osm'
                    WHERE id = %s
                    """,
                    (job["id"],),
                )
            conn.commit()
            return job

    def update_progress(self, job_id: str, step: str) -> None:
        """Persist the current pipeline progress_step for a running job."""
        with self._conn_factory() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE jobs SET progress_step = %s WHERE id = %s",
                    (step, job_id),
                )
            conn.commit()

    def mark_completed(self, job_id: str, result: dict[str, Any]) -> None:
        """Mark a job completed with zip metadata and 30-day expires_at."""
        with self._conn_factory() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE jobs
                    SET status = 'completed',
                        progress_step = 'completed',
                        zip_key = %s,
                        zip_size_bytes = %s,
                        completed_at = %s,
                        expires_at = %s,
                        log_summary = %s,
                        error_message = NULL
                    WHERE id = %s
                    """,
                    (
                        result["zip_key"],
                        result["zip_size_bytes"],
                        result["completed_at"],
                        result["expires_at"],
                        result["log_summary"],
                        job_id,
                    ),
                )
            conn.commit()

    def mark_failure(self, job_id: str, retry_count: int, error_message: str) -> str:
        """Retry once (retrying -> queued) when retry_count == 0, else mark failed."""
        truncated = error_message[:1000]
        with self._conn_factory() as conn:
            with conn.cursor() as cur:
                if retry_count == 0:
                    cur.execute(
                        "UPDATE jobs SET status = 'retrying', error_message = %s WHERE id = %s",
                        (truncated, job_id),
                    )
                    cur.execute(
                        """
                        UPDATE jobs
                        SET status = 'queued',
                            retry_count = retry_count + 1,
                            progress_step = 'queued',
                            error_message = %s
                        WHERE id = %s
                        """,
                        (truncated, job_id),
                    )
                    next_status = "queued"
                else:
                    cur.execute(
                        """
                        UPDATE jobs
                        SET status = 'failed',
                            progress_step = 'failed',
                            error_message = %s
                        WHERE id = %s
                        """,
                        (truncated, job_id),
                    )
                    next_status = "failed"
            conn.commit()
        return next_status

    def _execute_claimed_job(self, job: dict[str, Any]) -> str:
        """Run a claimed job and persist completion or failure/retry state."""
        job_id = str(job["id"])
        retry_count = int(job.get("retry_count", 0))
        try:
            result = run_job_once(
                job,
                work_root=self.work_root,
                storage_client=self.storage_client,
                on_progress=lambda step: self.update_progress(job_id, step),
                s3_bucket=self.s3_bucket,
            )
            self.mark_completed(job_id, result)
            return "completed"
        except Exception as exc:
            return self.mark_failure(job_id, retry_count, str(exc))

    def process_one(self) -> bool:
        """Claim and process a single queued job synchronously; return False if queue is empty."""
        job = self.claim_next_job()
        if job is None:
            return False
        self._execute_claimed_job(job)
        return True

    def run_forever(self, stop_event: threading.Event | None = None) -> None:
        """Poll for jobs and execute up to max_concurrency in parallel until stopped."""
        stop = stop_event or threading.Event()
        active: set[Future[str]] = set()
        with ThreadPoolExecutor(max_workers=self.max_concurrency) as pool:
            while not stop.is_set():
                active = {f for f in active if not f.done()}
                claimed_any = False
                while len(active) < self.max_concurrency and not stop.is_set():
                    job = self.claim_next_job()
                    if job is None:
                        break
                    claimed_any = True
                    active.add(pool.submit(self._execute_claimed_job, job))
                if not claimed_any:
                    stop.wait(self.poll_interval_s)
            for fut in active:
                fut.result()
