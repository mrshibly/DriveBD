import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import zipfile

import numpy as np
import pytest
from shapely.geometry import LineString, Polygon

from drivbd_worker.beamng_exporter import export_beamng_level
import drivbd_worker.cli as cli_mod
from drivbd_worker.config import BuildJobSpec, BuildOptions
from drivbd_worker.dem_fetch import TerrainGrid, build_terrain_grid, sample_elevation_m
from drivbd_worker.geometry import prepare_region
from drivbd_worker.osm_fetch import OsmBundle
from drivbd_worker.packager import ZipSizeLimitError, package_level_zip
from drivbd_worker.road_processor import ProcessedRoad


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


def test_export_beamng_level_writes_decal_road_and_ts_static(tmp_path: Path):
    spec = BuildJobSpec(
        map_name="dhaka_roads_buildings",
        mode="road",
        geometry={"type": "LineString", "coordinates": [[90.400, 23.750], [90.405, 23.752]]},
    )
    region = prepare_region(spec)
    grid = build_terrain_grid(region, dem_tif_path=None, out_png_path=tmp_path / "hm.png", size_px=128)

    roads = [
        ProcessedRoad(
            id=42,
            highway="primary",
            width_m=9.0,
            lanes=2,
            speed_kph=60,
            surface="asphalt",
            is_bridge=False,
            points_3d=[(0.0, 0.0, 8.0), (10.0, 5.0, 8.2)],
        )
    ]
    buildings = [
        {
            "id": 99,
            "geom": Polygon([(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]),
            "tags": {"building": "yes", "building:levels": "3"},
        }
    ]

    level_dir = export_beamng_level(spec, region, grid, roads=roads, buildings=buildings, out_root=tmp_path)
    items_file = level_dir / "main" / "MissionGroup" / "items.level.json"
    items = [json.loads(line) for line in items_file.read_text(encoding="utf-8").splitlines() if line.strip()]

    classes = [item["class"] for item in items]
    assert "SpawnSphere" in classes
    assert "TSStatic" in classes
    assert "DecalRoad" in classes

    ts_static = next(item for item in items if item["class"] == "TSStatic")
    assert ts_static["name"] == "drivbd_buildings"
    assert ts_static["shapeName"] == f"levels/{spec.map_name}/art/buildings.dae"
    assert (level_dir / "art" / "buildings.dae").exists()

    decal_road = next(item for item in items if item["class"] == "DecalRoad")
    assert decal_road["name"] == "road_0_42"
    assert decal_road["nodes"] == [[0.0, 0.0, 8.0, 9.0, 1], [10.0, 5.0, 8.2, 9.0, 1]]


def test_export_beamng_level_skips_buildings_when_disabled(tmp_path: Path):
    spec = BuildJobSpec(
        map_name="dhaka_no_buildings",
        mode="road",
        geometry={"type": "LineString", "coordinates": [[90.400, 23.750], [90.405, 23.752]]},
        options=BuildOptions(buildings=False),
    )
    region = prepare_region(spec)
    grid = build_terrain_grid(region, dem_tif_path=None, out_png_path=tmp_path / "hm.png", size_px=128)
    buildings = [
        {
            "id": 99,
            "geom": Polygon([(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]),
            "tags": {"building": "yes"},
        }
    ]

    level_dir = export_beamng_level(spec, region, grid, roads=[], buildings=buildings, out_root=tmp_path)
    items_file = level_dir / "main" / "MissionGroup" / "items.level.json"
    items = [json.loads(line) for line in items_file.read_text(encoding="utf-8").splitlines() if line.strip()]

    assert not any(item["class"] == "TSStatic" for item in items)
    assert not (level_dir / "art" / "buildings.dae").exists()


def test_export_beamng_level_spawn_sphere_uses_origin_elevation(tmp_path: Path):
    spec = BuildJobSpec(
        map_name="dhaka_sloped_spawn",
        mode="road",
        geometry={"type": "LineString", "coordinates": [[90.400, 23.750], [90.405, 23.752]]},
    )
    region = prepare_region(spec)
    size_px = 64
    ramp = np.linspace(5.0, 45.0, size_px, dtype=np.float32)
    elevations = np.tile(ramp, (size_px, 1))
    grid = TerrainGrid(
        elevations_m=elevations,
        size_px=size_px,
        meters_per_pixel=10.0,
        min_height_m=5.0,
        max_height_m=45.0,
    )

    level_dir = export_beamng_level(spec, region, grid, roads=[], buildings=[], out_root=tmp_path)
    items_file = level_dir / "main" / "MissionGroup" / "items.level.json"
    items = [json.loads(line) for line in items_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    spawn = next(item for item in items if item["class"] == "SpawnSphere")

    expected_z = sample_elevation_m(grid, 0.0, 0.0) + 2.0
    assert spawn["position"] == [0.0, 0.0, pytest.approx(expected_z)]
    assert spawn["position"][2] != pytest.approx(grid.min_height_m + 2.0)


def test_package_level_zip_raises_on_size_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import drivbd_worker.packager as packager_mod

    level_dir = tmp_path / "levels" / "tiny_map"
    level_dir.mkdir(parents=True)
    (level_dir / "info.json").write_text(json.dumps({"title": "tiny_map"}) * 20, encoding="utf-8")

    monkeypatch.setattr(packager_mod, "LIMITS", SimpleNamespace(max_zip_bytes=10))
    out_zip = tmp_path / "tiny_map.zip"

    with pytest.raises(ZipSizeLimitError, match="500 MB"):
        package_level_zip(level_dir, "tiny_map", out_zip)

    assert not out_zip.exists()


def test_cli_help_exits_zero():
    exe = Path(sys.executable).with_name("drivbd-build.exe")
    cmd = [str(exe), "--help"] if exe.exists() else [sys.executable, "-m", "drivbd_worker.cli", "--help"]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert result.returncode == 0
    assert "--job" in result.stdout


def test_cli_main_builds_zip_end_to_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    job_path = tmp_path / "job.json"
    out_dir = tmp_path / "out"
    job_path.write_text(
        json.dumps(
            {
                "map_name": "cli_e2e_map",
                "mode": "road",
                "geometry": {"type": "LineString", "coordinates": [[90.400, 23.750], [90.405, 23.752]]},
            }
        ),
        encoding="utf-8",
    )

    fake_bundle = OsmBundle(
        roads=[{"id": 7, "geom": LineString([(-20.0, 0.0), (20.0, 0.0)]), "tags": {"highway": "primary"}}],
        buildings=[
            {
                "id": 8,
                "geom": Polygon([(0, 0), (8, 0), (8, 8), (0, 8), (0, 0)]),
                "tags": {"building": "yes"},
            }
        ],
        trees=[],
        barriers=[],
        water=[],
    )
    seen_cache_dirs: list[Path] = []

    def fake_fetch_osm_bundle(region, cache_dir):
        del region
        seen_cache_dirs.append(cache_dir)
        return fake_bundle

    monkeypatch.setattr(cli_mod, "fetch_osm_bundle", fake_fetch_osm_bundle)
    monkeypatch.setattr(cli_mod, "download_copernicus_dem", lambda region, cache_dir: None)
    monkeypatch.setattr(sys, "argv", ["drivbd-build", "--job", str(job_path), "--out", str(out_dir)])

    cli_mod.main()

    assert seen_cache_dirs == [out_dir / "cache" / "cli_e2e_map"]
    assert seen_cache_dirs[0].name == "cli_e2e_map"

    captured = capsys.readouterr()
    zip_path = out_dir / "cli_e2e_map.zip"
    assert zip_path.exists()
    assert "Built" in captured.out
    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
        assert "levels/cli_e2e_map/info.json" in names
        assert "levels/cli_e2e_map/main/MissionGroup/items.level.json" in names
        assert "levels/cli_e2e_map/art/buildings.dae" in names
        assert "levels/cli_e2e_map/art/terrain/heightmap.png" in names


def test_export_beamng_level_emits_terrain_block_attributions_and_all_props(tmp_path: Path):
    spec = BuildJobSpec(
        map_name="dhaka_full_props",
        mode="road",
        geometry={"type": "LineString", "coordinates": [[90.400, 23.750], [90.405, 23.752]]},
    )
    region = prepare_region(spec)
    hm_path = tmp_path / "hm.png"
    grid = build_terrain_grid(region, dem_tif_path=None, out_png_path=hm_path, size_px=128)
    roads = [
        ProcessedRoad(
            id=1,
            highway="trunk",
            width_m=14.0,
            lanes=4,
            speed_kph=70,
            surface="asphalt",
            is_bridge=True,
            points_3d=[(0.0, 0.0, 9.5), (60.0, 0.0, 9.5), (120.0, 0.0, 9.5)],
        )
    ]
    buildings = [
        {
            "id": 2,
            "geom": Polygon([(20, 20), (30, 20), (30, 30), (20, 30), (20, 20)]),
            "tags": {"building": "yes"},
        }
    ]
    level_dir = export_beamng_level(
        spec,
        region,
        grid,
        roads=roads,
        buildings=buildings,
        out_root=tmp_path,
        tree_points=[(-20.0, -20.0), (40.0, 40.0)],
        heightmap_path=hm_path,
    )

    info = json.loads((level_dir / "info.json").read_text(encoding="utf-8"))
    assert "(ODbL)" in info["authors"]
    assert "(CC BY 4.0)" in info["authors"]
    assert (level_dir / "art" / "terrain" / "heightmap.png").exists()

    items_file = level_dir / "main" / "MissionGroup" / "items.level.json"
    items = [json.loads(line) for line in items_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    terrain = next(item for item in items if item["class"] == "TerrainBlock")
    assert terrain["terrainFile"] == f"levels/{spec.map_name}/art/terrain/heightmap.png"
    assert terrain["baseTextureSize"] == 128

    ts_names = {item["name"] for item in items if item["class"] == "TSStatic"}
    assert ts_names == {
        "drivbd_buildings",
        "drivbd_trees",
        "drivbd_guardrails",
        "drivbd_street_lights",
        "drivbd_utility_poles",
        "drivbd_road_markings",
    }

