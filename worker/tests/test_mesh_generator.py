from pathlib import Path
import numpy as np
from shapely.geometry import Polygon
import trimesh
from drivbd_worker.dem_fetch import TerrainGrid
from drivbd_worker.mesh_generator import _building_height_m, export_buildings_dae


def test_export_buildings_dae_creates_valid_mesh(tmp_path: Path):
    elev = np.full((64, 64), 8.0, dtype=np.float32)
    grid = TerrainGrid(elevations_m=elev, size_px=64, meters_per_pixel=10.0, min_height_m=8.0, max_height_m=18.0)
    buildings = [
        {
            "id": 1,
            "geom": Polygon([(0, 0), (10, 0), (10, 12), (0, 12), (0, 0)]),
            "tags": {"building": "yes", "building:levels": "3"},
        }
    ]
    out_dae = tmp_path / "buildings.dae"
    count = export_buildings_dae(buildings, grid, out_dae)
    assert count == 1
    assert out_dae.exists()
    assert out_dae.stat().st_size > 100


def test_building_height_m_resolution():
    assert _building_height_m({"height": "15m"}) == 15.0
    assert _building_height_m({"height": "1.5"}) == 3.0
    assert _building_height_m({"building:levels": "4"}) == 12.8
    assert _building_height_m({"height": "bad", "building:levels": "bad"}) == 9.6
    assert _building_height_m({}) == 9.6


def test_export_buildings_dae_handles_multiple_and_invalid_polygons(tmp_path: Path):
    elev = np.full((64, 64), 8.0, dtype=np.float32)
    grid = TerrainGrid(elevations_m=elev, size_px=64, meters_per_pixel=10.0, min_height_m=8.0, max_height_m=18.0)
    buildings = [
        {
            "id": 1,
            "geom": Polygon([(0, 0), (10, 0), (10, 12), (0, 12), (0, 0)]),
            "tags": {"height": "16m"},
        },
        {
            "id": 2,
            "geom": Polygon(),  # empty polygon should be skipped cleanly
            "tags": {"building": "yes"},
        },
        {
            "id": 3,
            "geom": Polygon([(20, 0), (30, 0), (30, 10), (20, 10), (20, 0)]),
            "tags": {},
        },
    ]
    out_dae = tmp_path / "nested" / "buildings.dae"
    count = export_buildings_dae(buildings, grid, out_dae)
    assert count == 2
    assert out_dae.exists()
    loaded = trimesh.load(str(out_dae))
    # base_z = 8.0 - 0.5 = 7.5; tallest building is 16m -> max z = 23.5
    assert np.isclose(loaded.bounds[0][2], 7.5, atol=1e-4)
    assert np.isclose(loaded.bounds[1][2], 23.5, atol=1e-4)


def test_export_buildings_dae_returns_zero_when_empty(tmp_path: Path):
    elev = np.full((64, 64), 8.0, dtype=np.float32)
    grid = TerrainGrid(elevations_m=elev, size_px=64, meters_per_pixel=10.0, min_height_m=8.0, max_height_m=18.0)
    out_dae = tmp_path / "empty.dae"
    count = export_buildings_dae([], grid, out_dae)
    assert count == 0
    assert not out_dae.exists()
