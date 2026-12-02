"""ESA WorldCover-style terrain surface masks and procedural tree scatter."""

from dataclasses import dataclass
from pathlib import Path
import numpy as np
from PIL import Image
import rasterio
from rasterio.features import rasterize
from shapely.geometry import Point
from shapely.ops import unary_union
from shapely.prepared import prep

from drivbd_worker.config import BD_ROAD_DEFAULTS
from drivbd_worker.geometry import ProjectedRegion


@dataclass(frozen=True)
class LandCoverSummary:
    """Generated land cover masks and scattered tree coordinates."""

    grass_mask_path: Path
    urban_mask_path: Path
    water_mask_path: Path
    trees_mask_path: Path
    tree_points: list[tuple[float, float]]
    water_coverage_ratio: float
    urban_coverage_ratio: float
    tree_coverage_ratio: float


def _rasterize_mask(
    geoms: list,
    size_px: int,
    transform,
) -> np.ndarray:
    """Rasterize Shapely geometries into a uint8 mask (0 or 255)."""
    valid = [g for g in geoms if g is not None and not g.is_empty]
    if not valid:
        return np.zeros((size_px, size_px), dtype=np.uint8)
    return rasterize(
        [(g, 255) for g in valid],
        out_shape=(size_px, size_px),
        transform=transform,
        fill=0,
        dtype=np.uint8,
    )


def _save_mask(mask: np.ndarray, path: Path) -> Path:
    """Write an 8-bit grayscale mask PNG to disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(mask, mode="L").save(path)
    return path


def _scatter_trees(
    region: ProjectedRegion,
    exclusion_geoms: list,
    osm_trees: list[tuple[float, float]],
    max_trees: int,
) -> list[tuple[float, float]]:
    """Generate deterministic tree (x, y) coordinates outside roads, water, and buildings."""
    exclusion = unary_union([g for g in exclusion_geoms if g is not None and not g.is_empty]) if exclusion_geoms else None
    prep_excl = prep(exclusion) if exclusion is not None and not exclusion.is_empty else None
    prep_region = prep(region.region_utm)

    points: list[tuple[float, float]] = []
    for tx, ty in osm_trees:
        pt = Point(tx, ty)
        if prep_region.contains(pt) and (prep_excl is None or not prep_excl.contains(pt)):
            points.append((float(tx), float(ty)))

    minx, miny, maxx, maxy = region.region_utm.bounds
    rng = np.random.default_rng(42)
    attempts = 0
    max_attempts = max_trees * 12
    while len(points) < max_trees and attempts < max_attempts:
        attempts += 1
        x = float(rng.uniform(minx, maxx))
        y = float(rng.uniform(miny, maxy))
        pt = Point(x, y)
        if prep_region.contains(pt) and (prep_excl is None or not prep_excl.contains(pt)):
            points.append((x, y))

    return points


def generate_landcover_masks(
    region: ProjectedRegion,
    osm_water: list[dict],
    size_px: int,
    out_dir: Path,
    roads: list[dict] | None = None,
    buildings: list[dict] | None = None,
    osm_trees: list[tuple[float, float]] | None = None,
    include_trees: bool = True,
) -> LandCoverSummary:
    """Generate grass/urban/water/trees surface masks and tree scatter coordinates."""
    minx, miny, maxx, maxy = region.region_utm.bounds
    half_span = max(abs(minx), abs(maxx), abs(miny), abs(maxy), 256.0)
    span_m = 2.0 * half_span
    meters_per_pixel = span_m / size_px
    transform = rasterio.transform.from_origin(-half_span, half_span, meters_per_pixel, meters_per_pixel)

    water_geoms = [w["geom"] for w in osm_water if w.get("geom") is not None]
    building_geoms = [b["geom"].buffer(2.0) for b in (buildings or []) if b.get("geom") is not None]

    road_geoms = []
    for r in roads or []:
        geom = r.get("geom")
        if geom is None:
            continue
        hw = r.get("tags", {}).get("highway", "unclassified")
        width_m = float(BD_ROAD_DEFAULTS.get(hw, BD_ROAD_DEFAULTS["unclassified"])["width_m"])
        road_geoms.append(geom.buffer(width_m / 2.0 + 2.0))

    water_mask = _rasterize_mask(water_geoms, size_px, transform)
    urban_mask = _rasterize_mask(building_geoms + road_geoms, size_px, transform)
    # Water takes precedence over urban/grass
    urban_mask = np.where(water_mask > 0, 0, urban_mask).astype(np.uint8)
    grass_mask = np.where((water_mask == 0) & (urban_mask == 0), 255, 0).astype(np.uint8)

    tree_points: list[tuple[float, float]] = []
    if include_trees:
        target_count = min(250, max(20, int(max(region.area_km2, 0.2) * 60)))
        tree_points = _scatter_trees(
            region=region,
            exclusion_geoms=water_geoms + building_geoms + road_geoms,
            osm_trees=osm_trees or [],
            max_trees=target_count,
        )
    tree_geoms = [Point(x, y).buffer(3.0) for x, y in tree_points]
    trees_mask = _rasterize_mask(tree_geoms, size_px, transform)

    out_dir.mkdir(parents=True, exist_ok=True)
    water_path = _save_mask(water_mask, out_dir / "water_mask.png")
    urban_path = _save_mask(urban_mask, out_dir / "urban_mask.png")
    grass_path = _save_mask(grass_mask, out_dir / "grass_mask.png")
    trees_path = _save_mask(trees_mask, out_dir / "trees_mask.png")

    total_px = float(size_px * size_px)
    return LandCoverSummary(
        grass_mask_path=grass_path,
        urban_mask_path=urban_path,
        water_mask_path=water_path,
        trees_mask_path=trees_path,
        tree_points=tree_points,
        water_coverage_ratio=float(np.count_nonzero(water_mask)) / total_px,
        urban_coverage_ratio=float(np.count_nonzero(urban_mask)) / total_px,
        tree_coverage_ratio=float(np.count_nonzero(trees_mask)) / total_px,
    )
