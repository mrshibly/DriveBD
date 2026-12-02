import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from shapely.geometry import LineString, Polygon

import drivbd_worker.queue_runner as qr_mod
from drivbd_worker.osm_fetch import OsmBundle
from drivbd_worker.queue_runner import PROGRESS_STEPS, WorkerRunner, run_job_once


def _sample_job_row(retry_count: int = 0) -> dict:
    return {
        "id": "job-123",
        "user_id": "user-1",
        "map_name": "dhaka_queue_test",
        "mode": "road",
        "corridor_half_width_m": 300,
        "geometry_json": {"type": "LineString", "coordinates": [[90.400, 23.750], [90.405, 23.752]]},
        "options_json": {"buildings": True, "trees": True},
        "terrain_source": "copernicus_glo30",
        "game_target": "beamng",
        "retry_count": retry_count,
    }


def _mock_pipeline(monkeypatch: pytest.MonkeyPatch) -> None:
    bundle = OsmBundle(
        roads=[{"id": 1, "geom": LineString([(-20.0, 0.0), (20.0, 0.0)]), "tags": {"highway": "primary"}}],
        buildings=[
            {
                "id": 2,
                "geom": Polygon([(10, 10), (20, 10), (20, 20), (10, 20), (10, 10)]),
                "tags": {"building": "yes"},
            }
        ],
        trees=[],
        barriers=[],
        water=[],
    )
    monkeypatch.setattr(qr_mod, "fetch_osm_bundle", lambda region, cache_dir: bundle)
    monkeypatch.setattr(qr_mod, "download_copernicus_dem", lambda region, cache_dir: None)


def test_run_job_once_reports_all_steps_and_stores_locally(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _mock_pipeline(monkeypatch)
    seen_steps: list[str] = []

    result = run_job_once(
        _sample_job_row(),
        work_root=tmp_path,
        storage_client=None,
        on_progress=seen_steps.append,
    )

    assert tuple(seen_steps) == PROGRESS_STEPS
    assert result["status"] == "completed"
    assert result["zip_key"] == "jobs/job-123/dhaka_queue_test.zip"
    assert result["zip_size_bytes"] > 0
    assert (result["expires_at"] - result["completed_at"]).days == 30
    assert (tmp_path / "storage" / result["zip_key"]).exists()


def test_run_job_once_uploads_to_s3_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _mock_pipeline(monkeypatch)
    s3_mock = MagicMock()

    result = run_job_once(
        _sample_job_row(),
        work_root=tmp_path,
        storage_client=s3_mock,
        s3_bucket="my-bucket",
    )

    s3_mock.upload_file.assert_called_once()
    args = s3_mock.upload_file.call_args[0]
    assert args[1] == "my-bucket"
    assert args[2] == result["zip_key"]


class _FakeCursor:
    def __init__(self, row_to_return, executed: list[tuple[str, tuple | None]]):
        self._row = row_to_return
        self._executed = executed
        self.description = [
            SimpleNamespace(name="id"),
            SimpleNamespace(name="user_id"),
            SimpleNamespace(name="map_name"),
            SimpleNamespace(name="mode"),
            SimpleNamespace(name="corridor_half_width_m"),
            SimpleNamespace(name="geometry_json"),
            SimpleNamespace(name="options_json"),
            SimpleNamespace(name="terrain_source"),
            SimpleNamespace(name="game_target"),
            SimpleNamespace(name="retry_count"),
        ]
        # Support tuple-unpacking `desc[0]` in claim_next_job
        self.description = [(col,) for col in (
            "id",
            "user_id",
            "map_name",
            "mode",
            "corridor_half_width_m",
            "geometry_json",
            "options_json",
            "terrain_source",
            "game_target",
            "retry_count",
        )]

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql: str, params=None):
        self._executed.append((sql.strip(), params))

    def fetchone(self):
        return self._row


class _FakeConn:
    def __init__(self, row_to_return, executed: list[tuple[str, tuple | None]]):
        self._row = row_to_return
        self._executed = executed
        self.committed = False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def cursor(self):
        return _FakeCursor(self._row, self._executed)

    def commit(self):
        self.committed = True


def test_worker_runner_retries_once_then_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    executed: list[tuple[str, tuple | None]] = []
    job = _sample_job_row(retry_count=0)
    row_tuple = (
        job["id"],
        job["user_id"],
        job["map_name"],
        job["mode"],
        job["corridor_half_width_m"],
        job["geometry_json"],
        job["options_json"],
        job["terrain_source"],
        job["game_target"],
        0,
    )

    def fake_run_job_once(*args, **kwargs):
        raise RuntimeError("Overpass timeout")

    monkeypatch.setattr(qr_mod, "run_job_once", fake_run_job_once)

    runner = WorkerRunner(
        dsn="postgresql://unused",
        work_root=tmp_path,
        max_concurrency=2,
        conn_factory=lambda: _FakeConn(row_tuple, executed),
    )

    assert runner.process_one() is True
    sqls = [s for s, _ in executed]
    assert any("FOR UPDATE SKIP LOCKED" in s for s in sqls)
    assert any("status = 'retrying'" in s for s in sqls)
    assert any("status = 'queued'" in s and "retry_count = retry_count + 1" in s for s in sqls)

    # Second failure with retry_count=1 must mark failed
    executed.clear()
    row_tuple_retry1 = row_tuple[:-1] + (1,)
    runner2 = WorkerRunner(
        dsn="postgresql://unused",
        work_root=tmp_path,
        max_concurrency=2,
        conn_factory=lambda: _FakeConn(row_tuple_retry1, executed),
    )
    assert runner2.process_one() is True
    sqls2 = [s for s, _ in executed]
    assert any("status = 'failed'" in s for s in sqls2)


def test_worker_runner_empty_queue_returns_false(tmp_path: Path):
    executed: list[tuple[str, tuple | None]] = []
    runner = WorkerRunner(
        dsn="postgresql://unused",
        work_root=tmp_path,
        conn_factory=lambda: _FakeConn(None, executed),
    )
    assert runner.process_one() is False
