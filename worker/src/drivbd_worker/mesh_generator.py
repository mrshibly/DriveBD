"""Procedural 3D mesh generator for buildings and roadside props exported to Collada (.dae)."""

import math
from pathlib import Path
import numpy as np
import trimesh

from drivbd_worker.dem_fetch import TerrainGrid, sample_elevation_m
from drivbd_worker.road_processor import ProcessedRoad

_GUARDRAIL_HIGHWAYS = frozenset({"motorway", "trunk"})
_STREET_LIGHT_HIGHWAYS = frozenset({"motorway", "trunk", "primary"})
_PAVED_SURFACES = frozenset({"asphalt", "paved", "concrete"})
_PAVED_HIGHWAYS = frozenset({"motorway", "trunk", "primary", "secondary", "tertiary"})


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


def _export_mesh_list(meshes: list[trimesh.Trimesh], out_dae_path: Path) -> int:
    """Combine non-empty meshes and export as Collada (.dae), returning item count."""
    if not meshes:
        return 0
    combined = trimesh.util.concatenate(meshes)
    out_dae_path.parent.mkdir(parents=True, exist_ok=True)
    combined.export(str(out_dae_path))
    return len(meshes)


def _oriented_box(
    cx: float,
    cy: float,
    cz: float,
    length: float,
    width: float,
    height: float,
    dx: float,
    dy: float,
) -> trimesh.Trimesh:
    """Create a box oriented along (dx, dy) in XY and centered at (cx, cy, cz)."""
    box = trimesh.creation.box(extents=[length, width, height])
    angle = math.atan2(dy, dx)
    rot = trimesh.transformations.rotation_matrix(angle, [0.0, 0.0, 1.0])
    box.apply_transform(rot)
    box.apply_translation([cx, cy, cz])
    return box


def _sample_road_stations(
    points_3d: list[tuple[float, float, float]],
    spacing_m: float,
) -> list[tuple[float, float, float, float, float]]:
    """Sample (x, y, z, dx, dy) stations at regular spacing along a 3D polyline."""
    if len(points_3d) < 2:
        return []
    stations: list[tuple[float, float, float, float, float]] = []
    accum = spacing_m * 0.5
    for i in range(len(points_3d) - 1):
        x1, y1, z1 = points_3d[i]
        x2, y2, z2 = points_3d[i + 1]
        vx, vy = x2 - x1, y2 - y1
        seg_len = math.hypot(vx, vy)
        if seg_len < 1e-6:
            continue
        dx, dy = vx / seg_len, vy / seg_len
        pos = accum
        while pos <= seg_len:
            t = pos / seg_len
            stations.append((x1 + vx * t, y1 + vy * t, z1 + (z2 - z1) * t, dx, dy))
            pos += spacing_m
        accum = pos - seg_len
    return stations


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
    return _export_mesh_list(meshes, out_dae_path)


def export_trees_dae(
    tree_points: list[tuple[float, float]],
    grid: TerrainGrid,
    out_dae_path: Path,
) -> int:
    """Generate lightweight trunk+canopy trees at scattered (x, y) positions."""
    meshes: list[trimesh.Trimesh] = []
    for x, y in tree_points:
        base_z = sample_elevation_m(grid, x, y)
        trunk = trimesh.creation.cylinder(radius=0.25, height=3.0, sections=6)
        trunk.apply_translation([x, y, base_z + 1.5])
        canopy = trimesh.creation.cone(radius=2.0, height=4.5, sections=6)
        canopy.apply_translation([x, y, base_z + 2.5])
        meshes.append(trimesh.util.concatenate([trunk, canopy]))
    return _export_mesh_list(meshes, out_dae_path)


def export_guardrails_dae(
    roads: list[ProcessedRoad],
    grid: TerrainGrid,
    out_dae_path: Path,
) -> int:
    """Generate roadside guardrails along bridges and major highways."""
    del grid  # Elevations come from road.points_3d (already includes bridge clearance)
    meshes: list[trimesh.Trimesh] = []
    for road in roads:
        if not (road.is_bridge or road.highway in _GUARDRAIL_HIGHWAYS):
            continue
        offset = road.width_m / 2.0 + 0.35
        for i in range(len(road.points_3d) - 1):
            x1, y1, z1 = road.points_3d[i]
            x2, y2, z2 = road.points_3d[i + 1]
            vx, vy = x2 - x1, y2 - y1
            seg_len = math.hypot(vx, vy)
            if seg_len < 0.5:
                continue
            dx, dy = vx / seg_len, vy / seg_len
            mx, my, mz = (x1 + x2) / 2.0, (y1 + y2) / 2.0, (z1 + z2) / 2.0 + 0.45
            for sign in (-1.0, 1.0):
                gx = mx - dy * offset * sign
                gy = my + dx * offset * sign
                meshes.append(_oriented_box(gx, gy, mz, seg_len, 0.15, 0.75, dx, dy))
    return _export_mesh_list(meshes, out_dae_path)


def export_street_lights_dae(
    roads: list[ProcessedRoad],
    grid: TerrainGrid,
    out_dae_path: Path,
) -> int:
    """Generate street light poles along primary, trunk, and motorway roads."""
    meshes: list[trimesh.Trimesh] = []
    for road in roads:
        if road.highway not in _STREET_LIGHT_HIGHWAYS:
            continue
        offset = road.width_m / 2.0 + 0.8
        for x, y, _z, dx, dy in _sample_road_stations(road.points_3d, spacing_m=40.0):
            lx = x - dy * offset
            ly = y + dx * offset
            base_z = sample_elevation_m(grid, lx, ly)
            pole = trimesh.creation.cylinder(radius=0.12, height=7.0, sections=6)
            pole.apply_translation([lx, ly, base_z + 3.5])
            arm = _oriented_box(lx + dy * 0.6, ly - dx * 0.6, base_z + 6.9, 0.25, 1.4, 0.15, dx, dy)
            meshes.append(trimesh.util.concatenate([pole, arm]))
    return _export_mesh_list(meshes, out_dae_path)


def export_utility_poles_dae(
    roads: list[ProcessedRoad],
    grid: TerrainGrid,
    out_dae_path: Path,
) -> int:
    """Generate roadside utility poles with crossarms along roads."""
    meshes: list[trimesh.Trimesh] = []
    for road in roads:
        offset = -(road.width_m / 2.0 + 1.2)
        for x, y, _z, dx, dy in _sample_road_stations(road.points_3d, spacing_m=50.0):
            px = x - dy * offset
            py = y + dx * offset
            base_z = sample_elevation_m(grid, px, py)
            pole = trimesh.creation.cylinder(radius=0.14, height=8.0, sections=6)
            pole.apply_translation([px, py, base_z + 4.0])
            crossarm = _oriented_box(px, py, base_z + 7.4, 0.15, 1.8, 0.15, dx, dy)
            meshes.append(trimesh.util.concatenate([pole, crossarm]))
    return _export_mesh_list(meshes, out_dae_path)


def export_road_markings_dae(
    roads: list[ProcessedRoad],
    grid: TerrainGrid,
    out_dae_path: Path,
) -> int:
    """Generate dashed centerline markings on paved roads."""
    del grid  # Road elevations are already sampled and smoothed in road.points_3d
    meshes: list[trimesh.Trimesh] = []
    for road in roads:
        if not (road.surface in _PAVED_SURFACES or road.highway in _PAVED_HIGHWAYS):
            continue
        for x, y, z, dx, dy in _sample_road_stations(road.points_3d, spacing_m=8.0):
            meshes.append(_oriented_box(x, y, z + 0.03, 3.0, 0.15, 0.03, dx, dy))
    return _export_mesh_list(meshes, out_dae_path)
