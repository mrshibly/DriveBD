"""Road geometry densification, Bangladesh tag defaults, and DEM elevation smoothing."""

from dataclasses import dataclass
import numpy as np
from scipy.ndimage import uniform_filter1d
from shapely.geometry import LineString

from drivbd_worker.config import BD_ROAD_DEFAULTS
from drivbd_worker.dem_fetch import TerrainGrid, sample_elevation_m

_BRIDGE_TAG_VALUES = frozenset({"yes", "viaduct", "1"})
_BRIDGE_CLEARANCE_M = 1.5
_DENSIFY_STEP_M = 5.0
_SMOOTH_WINDOW = 5


@dataclass(frozen=True)
class ProcessedRoad:
    """Processed 3D road centerline with resolved Bangladesh lane, width, and surface metadata."""

    id: int
    highway: str
    width_m: float
    lanes: int
    speed_kph: int
    surface: str
    is_bridge: bool
    points_3d: list[tuple[float, float, float]]


def _densify_line(line: LineString, step_m: float = _DENSIFY_STEP_M) -> list[tuple[float, float]]:
    """Sample a 2D LineString at regular intervals along its length, preserving endpoints."""
    if line.length <= step_m:
        return [(float(coord[0]), float(coord[1])) for coord in line.coords]
    distances = np.arange(0.0, line.length, step_m)
    pts = [line.interpolate(float(d)) for d in distances]
    pts.append(line.interpolate(line.length))
    return [(float(p.x), float(p.y)) for p in pts]


def _smooth_elevations(z_raw: np.ndarray, is_bridge: bool) -> np.ndarray:
    """Level bridge decks between endpoints or smooth DEM spikes along terrain roads."""
    if is_bridge:
        # Keep bridge deck level between endpoints (+1.5m clearance)
        return np.linspace(z_raw[0], z_raw[-1], len(z_raw)) + _BRIDGE_CLEARANCE_M
    if len(z_raw) >= _SMOOTH_WINDOW:
        return uniform_filter1d(z_raw, size=_SMOOTH_WINDOW, mode="nearest")
    return z_raw


def process_roads(roads: list[dict], grid: TerrainGrid) -> list[ProcessedRoad]:
    """Resolve BD road defaults and sample smoothed 3D elevations from the terrain grid."""
    result: list[ProcessedRoad] = []
    for item in roads:
        tags = item["tags"]
        hw = tags.get("highway", "unclassified")
        defaults = BD_ROAD_DEFAULTS.get(hw, BD_ROAD_DEFAULTS["unclassified"])

        raw_lanes = str(tags.get("lanes", ""))
        lanes = int(raw_lanes) if raw_lanes.isascii() and raw_lanes.isdigit() else int(defaults["lanes"])
        width_m = float(defaults["width_m"])
        speed_kph = int(defaults["speed_kph"])
        surface = str(tags.get("surface", defaults["surface"]))
        is_bridge = tags.get("bridge") in _BRIDGE_TAG_VALUES

        pts_2d = _densify_line(item["geom"], step_m=_DENSIFY_STEP_M)
        if not pts_2d:
            continue
        z_raw = np.array([sample_elevation_m(grid, x, y) for x, y in pts_2d], dtype=np.float32)
        z_smooth = _smooth_elevations(z_raw, is_bridge=is_bridge)

        points_3d = [(float(x), float(y), float(z)) for (x, y), z in zip(pts_2d, z_smooth)]
        result.append(
            ProcessedRoad(
                id=item["id"],
                highway=hw,
                width_m=width_m,
                lanes=lanes,
                speed_kph=speed_kph,
                surface=surface,
                is_bridge=is_bridge,
                points_3d=points_3d,
            )
        )
    return result
