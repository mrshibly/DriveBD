from pathlib import Path
import numpy as np
from shapely.geometry import Polygon
import trimesh
from drivbd_worker.dem_fetch import TerrainGrid
from drivbd_worker.mesh_generator import (
    _building_height_m,
    export_buildings_dae,
    export_guardrails_dae,
    export_road_markings_dae,
    export_street_lights_dae,
    export_trees_dae,
    export_utility_poles_dae,
)
from drivbd_worker.road_processor import ProcessedRoad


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


def test_export_roadside_and_tree_props_create_valid_daes(tmp_path: Path):
    elev = np.full((64, 64), 8.0, dtype=np.float32)
    grid = TerrainGrid(elevations_m=elev, size_px=64, meters_per_pixel=10.0, min_height_m=8.0, max_height_m=18.0)

    roads = [
        ProcessedRoad(
            id=10,
            highway="trunk",
            width_m=14.0,
            lanes=4,
            speed_kph=70,
            surface="asphalt",
            is_bridge=True,
            points_3d=[(0.0, 0.0, 9.5), (60.0, 0.0, 9.5), (120.0, 0.0, 9.5)],
        ),
        ProcessedRoad(
            id=11,
            highway="residential",
            width_m=4.5,
            lanes=1,
            speed_kph=25,
            surface="unpaved",
            is_bridge=False,
            points_3d=[(0.0, 30.0, 8.0), (80.0, 30.0, 8.0)],
        ),
    ]

    trees_dae = tmp_path / "trees.dae"
    assert export_trees_dae([(15.0, 15.0), (-20.0, -10.0)], grid, trees_dae) == 2
    assert trees_dae.exists() and trimesh.load(str(trees_dae)).bounds is not None

    guardrails_dae = tmp_path / "guardrails.dae"
    assert export_guardrails_dae(roads, grid, guardrails_dae) == 4  # 2 segments * 2 sides on trunk/bridge
    assert guardrails_dae.exists()

    lights_dae = tmp_path / "street_lights.dae"
    assert export_street_lights_dae(roads, grid, lights_dae) >= 2
    assert lights_dae.exists()

    poles_dae = tmp_path / "utility_poles.dae"
    assert export_utility_poles_dae(roads, grid, poles_dae) >= 2
    assert poles_dae.exists()

    markings_dae = tmp_path / "road_markings.dae"
    assert export_road_markings_dae(roads, grid, markings_dae) >= 10
    assert markings_dae.exists()

    # Empty/non-matching inputs return 0 and do not write files
    assert export_trees_dae([], grid, tmp_path / "no_trees.dae") == 0
    assert export_guardrails_dae([roads[1]], grid, tmp_path / "no_gr.dae") == 0
    assert export_street_lights_dae([roads[1]], grid, tmp_path / "no_sl.dae") == 0
    assert export_road_markings_dae([roads[1]], grid, tmp_path / "no_rm.dae") == 0
