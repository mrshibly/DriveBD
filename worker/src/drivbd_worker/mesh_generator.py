"""Procedural 3D mesh generator for buildings exported to Collada (.dae)."""

from pathlib import Path
import trimesh
from drivbd_worker.dem_fetch import TerrainGrid, sample_elevation_m


def _building_height_m(tags: dict) -> float:
    """Resolve building extrusion height in meters from OSM tags or Dhaka 3-floor default."""
    if "height" in tags:
        try:
            return max(3.0, float(str(tags["height"]).replace("m", "").strip()))
        except ValueError:
            pass
    if "building:levels" in tags:
        try:
            return max(3.0, float(tags["building:levels"]) * 3.2)
        except ValueError:
            pass
    return 9.6  # 3 floors default for urban Bangladesh


def export_buildings_dae(buildings: list[dict], grid: TerrainGrid, out_dae_path: Path) -> int:
    """Extrude building footprints onto terrain elevation and export combined Collada DAE."""
    meshes: list[trimesh.Trimesh] = []
    for b in buildings:
        poly = b["geom"]
        if poly is None or poly.is_empty or poly.area <= 0:
            continue
        height = _building_height_m(b.get("tags", {}))
        cx, cy = poly.centroid.x, poly.centroid.y
        base_z = sample_elevation_m(grid, cx, cy) - 0.5  # sink 0.5m into slope
        try:
            mesh = trimesh.creation.extrude_polygon(poly, height=height)
            mesh.apply_translation([0.0, 0.0, base_z])
            meshes.append(mesh)
        except Exception:
            continue

    if not meshes:
        return 0

    combined = trimesh.util.concatenate(meshes)
    out_dae_path.parent.mkdir(parents=True, exist_ok=True)
    combined.export(str(out_dae_path))
    return len(meshes)
