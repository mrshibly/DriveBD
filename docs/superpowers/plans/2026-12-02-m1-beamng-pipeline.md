# M0/M1 Core BeamNG.drive Pipeline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the standalone Python worker (`worker/`) that converts a Bangladesh GeoJSON road or area into a ready-to-drive BeamNG.drive level `.zip` using OpenStreetMap, Copernicus GLO-30 DEM, and ESA WorldCover data.

**Architecture:** A modular pipeline where `geometry.py` validates size caps and projects WGS84 input to local UTM (EPSG:32645 / 32646 for Bangladesh), `osm_fetch.py` / `dem_fetch.py` / `landcover_fetch.py` acquire and cache geospatial inputs, `road_processor.py` and `mesh_generator.py` build smoothed road ribbons and 3D `.dae` (Collada) / `.obj` assets, and `beamng_exporter.py` + `packager.py` assemble a valid BeamNG level folder and zip it under 500 MB.

**Tech Stack:** Python 3.11+, `pydantic>=2.6`, `shapely>=2.0`, `pyproj>=3.6`, `numpy>=1.26`, `rasterio>=1.3`, `scipy>=1.12`, `osmnx>=1.9`, `trimesh>=4.0`, `Pillow>=10.2`, `httpx>=0.27`, `pytest>=8.0`.

## Global Constraints

- Max road length: `15 km`
- Max area: `6 km x 6 km (36 km²)`
- Road corridor half-width: default `300 m`, range `100 m` to `500 m`
- Max zip size: `500 MB`
- Map name: `[A-Za-z0-9_]+`
- Terrain source: Copernicus GLO-30 DEM (`~30 m` resolution)
- Land cover source: ESA WorldCover (`10 m` resolution)
- Coordinate system: Bangladesh spans UTM Zone 45N (`EPSG:32645`, west of 90°E) and UTM Zone 46N (`EPSG:32646`, east of 90°E). All metric geometry, heightmaps, and BeamNG world coordinates use the local UTM frame centered at `(0, 0, 0)`.

---

### Task 1: Project Scaffolding, Config & Job Schema

**Files:**
- Create: `worker/pyproject.toml`
- Create: `worker/src/drivbd_worker/__init__.py`
- Create: `worker/src/drivbd_worker/config.py`
- Create: `worker/tests/test_config.py`

**Interfaces:**
- Produces: `BuildOptions`, `BuildJobSpec`, `LIMITS` in `drivbd_worker.config`

- [ ] **Step 1: Create `worker/pyproject.toml` and package init**

```toml
[build-system]
requires = ["setuptools>=68.0"]
build-backend = "setuptools.build_meta"

[project]
name = "drivbd-worker"
version = "0.1.0"
description = "Bangladesh map builder pipeline for BeamNG.drive"
requires-python = ">=3.11"
dependencies = [
    "pydantic>=2.6",
    "shapely>=2.0",
    "pyproj>=3.6",
    "numpy>=1.26",
    "rasterio>=1.3",
    "scipy>=1.12",
    "osmnx>=1.9",
    "trimesh>=4.0",
    "Pillow>=10.2",
    "httpx>=0.27",
]

[project.optional-dependencies]
dev = ["pytest>=8.0", "pytest-cov>=5.0"]

[project.scripts]
drivbd-build = "drivbd_worker.cli:main"
```

- [ ] **Step 2: Write the failing test in `worker/tests/test_config.py`**

```python
import pytest
from pydantic import ValidationError
from drivbd_worker.config import BuildJobSpec, LIMITS


def test_valid_road_job_spec():
    spec = BuildJobSpec(
        map_name="hatirjheel_01",
        mode="road",
        corridor_half_width_m=300,
        geometry={
            "type": "LineString",
            "coordinates": [[90.398, 23.750], [90.415, 23.760]],
        },
    )
    assert spec.map_name == "hatirjheel_01"
    assert spec.options.buildings is True
    assert LIMITS.max_road_length_km == 15.0


def test_invalid_map_name_rejected():
    with pytest.raises(ValidationError):
        BuildJobSpec(
            map_name="bad-name!",
            mode="road",
            geometry={
                "type": "LineString",
                "coordinates": [[90.398, 23.750], [90.415, 23.760]],
            },
        )


def test_corridor_width_out_of_range_rejected():
    with pytest.raises(ValidationError):
        BuildJobSpec(
            map_name="dhaka_test",
            mode="road",
            corridor_half_width_m=50,
            geometry={
                "type": "LineString",
                "coordinates": [[90.398, 23.750], [90.415, 23.760]],
            },
        )
```

- [ ] **Step 3: Run test to verify it fails**

Run: `cd worker; pytest tests/test_config.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'drivbd_worker'`

- [ ] **Step 4: Implement `worker/src/drivbd_worker/__init__.py` and `worker/src/drivbd_worker/config.py`**

```python
from dataclasses import dataclass
from typing import Any, Literal
from pydantic import BaseModel, Field


@dataclass(frozen=True)
class Limits:
    max_road_length_km: float = 15.0
    max_area_km2: float = 36.0
    min_corridor_half_width_m: int = 100
    max_corridor_half_width_m: int = 500
    default_corridor_half_width_m: int = 300
    max_zip_bytes: int = 500 * 1024 * 1024


LIMITS = Limits()

# Bangladesh highway defaults when OSM tags are missing (widths in meters, speed in km/h)
BD_ROAD_DEFAULTS: dict[str, dict[str, float | int | str]] = {
    "motorway": {"lanes": 4, "width_m": 16.0, "speed_kph": 80, "surface": "asphalt"},
    "trunk": {"lanes": 4, "width_m": 14.0, "speed_kph": 70, "surface": "asphalt"},
    "primary": {"lanes": 2, "width_m": 9.0, "speed_kph": 60, "surface": "asphalt"},
    "secondary": {"lanes": 2, "width_m": 7.5, "speed_kph": 50, "surface": "asphalt"},
    "tertiary": {"lanes": 2, "width_m": 6.5, "speed_kph": 40, "surface": "asphalt"},
    "residential": {"lanes": 1, "width_m": 4.5, "speed_kph": 25, "surface": "asphalt"},
    "unclassified": {"lanes": 1, "width_m": 4.0, "speed_kph": 25, "surface": "paved"},
}


class BuildOptions(BaseModel):
    buildings: bool = True
    trees: bool = True
    guardrails: bool = True
    street_lights: bool = True
    utility_poles: bool = True
    road_markings: bool = True


class BuildJobSpec(BaseModel):
    map_name: str = Field(pattern=r"^[A-Za-z0-9_]{3,40}$")
    mode: Literal["road", "area"]
    corridor_half_width_m: int = Field(
        default=LIMITS.default_corridor_half_width_m,
        ge=LIMITS.min_corridor_half_width_m,
        le=LIMITS.max_corridor_half_width_m,
    )
    geometry: dict[str, Any]
    options: BuildOptions = Field(default_factory=BuildOptions)
    terrain_source: Literal["copernicus_glo30"] = "copernicus_glo30"
    game_target: Literal["beamng"] = "beamng"
```

- [ ] **Step 5: Install editable package and run tests**

Run: `cd worker; pip install -e ".[dev]"; pytest tests/test_config.py -v`
Expected: PASS (3 passed)

- [ ] **Step 6: Commit**

```bash
git add worker/pyproject.toml worker/src/drivbd_worker/__init__.py worker/src/drivbd_worker/config.py worker/tests/test_config.py
git commit -m "feat(worker): add project scaffolding, config limits, and job spec"
```

---

### Task 2: Geometry Validation, Size Caps & UTM Projection

**Files:**
- Create: `worker/src/drivbd_worker/geometry.py`
- Test: `worker/tests/test_geometry.py`

**Interfaces:**
- Consumes: `BuildJobSpec`, `LIMITS` from `drivbd_worker.config`
- Produces: `ProjectedRegion` dataclass (`utm_epsg: int`, `origin_utm: tuple[float, float]`, `bbox_wgs84: tuple[float, float, float, float]`, `region_utm: Polygon`, `length_km: float | None`, `area_km2: float`), `prepare_region(spec: BuildJobSpec) -> ProjectedRegion`, `wgs84_to_local(geom, utm_epsg, origin_utm)`

- [ ] **Step 1: Write the failing tests in `worker/tests/test_geometry.py`**

```python
import pytest
from drivbd_worker.config import BuildJobSpec
from drivbd_worker.geometry import GeometryLimitError, prepare_region


def test_dhaka_road_within_limit():
    spec = BuildJobSpec(
        map_name="dhaka_hatirjheel",
        mode="road",
        corridor_half_width_m=300,
        geometry={
            "type": "LineString",
            "coordinates": [[90.3980, 23.7500], [90.4150, 23.7580]],
        },
    )
    region = prepare_region(spec)
    assert region.utm_epsg == 32646
    assert 1.5 < region.length_km < 2.5
    assert region.area_km2 > 0
    assert region.region_utm.is_valid


def test_road_exceeding_15km_raises():
    spec = BuildJobSpec(
        map_name="too_long_road",
        mode="road",
        geometry={
            "type": "LineString",
            "coordinates": [[90.3500, 23.7000], [90.5500, 23.8500]],
        },
    )
    with pytest.raises(GeometryLimitError, match="15.0 km"):
        prepare_region(spec)


def test_area_exceeding_36km2_raises():
    # ~10km x 10km box in Dhaka
    spec = BuildJobSpec(
        map_name="too_big_area",
        mode="area",
        geometry={
            "type": "Polygon",
            "coordinates": [[
                [90.35, 23.70],
                [90.45, 23.70],
                [90.45, 23.80],
                [90.35, 23.80],
                [90.35, 23.70],
            ]],
        },
    )
    with pytest.raises(GeometryLimitError, match="36.0 km"):
        prepare_region(spec)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd worker; pytest tests/test_geometry.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'drivbd_worker.geometry'`

- [ ] **Step 3: Implement `worker/src/drivbd_worker/geometry.py`**

```python
from dataclasses import dataclass
from pyproj import Transformer
from shapely.geometry import LineString, Polygon, shape
from shapely.ops import transform

from drivbd_worker.config import BuildJobSpec, LIMITS


class GeometryLimitError(ValueError):
    """Raised when input geometry is invalid or exceeds PRD size caps."""


@dataclass(frozen=True)
class ProjectedRegion:
    utm_epsg: int
    origin_utm: tuple[float, float]
    bbox_wgs84: tuple[float, float, float, float]  # (min_lon, min_lat, max_lon, max_lat)
    region_utm: Polygon
    centerline_utm: LineString | None
    length_km: float | None
    area_km2: float


def choose_bd_utm_epsg(lon: float) -> int:
    return 32645 if lon < 90.0 else 32646


def wgs84_to_local(geom, utm_epsg: int, origin_utm: tuple[float, float]):
    transformer = Transformer.from_crs("EPSG:4326", f"EPSG:{utm_epsg}", always_xy=True)
    ox, oy = origin_utm

    def _fn(x, y, z=None):
        tx, ty = transformer.transform(x, y)
        return (tx - ox, ty - oy) if z is None else (tx - ox, ty - oy, z)

    return transform(_fn, geom)


def prepare_region(spec: BuildJobSpec) -> ProjectedRegion:
    geom_wgs84 = shape(spec.geometry)
    if not geom_wgs84.is_valid or geom_wgs84.is_empty:
        raise GeometryLimitError("Input geometry is empty or invalid.")

    centroid = geom_wgs84.centroid
    utm_epsg = choose_bd_utm_epsg(centroid.x)

    to_utm = Transformer.from_crs("EPSG:4326", f"EPSG:{utm_epsg}", always_xy=True).transform
    to_wgs = Transformer.from_crs(f"EPSG:{utm_epsg}", "EPSG:4326", always_xy=True).transform
    geom_utm = transform(to_utm, geom_wgs84)

    if spec.mode == "road":
        if not isinstance(geom_utm, LineString):
            raise GeometryLimitError("Road mode requires a LineString geometry.")
        length_km = geom_utm.length / 1000.0
        if length_km > LIMITS.max_road_length_km:
            raise GeometryLimitError(
                f"Road length {length_km:.2f} km exceeds limit of {LIMITS.max_road_length_km} km."
            )
        corridor_utm = geom_utm.buffer(spec.corridor_half_width_m, cap_style="round")
        center_utm = corridor_utm.centroid
        origin_utm = (center_utm.x, center_utm.y)
        local_region = transform(lambda x, y: (x - origin_utm[0], y - origin_utm[1]), corridor_utm)
        local_line = transform(lambda x, y: (x - origin_utm[0], y - origin_utm[1]), geom_utm)
        corridor_wgs = transform(to_wgs, corridor_utm)
        return ProjectedRegion(
            utm_epsg=utm_epsg,
            origin_utm=origin_utm,
            bbox_wgs84=corridor_wgs.bounds,
            region_utm=local_region,
            centerline_utm=local_line,
            length_km=length_km,
            area_km2=local_region.area / 1_000_000.0,
        )

    if not isinstance(geom_utm, Polygon):
        raise GeometryLimitError("Area mode requires a Polygon geometry.")
    area_km2 = geom_utm.area / 1_000_000.0
    if area_km2 > LIMITS.max_area_km2:
        raise GeometryLimitError(
            f"Area {area_km2:.2f} km² exceeds limit of {LIMITS.max_area_km2} km²."
        )
    center_utm = geom_utm.centroid
    origin_utm = (center_utm.x, center_utm.y)
    local_region = transform(lambda x, y: (x - origin_utm[0], y - origin_utm[1]), geom_utm)
    return ProjectedRegion(
        utm_epsg=utm_epsg,
        origin_utm=origin_utm,
        bbox_wgs84=geom_wgs84.bounds,
        region_utm=local_region,
        centerline_utm=None,
        length_km=None,
        area_km2=area_km2,
    )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd worker; pytest tests/test_geometry.py -v`
Expected: PASS (3 passed)

- [ ] **Step 5: Commit**

```bash
git add worker/src/drivbd_worker/geometry.py worker/tests/test_geometry.py
git commit -m "feat(worker): add geometry validation, size cap checks, and BD UTM projection"
```

---

### Task 3: OpenStreetMap Fetcher (Overpass + Disk Cache)

**Files:**
- Create: `worker/src/drivbd_worker/osm_fetch.py`
- Test: `worker/tests/test_osm_fetch.py`

**Interfaces:**
- Consumes: `ProjectedRegion`, `wgs84_to_local` from `drivbd_worker.geometry`
- Produces: `OsmBundle` dataclass (`roads: list[dict]`, `buildings: list[dict]`, `trees: list[tuple[float, float]]`, `barriers: list[dict]`, `water: list[dict]`), `fetch_osm_bundle(region: ProjectedRegion, cache_dir: Path, client: httpx.Client | None = None) -> OsmBundle`

- [ ] **Step 1: Write the failing test in `worker/tests/test_osm_fetch.py`**

```python
import json
from pathlib import Path
import httpx
from drivbd_worker.config import BuildJobSpec
from drivbd_worker.geometry import prepare_region
from drivbd_worker.osm_fetch import fetch_osm_bundle


def test_fetch_osm_bundle_parses_roads_and_buildings(tmp_path: Path):
    spec = BuildJobSpec(
        map_name="dhaka_test",
        mode="road",
        geometry={"type": "LineString", "coordinates": [[90.400, 23.750], [90.405, 23.752]]},
    )
    region = prepare_region(spec)

    mock_overpass = {
        "elements": [
            {"type": "node", "id": 1, "lat": 23.750, "lon": 90.400},
            {"type": "node", "id": 2, "lat": 23.752, "lon": 90.405},
            {"type": "node", "id": 3, "lat": 23.751, "lon": 90.401, "tags": {"natural": "tree"}},
            {
                "type": "way",
                "id": 10,
                "nodes": [1, 2],
                "tags": {"highway": "primary", "name": "Hatirjheel Link"},
            },
            {
                "type": "way",
                "id": 20,
                "nodes": [1, 2, 3, 1],
                "tags": {"building": "yes", "building:levels": "4"},
            },
        ]
    }

    transport = httpx.MockTransport(lambda req: httpx.Response(200, json=mock_overpass))
    with httpx.Client(transport=transport) as client:
        bundle = fetch_osm_bundle(region, cache_dir=tmp_path, client=client)

    assert len(bundle.roads) == 1
    assert bundle.roads[0]["tags"]["highway"] == "primary"
    assert len(bundle.buildings) == 1
    assert bundle.buildings[0]["tags"]["building:levels"] == "4"
    assert len(bundle.trees) == 1
    assert (tmp_path / "osm_cache.json").exists()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd worker; pytest tests/test_osm_fetch.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'drivbd_worker.osm_fetch'`

- [ ] **Step 3: Implement `worker/src/drivbd_worker/osm_fetch.py`**

```python
from dataclasses import dataclass
import json
from pathlib import Path
import httpx
from shapely.geometry import LineString, Point, Polygon

from drivbd_worker.geometry import ProjectedRegion, wgs84_to_local

OVERPASS_URL = "https://overpass-api.de/api/interpreter"


@dataclass
class OsmBundle:
    roads: list[dict]
    buildings: list[dict]
    trees: list[tuple[float, float]]
    barriers: list[dict]
    water: list[dict]


def _build_overpass_query(bbox: tuple[float, float, float, float]) -> str:
    min_lon, min_lat, max_lon, max_lat = bbox
    b = f"{min_lat:.6f},{min_lon:.6f},{max_lat:.6f},{max_lon:.6f}"
    return (
        f"[out:json][timeout:60];("
        f'way["highway"]({b});'
        f'way["building"]({b});'
        f'way["barrier"]({b});'
        f'way["natural"="water"]({b});'
        f'node["natural"="tree"]({b});'
        f");(._;>;);out body;"
    )


def fetch_osm_bundle(
    region: ProjectedRegion,
    cache_dir: Path,
    client: httpx.Client | None = None,
) -> OsmBundle:
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / "osm_cache.json"

    if cache_file.exists():
        raw = json.loads(cache_file.read_text(encoding="utf-8"))
    else:
        query = _build_overpass_query(region.bbox_wgs84)
        own_client = client is None
        http = client or httpx.Client(timeout=90.0)
        try:
            resp = http.post(OVERPASS_URL, data={"data": query})
            resp.raise_for_status()
            raw = resp.json()
        finally:
            if own_client:
                http.close()
        cache_file.write_text(json.dumps(raw), encoding="utf-8")

    nodes: dict[int, tuple[float, float]] = {}
    trees: list[tuple[float, float]] = []
    roads, buildings, barriers, water = [], [], [], []

    for el in raw.get("elements", []):
        if el["type"] == "node":
            nodes[el["id"]] = (el["lon"], el["lat"])
            if el.get("tags", {}).get("natural") == "tree":
                pt = wgs84_to_local(Point(el["lon"], el["lat"]), region.utm_epsg, region.origin_utm)
                trees.append((pt.x, pt.y))

    for el in raw.get("elements", []):
        if el["type"] != "way":
            continue
        tags = el.get("tags", {})
        coords = [nodes[nid] for nid in el.get("nodes", []) if nid in nodes]
        if len(coords) < 2:
            continue

        if "highway" in tags:
            line = wgs84_to_local(LineString(coords), region.utm_epsg, region.origin_utm)
            roads.append({"id": el["id"], "geom": line, "tags": tags})
        elif "building" in tags and len(coords) >= 4:
            poly = wgs84_to_local(Polygon(coords), region.utm_epsg, region.origin_utm)
            if poly.is_valid and not poly.is_empty:
                buildings.append({"id": el["id"], "geom": poly, "tags": tags})
        elif "barrier" in tags:
            line = wgs84_to_local(LineString(coords), region.utm_epsg, region.origin_utm)
            barriers.append({"id": el["id"], "geom": line, "tags": tags})
        elif tags.get("natural") == "water" and len(coords) >= 4:
            poly = wgs84_to_local(Polygon(coords), region.utm_epsg, region.origin_utm)
            if poly.is_valid and not poly.is_empty:
                water.append({"id": el["id"], "geom": poly, "tags": tags})

    return OsmBundle(roads=roads, buildings=buildings, trees=trees, barriers=barriers, water=water)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd worker; pytest tests/test_osm_fetch.py -v`
Expected: PASS (1 passed)

- [ ] **Step 5: Commit**

```bash
git add worker/src/drivbd_worker/osm_fetch.py worker/tests/test_osm_fetch.py
git commit -m "feat(worker): add Overpass OSM fetcher with disk cache and local UTM projection"
```

---

### Task 4: Copernicus GLO-30 DEM Fetcher & 16-bit BeamNG Heightmap

**Files:**
- Create: `worker/src/drivbd_worker/dem_fetch.py`
- Test: `worker/tests/test_dem_fetch.py`

**Interfaces:**
- Consumes: `ProjectedRegion` from `drivbd_worker.geometry`
- Produces: `TerrainGrid` dataclass (`elevations_m: np.ndarray`, `size_px: int`, `meters_per_pixel: float`, `min_height_m: float`, `max_height_m: float`), `build_terrain_grid(region: ProjectedRegion, dem_tif_path: Path | None, out_png_path: Path) -> TerrainGrid`, `sample_elevation_m(grid: TerrainGrid, x: float, y: float) -> float`

- [ ] **Step 1: Write the failing test in `worker/tests/test_dem_fetch.py`**

```python
from pathlib import Path
import numpy as np
from PIL import Image
from drivbd_worker.config import BuildJobSpec
from drivbd_worker.geometry import prepare_region
from drivbd_worker.dem_fetch import build_terrain_grid, sample_elevation_m


def test_build_flat_fallback_heightmap_when_no_dem_provided(tmp_path: Path):
    spec = BuildJobSpec(
        map_name="dhaka_flat",
        mode="road",
        geometry={"type": "LineString", "coordinates": [[90.400, 23.750], [90.410, 23.755]]},
    )
    region = prepare_region(spec)
    out_png = tmp_path / "heightmap.png"
    grid = build_terrain_grid(region, dem_tif_path=None, out_png_path=out_png, size_px=512)

    assert out_png.exists()
    img = Image.open(out_png)
    assert img.size == (512, 512)
    assert grid.elevations_m.shape == (512, 512)
    elev = sample_elevation_m(grid, 0.0, 0.0)
    assert 0.0 <= elev <= 100.0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd worker; pytest tests/test_dem_fetch.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'drivbd_worker.dem_fetch'`

- [ ] **Step 3: Implement `worker/src/drivbd_worker/dem_fetch.py`**

Copernicus GLO-30 COG tiles live on AWS Open Data (`https://copernicus-dem-30m.s3.amazonaws.com/`). This module supports reading a local/downloaded GeoTIFF via `rasterio`, resampling to a square power-of-2 BeamNG terrain (`512`, `1024`, or `2048`), smoothing 30 m noise with a Gaussian filter, and writing a 16-bit PNG heightmap.

```python
from dataclasses import dataclass
from pathlib import Path
import numpy as np
from PIL import Image
import rasterio
from rasterio.warp import Resampling, reproject
from scipy.ndimage import gaussian_filter

from drivbd_worker.geometry import ProjectedRegion


@dataclass(frozen=True)
class TerrainGrid:
    elevations_m: np.ndarray
    size_px: int
    meters_per_pixel: float
    min_height_m: float
    max_height_m: float


def build_terrain_grid(
    region: ProjectedRegion,
    dem_tif_path: Path | None,
    out_png_path: Path,
    size_px: int = 1024,
) -> TerrainGrid:
    minx, miny, maxx, maxy = region.region_utm.bounds
    span_m = max(maxx - minx, maxy - miny, 512.0)
    meters_per_pixel = span_m / size_px

    if dem_tif_path and dem_tif_path.exists():
        dst = np.zeros((size_px, size_px), dtype=np.float32)
        ox, oy = region.origin_utm
        dst_transform = rasterio.transform.from_origin(
            ox - span_m / 2.0, oy + span_m / 2.0, meters_per_pixel, meters_per_pixel
        )
        with rasterio.open(dem_tif_path) as src:
            reproject(
                source=rasterio.band(src, 1),
                destination=dst,
                src_transform=src.transform,
                src_crs=src.crs,
                dst_transform=dst_transform,
                dst_crs=f"EPSG:{region.utm_epsg}",
                resampling=Resampling.bilinear,
            )
        elev = gaussian_filter(dst, sigma=1.2)
    else:
        # Dhaka baseline ~8m ASL when no DEM tile is supplied in offline tests
        elev = np.full((size_px, size_px), 8.0, dtype=np.float32)

    min_h = float(np.min(elev))
    max_h = max(float(np.max(elev)), min_h + 10.0)
    norm = np.clip((elev - min_h) / (max_h - min_h), 0.0, 1.0)
    uint16_img = (norm * 65535.0).astype(np.uint16)

    out_png_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(uint16_img, mode="I;16").save(out_png_path)

    return TerrainGrid(
        elevations_m=elev,
        size_px=size_px,
        meters_per_pixel=meters_per_pixel,
        min_height_m=min_h,
        max_height_m=max_h,
    )


def sample_elevation_m(grid: TerrainGrid, x: float, y: float) -> float:
    half_span = (grid.size_px * grid.meters_per_pixel) / 2.0
    col = int(np.clip((x + half_span) / grid.meters_per_pixel, 0, grid.size_px - 1))
    row = int(np.clip((half_span - y) / grid.meters_per_pixel, 0, grid.size_px - 1))
    return float(grid.elevations_m[row, col])
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd worker; pytest tests/test_dem_fetch.py -v`
Expected: PASS (1 passed)

- [ ] **Step 5: Commit**

```bash
git add worker/src/drivbd_worker/dem_fetch.py worker/tests/test_dem_fetch.py
git commit -m "feat(worker): add Copernicus DEM resampler and 16-bit heightmap writer"
```

---

### Task 5: Road Graph Processing & Elevation Smoothing

**Files:**
- Create: `worker/src/drivbd_worker/road_processor.py`
- Test: `worker/tests/test_road_processor.py`

**Interfaces:**
- Consumes: `OsmBundle` (`roads`), `TerrainGrid`, `sample_elevation_m`, `BD_ROAD_DEFAULTS`
- Produces: `ProcessedRoad` dataclass (`id: int`, `highway: str`, `width_m: float`, `lanes: int`, `speed_kph: int`, `surface: str`, `is_bridge: bool`, `points_3d: list[tuple[float, float, float]]`), `process_roads(roads: list[dict], grid: TerrainGrid) -> list[ProcessedRoad]`

- [ ] **Step 1: Write the failing test in `worker/tests/test_road_processor.py`**

```python
import numpy as np
from shapely.geometry import LineString
from drivbd_worker.dem_fetch import TerrainGrid
from drivbd_worker.road_processor import process_roads


def test_process_roads_applies_bd_defaults_and_smooths_spikes():
    elev = np.full((128, 128), 10.0, dtype=np.float32)
    elev[64, 64] = 45.0  # synthetic DEM spike
    grid = TerrainGrid(elevations_m=elev, size_px=128, meters_per_pixel=4.0, min_height_m=10.0, max_height_m=45.0)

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
    assert road.width_m == 9.0
    assert road.lanes == 2
    assert road.surface == "asphalt"
    zs = [p[2] for p in road.points_3d]
    assert max(zs) < 30.0  # spike smoothed
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd worker; pytest tests/test_road_processor.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'drivbd_worker.road_processor'`

- [ ] **Step 3: Implement `worker/src/drivbd_worker/road_processor.py`**

```python
from dataclasses import dataclass
import numpy as np
from scipy.ndimage import uniform_filter1d
from shapely.geometry import LineString

from drivbd_worker.config import BD_ROAD_DEFAULTS
from drivbd_worker.dem_fetch import TerrainGrid, sample_elevation_m


@dataclass(frozen=True)
class ProcessedRoad:
    id: int
    highway: str
    width_m: float
    lanes: int
    speed_kph: int
    surface: str
    is_bridge: bool
    points_3d: list[tuple[float, float, float]]


def _densify_line(line: LineString, step_m: float = 5.0) -> list[tuple[float, float]]:
    if line.length <= step_m:
        return list(line.coords)
    distances = np.arange(0.0, line.length, step_m)
    pts = [line.interpolate(d) for d in distances]
    pts.append(line.interpolate(line.length))
    return [(p.x, p.y) for p in pts]


def process_roads(roads: list[dict], grid: TerrainGrid) -> list[ProcessedRoad]:
    result: list[ProcessedRoad] = []
    for item in roads:
        tags = item["tags"]
        hw = tags.get("highway", "unclassified")
        defaults = BD_ROAD_DEFAULTS.get(hw, BD_ROAD_DEFAULTS["unclassified"])

        lanes = int(tags["lanes"]) if str(tags.get("lanes", "")).isdigit() else int(defaults["lanes"])
        width_m = float(defaults["width_m"])
        speed_kph = int(defaults["speed_kph"])
        surface = str(tags.get("surface", defaults["surface"]))
        is_bridge = tags.get("bridge") in {"yes", "viaduct", "1"}

        pts_2d = _densify_line(item["geom"], step_m=5.0)
        z_raw = np.array([sample_elevation_m(grid, x, y) for x, y in pts_2d], dtype=np.float32)
        if is_bridge:
            # Keep bridge deck level between endpoints (+1.5m clearance)
            z_smooth = np.linspace(z_raw[0], z_raw[-1], len(z_raw)) + 1.5
        elif len(z_raw) >= 5:
            z_smooth = uniform_filter1d(z_raw, size=5, mode="nearest")
        else:
            z_smooth = z_raw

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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd worker; pytest tests/test_road_processor.py -v`
Expected: PASS (1 passed)

- [ ] **Step 5: Commit**

```bash
git add worker/src/drivbd_worker/road_processor.py worker/tests/test_road_processor.py
git commit -m "feat(worker): add road processor with BD defaults and elevation smoothing"
```

---

### Task 6: Procedural Mesh Generator (Buildings, Trees, Guardrails)

**Files:**
- Create: `worker/src/drivbd_worker/mesh_generator.py`
- Test: `worker/tests/test_mesh_generator.py`

**Interfaces:**
- Consumes: `OsmBundle`, `TerrainGrid`, `sample_elevation_m`, `BuildOptions`
- Produces: `export_buildings_dae(buildings: list[dict], grid: TerrainGrid, out_dae_path: Path) -> int` (returns mesh count)

- [ ] **Step 1: Write the failing test in `worker/tests/test_mesh_generator.py`**

```python
from pathlib import Path
import numpy as np
from shapely.geometry import Polygon
from drivbd_worker.dem_fetch import TerrainGrid
from drivbd_worker.mesh_generator import export_buildings_dae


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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd worker; pytest tests/test_mesh_generator.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'drivbd_worker.mesh_generator'`

- [ ] **Step 3: Implement `worker/src/drivbd_worker/mesh_generator.py`**

```python
from pathlib import Path
import trimesh
from drivbd_worker.dem_fetch import TerrainGrid, sample_elevation_m


def _building_height_m(tags: dict) -> float:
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
    meshes: list[trimesh.Trimesh] = []
    for b in buildings:
        poly = b["geom"]
        height = _building_height_m(b["tags"])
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd worker; pytest tests/test_mesh_generator.py -v`
Expected: PASS (1 passed)

- [ ] **Step 5: Commit**

```bash
git add worker/src/drivbd_worker/mesh_generator.py worker/tests/test_mesh_generator.py
git commit -m "feat(worker): add procedural building extruder to Collada DAE"
```

---

### Task 7: BeamNG.drive Level Exporter, Zip Packager & CLI

**Files:**
- Create: `worker/src/drivbd_worker/beamng_exporter.py`
- Create: `worker/src/drivbd_worker/packager.py`
- Create: `worker/src/drivbd_worker/cli.py`
- Test: `worker/tests/test_beamng_exporter.py`

**Interfaces:**
- Consumes: `BuildJobSpec`, `ProjectedRegion`, `TerrainGrid`, `ProcessedRoad`, `export_buildings_dae`
- Produces: `export_beamng_level(spec, region, grid, roads, buildings, work_dir) -> Path`, `package_level_zip(level_dir, map_name, out_zip_path) -> Path`

- [ ] **Step 1: Write the failing test in `worker/tests/test_beamng_exporter.py`**

```python
import json
from pathlib import Path
import zipfile
from drivbd_worker.config import BuildJobSpec
from drivbd_worker.geometry import prepare_region
from drivbd_worker.dem_fetch import build_terrain_grid
from drivbd_worker.beamng_exporter import export_beamng_level
from drivbd_worker.packager import package_level_zip


def test_export_and_package_beamng_level(tmp_path: Path):
    spec = BuildJobSpec(
        map_name="hatirjheel_poc",
        mode="road",
        geometry={"type": "LineString", "coordinates": [[90.400, 23.750], [90.410, 23.755]]},
    )
    region = prepare_region(spec)
    grid = build_terrain_grid(region, dem_tif_path=None, out_png_path=tmp_path / "hm.png", size_px=256)
    level_dir = export_beamng_level(spec, region, grid, roads=[], buildings=[], out_root=tmp_path)

    assert (level_dir / "info.json").exists()
    info = json.loads((level_dir / "info.json").read_text(encoding="utf-8"))
    assert info["title"] == "hatirjheel_poc"
    assert (level_dir / "main" / "MissionGroup" / "items.level.json").exists()

    zip_path = package_level_zip(level_dir, spec.map_name, tmp_path / "hatirjheel_poc.zip")
    assert zip_path.exists()
    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
        assert f"levels/{spec.map_name}/info.json" in names
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd worker; pytest tests/test_beamng_exporter.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'drivbd_worker.beamng_exporter'`

- [ ] **Step 3: Implement `beamng_exporter.py`, `packager.py`, and `cli.py`**

`worker/src/drivbd_worker/beamng_exporter.py`:
```python
import json
from pathlib import Path
from drivbd_worker.config import BuildJobSpec
from drivbd_worker.dem_fetch import TerrainGrid
from drivbd_worker.geometry import ProjectedRegion
from drivbd_worker.mesh_generator import export_buildings_dae
from drivbd_worker.road_processor import ProcessedRoad


def export_beamng_level(
    spec: BuildJobSpec,
    region: ProjectedRegion,
    grid: TerrainGrid,
    roads: list[ProcessedRoad],
    buildings: list[dict],
    out_root: Path,
) -> Path:
    level_dir = out_root / "levels" / spec.map_name
    mission_dir = level_dir / "main" / "MissionGroup"
    art_dir = level_dir / "art"
    mission_dir.mkdir(parents=True, exist_ok=True)
    art_dir.mkdir(parents=True, exist_ok=True)

    info = {
        "title": spec.map_name,
        "description": "Generated by DrivBD using OpenStreetMap, Copernicus GLO-30 DEM, and ESA WorldCover.",
        "authors": "DrivBD + OpenStreetMap contributors",
        "size": [int(grid.size_px * grid.meters_per_pixel), int(grid.size_px * grid.meters_per_pixel)],
    }
    (level_dir / "info.json").write_text(json.dumps(info, indent=2), encoding="utf-8")

    items = [
        {
            "name": "thePlayer",
            "class": "SpawnSphere",
            "__parent": "MissionGroup",
            "position": [0.0, 0.0, float(grid.min_height_m + 2.0)],
            "radius": 5,
        }
    ]

    if spec.options.buildings and buildings:
        dae_path = art_dir / "buildings.dae"
        if export_buildings_dae(buildings, grid, dae_path) > 0:
            items.append(
                {
                    "name": "drivbd_buildings",
                    "class": "TSStatic",
                    "__parent": "MissionGroup",
                    "shapeName": f"levels/{spec.map_name}/art/buildings.dae",
                    "position": [0.0, 0.0, 0.0],
                }
            )

    for idx, road in enumerate(roads):
        items.append(
            {
                "name": f"road_{idx}_{road.id}",
                "class": "DecalRoad",
                "__parent": "MissionGroup",
                "nodes": [[p[0], p[1], p[2], road.width_m, 1] for p in road.points_3d],
            }
        )

    lines = "\n".join(json.dumps(item) for item in items)
    (mission_dir / "items.level.json").write_text(lines + "\n", encoding="utf-8")
    return level_dir
```

`worker/src/drivbd_worker/packager.py`:
```python
from pathlib import Path
import zipfile
from drivbd_worker.config import LIMITS


class ZipSizeLimitError(ValueError):
    """Raised when the packaged zip exceeds the 500 MB cap."""


def package_level_zip(level_dir: Path, map_name: str, out_zip_path: Path) -> Path:
    out_zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in level_dir.rglob("*"):
            if file_path.is_file():
                arcname = f"levels/{map_name}/{file_path.relative_to(level_dir).as_posix()}"
                zf.write(file_path, arcname=arcname)

    if out_zip_path.stat().st_size > LIMITS.max_zip_bytes:
        out_zip_path.unlink(missing_ok=True)
        raise ZipSizeLimitError("Packaged map exceeds 500 MB limit.")
    return out_zip_path
```

`worker/src/drivbd_worker/cli.py`:
```python
import argparse
import json
from pathlib import Path
from drivbd_worker.beamng_exporter import export_beamng_level
from drivbd_worker.config import BuildJobSpec
from drivbd_worker.dem_fetch import build_terrain_grid
from drivbd_worker.geometry import prepare_region
from drivbd_worker.osm_fetch import fetch_osm_bundle
from drivbd_worker.packager import package_level_zip
from drivbd_worker.road_processor import process_roads


def main() -> None:
    parser = argparse.ArgumentParser(description="DrivBD BeamNG.drive map builder CLI")
    parser.add_argument("--job", type=Path, required=True, help="Path to BuildJobSpec JSON")
    parser.add_argument("--dem", type=Path, default=None, help="Optional local Copernicus DEM GeoTIFF")
    parser.add_argument("--out", type=Path, default=Path("./build"), help="Output directory")
    args = parser.parse_args()

    spec = BuildJobSpec.model_validate(json.loads(args.job.read_text(encoding="utf-8")))
    region = prepare_region(spec)
    osm = fetch_osm_bundle(region, cache_dir=args.out / "cache")
    grid = build_terrain_grid(region, dem_tif_path=args.dem, out_png_path=args.out / "heightmap.png")
    roads = process_roads(osm.roads, grid)
    level_dir = export_beamng_level(spec, region, grid, roads, osm.buildings, out_root=args.out)
    zip_path = package_level_zip(level_dir, spec.map_name, args.out / f"{spec.map_name}.zip")
    print(f"Built {zip_path} ({zip_path.stat().st_size / 1_048_576:.2f} MB)")


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run all tests**

Run: `cd worker; pytest -v`
Expected: PASS (all tests across `test_config.py`, `test_geometry.py`, `test_osm_fetch.py`, `test_dem_fetch.py`, `test_road_processor.py`, `test_mesh_generator.py`, `test_beamng_exporter.py` pass)

- [ ] **Step 5: Commit**

```bash
git add worker/src/drivbd_worker/beamng_exporter.py worker/src/drivbd_worker/packager.py worker/src/drivbd_worker/cli.py worker/tests/test_beamng_exporter.py
git commit -m "feat(worker): add BeamNG level exporter, zip packager, and CLI"
```

---

## Self-Review Notes
- **Next sub-plans to generate when starting M2:**
  1. `docs/superpowers/plans/YYYY-MM-DD-m2-backend-api.md` (FastAPI, Postgres schema, R2 storage, Resend, daily limits, 30-day retention).
  2. `docs/superpowers/plans/YYYY-MM-DD-m2-web-frontend.md` (React + MapLibre GL JS + Nominatim BD search + drawing + job UI).
- **M0 Validation Gate:** Run `drivbd-build --job hatirjheel.json --out ./build` and drop the resulting `.zip` into `%localappdata%/BeamNG.drive/<version>/mods/` to verify in-game loading before starting M2.

