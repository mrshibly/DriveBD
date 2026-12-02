import numpy as np
import pytest
from shapely.geometry import LineString

from drivbd_worker.dem_fetch import TerrainGrid
from drivbd_worker.road_processor import ProcessedRoad, process_roads


def test_process_roads_applies_bd_defaults_and_smooths_spikes():
    elev = np.full((128, 128), 10.0, dtype=np.float32)
    elev[64, 64] = 45.0  # synthetic DEM spike
    grid = TerrainGrid(
        elevations_m=elev,
        size_px=128,
        meters_per_pixel=4.0,
        min_height_m=10.0,
        max_height_m=45.0,
    )

    raw_roads = [
        {
            "id": 101,
            "geom": LineString([(-40.0, 0.0), (0.0, 0.0), (40.0, 0.0)]),
            "tags": {"highway": "primary"},
        }
    ]
    processed = process_roads(raw_roads, grid)
    assert len(processed) == 1
    road = processed[0]
    assert isinstance(road, ProcessedRoad)
    assert road.id == 101
    assert road.highway == "primary"
    assert road.width_m == 9.0
    assert road.lanes == 2
    assert road.speed_kph == 60
    assert road.surface == "asphalt"
    assert road.is_bridge is False
    zs = [p[2] for p in road.points_3d]
    assert max(zs) < 30.0  # spike smoothed


def test_process_roads_bridge_levels_deck_with_clearance():
    elev = np.full((128, 128), 10.0, dtype=np.float32)
    # Ramp right half endpoint up to 14m, and carve a deep river dip at the center
    elev[:, 74:] = 14.0
    elev[:, 60:68] = 2.0
    grid = TerrainGrid(
        elevations_m=elev,
        size_px=128,
        meters_per_pixel=4.0,
        min_height_m=2.0,
        max_height_m=14.0,
    )

    raw_roads = [
        {
            "id": 202,
            "geom": LineString([(-40.0, 0.0), (0.0, 0.0), (40.0, 0.0)]),
            "tags": {"highway": "secondary", "bridge": "yes"},
        }
    ]
    processed = process_roads(raw_roads, grid)
    assert len(processed) == 1
    road = processed[0]
    assert road.is_bridge is True
    zs = [p[2] for p in road.points_3d]
    assert len(zs) >= 5
    # Deck spans linearly from start (10.0 + 1.5) to end (14.0 + 1.5), ignoring the 2m dip
    assert zs[0] == pytest.approx(11.5)
    assert zs[-1] == pytest.approx(15.5)
    expected = np.linspace(11.5, 15.5, len(zs))
    assert np.allclose(zs, expected, atol=1e-5)


def test_process_roads_short_segment_and_tag_overrides():
    elev = np.full((128, 128), 8.0, dtype=np.float32)
    grid = TerrainGrid(
        elevations_m=elev,
        size_px=128,
        meters_per_pixel=4.0,
        min_height_m=8.0,
        max_height_m=8.0,
    )

    raw_roads = [
        {
            "id": 303,
            "geom": LineString([(0.0, 0.0), (4.0, 0.0)]),
            "tags": {"highway": "track", "lanes": "3", "surface": "gravel"},
        }
    ]
    processed = process_roads(raw_roads, grid)
    assert len(processed) == 1
    road = processed[0]
    assert road.highway == "track"
    assert road.width_m == 4.0  # unclassified fallback
    assert road.lanes == 3  # explicit OSM override
    assert road.speed_kph == 25
    assert road.surface == "gravel"
    assert road.is_bridge is False
    assert road.points_3d == [(0.0, 0.0, 8.0), (4.0, 0.0, 8.0)]
