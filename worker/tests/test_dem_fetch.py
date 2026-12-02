from pathlib import Path

import httpx
import numpy as np
from PIL import Image
import pytest
import rasterio
from rasterio.transform import from_bounds

from drivbd_worker.config import BuildJobSpec
from drivbd_worker.dem_fetch import (
    TerrainGrid,
    build_terrain_grid,
    download_copernicus_dem,
    sample_elevation_m,
)
from drivbd_worker.geometry import prepare_region


def test_build_flat_fallback_heightmap_when_no_dem_provided(tmp_path: Path):
    spec = BuildJobSpec(
        map_name="dhaka_flat",
        mode="road",
        geometry={"type": "LineString", "coordinates": [[90.400, 23.750], [90.410, 23.755]]},
    )
    region = prepare_region(spec)
    out_png = tmp_path / "heightmap.png"
    grid = build_terrain_grid(region, dem_tif_path=None, out_png_path=out_png, size_px=512)

    assert isinstance(grid, TerrainGrid)
    assert out_png.exists()
    img = Image.open(out_png)
    assert img.size == (512, 512)
    assert img.mode == "I;16"
    arr = np.array(img)
    assert arr.dtype == np.uint16
    assert grid.elevations_m.shape == (512, 512)
    elev = sample_elevation_m(grid, 0.0, 0.0)
    assert 0.0 <= elev <= 100.0
    assert elev == 8.0


def test_build_terrain_grid_reprojects_synthetic_geotiff(tmp_path: Path):
    spec = BuildJobSpec(
        map_name="dhaka_dem",
        mode="road",
        geometry={"type": "LineString", "coordinates": [[90.400, 23.750], [90.410, 23.755]]},
    )
    region = prepare_region(spec)

    # Create a synthetic WGS84 GeoTIFF covering well beyond the projected square bounds,
    # with elevation ramping monotonically from 10m (west) to 50m (east).
    min_lon, min_lat, max_lon, max_lat = region.bbox_wgs84
    pad = 0.03
    w, s, e, n = min_lon - pad, min_lat - pad, max_lon + pad, max_lat + pad
    width, height = 128, 128
    ramp_x = np.linspace(10.0, 50.0, width, dtype=np.float32)
    dem_data = np.tile(ramp_x, (height, 1))

    dem_tif = tmp_path / "synthetic_dem.tif"
    transform = from_bounds(w, s, e, n, width, height)
    with rasterio.open(
        dem_tif,
        "w",
        driver="GTiff",
        height=height,
        width=width,
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        transform=transform,
    ) as dst:
        dst.write(dem_data, 1)

    out_png = tmp_path / "nested" / "heightmap.png"
    grid = build_terrain_grid(region, dem_tif_path=dem_tif, out_png_path=out_png, size_px=512)

    assert out_png.exists()
    img = Image.open(out_png)
    assert img.size == (512, 512)
    png_arr = np.array(img)
    assert png_arr.max() > png_arr.min()

    assert grid.elevations_m.shape == (512, 512)
    assert 10.0 <= grid.min_height_m < grid.max_height_m <= 55.0

    west_elev = sample_elevation_m(grid, -250.0, 0.0)
    mid_elev = sample_elevation_m(grid, 0.0, 0.0)
    east_elev = sample_elevation_m(grid, 250.0, 0.0)
    assert west_elev < mid_elev < east_elev

    # Out-of-bounds sampling clamps cleanly without raising
    clamped = sample_elevation_m(grid, 1e6, -1e6)
    assert grid.min_height_m <= clamped <= grid.max_height_m


def test_build_terrain_grid_asymmetric_region_fits_without_clamping(tmp_path: Path):
    spec = BuildJobSpec(
        map_name="dhaka_l_shape",
        mode="area",
        geometry={
            "type": "Polygon",
            "coordinates": [
                [
                    [90.400, 23.750],
                    [90.420, 23.750],
                    [90.420, 23.752],
                    [90.402, 23.752],
                    [90.402, 23.770],
                    [90.400, 23.770],
                    [90.400, 23.750],
                ]
            ],
        },
    )
    region = prepare_region(spec)
    grid = build_terrain_grid(region, dem_tif_path=None, out_png_path=tmp_path / "hm.png", size_px=512)

    minx, miny, maxx, maxy = region.region_utm.bounds
    expected_half_span = max(abs(minx), abs(maxx), abs(miny), abs(maxy), 256.0)
    half_grid_m = (grid.size_px * grid.meters_per_pixel) / 2.0

    assert half_grid_m == pytest.approx(expected_half_span)
    for x, y in region.region_utm.exterior.coords:
        assert -half_grid_m <= x <= half_grid_m
        assert -half_grid_m <= y <= half_grid_m


def test_build_terrain_grid_handles_nodata_and_partial_dem_coverage(tmp_path: Path):
    spec = BuildJobSpec(
        map_name="dhaka_partial_dem",
        mode="road",
        geometry={"type": "LineString", "coordinates": [[90.400, 23.750], [90.410, 23.755]]},
    )
    region = prepare_region(spec)

    min_lon, min_lat, max_lon, max_lat = region.bbox_wgs84
    # Partial coverage + nodata=-9999.0: GeoTIFF covers part of the region and its left half is nodata.
    w, s, e, n = min_lon, min_lat - 0.002, max_lon + 0.002, max_lat + 0.002
    width, height = 64, 64
    dem_data = np.full((height, width), 25.0, dtype=np.float32)
    dem_data[:, : width // 2] = -9999.0

    dem_tif = tmp_path / "partial_nodata.tif"
    transform = from_bounds(w, s, e, n, width, height)
    with rasterio.open(
        dem_tif,
        "w",
        driver="GTiff",
        height=height,
        width=width,
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        transform=transform,
        nodata=-9999.0,
    ) as dst:
        dst.write(dem_data, 1)

    grid = build_terrain_grid(region, dem_tif_path=dem_tif, out_png_path=tmp_path / "hm.png", size_px=256)

    assert np.all(np.isfinite(grid.elevations_m))
    assert grid.min_height_m == pytest.approx(25.0, abs=0.1)
    assert float(np.max(grid.elevations_m)) == pytest.approx(25.0, abs=0.1)


def test_build_terrain_grid_raises_when_explicit_dem_missing(tmp_path: Path):
    spec = BuildJobSpec(
        map_name="dhaka_missing_dem",
        mode="road",
        geometry={"type": "LineString", "coordinates": [[90.400, 23.750], [90.410, 23.755]]},
    )
    region = prepare_region(spec)
    missing_dem = tmp_path / "does_not_exist.tif"

    with pytest.raises(FileNotFoundError, match="DEM file not found"):
        build_terrain_grid(region, dem_tif_path=missing_dem, out_png_path=tmp_path / "hm.png")


def _make_geotiff_bytes(tmp_path: Path, name: str, bounds: tuple[float, float, float, float], val: float) -> bytes:
    path = tmp_path / name
    w, s, e, n = bounds
    data = np.full((16, 16), val, dtype=np.float32)
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=16,
        width=16,
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        transform=from_bounds(w, s, e, n, 16, 16),
    ) as dst:
        dst.write(data, 1)
    return path.read_bytes()


def test_download_copernicus_dem_caches_single_tile(tmp_path: Path):
    spec = BuildJobSpec(
        map_name="dhaka_copernicus_single",
        mode="road",
        geometry={"type": "LineString", "coordinates": [[90.400, 23.750], [90.410, 23.755]]},
    )
    region = prepare_region(spec)
    tif_bytes = _make_geotiff_bytes(tmp_path, "src.tif", (90.0, 23.0, 91.0, 24.0), 12.0)

    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(200, content=tif_bytes)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    cache_dir = tmp_path / "dem_cache"

    path1 = download_copernicus_dem(region, cache_dir, client=client)
    path2 = download_copernicus_dem(region, cache_dir, client=client)

    assert path1 is not None and path1.exists()
    assert path1 == path2
    assert "Copernicus_DSM_COG_10_N23_00_E090_00_DEM" in path1.name
    assert len(calls) == 1


def test_download_copernicus_dem_merges_multiple_tiles(tmp_path: Path):
    spec = BuildJobSpec(
        map_name="dhaka_copernicus_multi",
        mode="road",
        geometry={"type": "LineString", "coordinates": [[89.995, 23.750], [90.005, 23.755]]},
    )
    region = prepare_region(spec)
    tile_w = _make_geotiff_bytes(tmp_path, "w.tif", (89.0, 23.0, 90.0, 24.0), 10.0)
    tile_e = _make_geotiff_bytes(tmp_path, "e.tif", (90.0, 23.0, 91.0, 24.0), 20.0)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "E089_00" in url:
            return httpx.Response(200, content=tile_w)
        if "E090_00" in url:
            return httpx.Response(200, content=tile_e)
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    merged = download_copernicus_dem(region, tmp_path / "dem_cache", client=client)

    assert merged is not None and merged.exists()
    assert "merged" in merged.name
    with rasterio.open(merged) as ds:
        assert ds.bounds.left <= 89.1
        assert ds.bounds.right >= 90.9


def test_download_copernicus_dem_fallback_and_raise(tmp_path: Path):
    spec = BuildJobSpec(
        map_name="dhaka_copernicus_404",
        mode="road",
        geometry={"type": "LineString", "coordinates": [[90.400, 23.750], [90.410, 23.755]]},
    )
    region = prepare_region(spec)
    client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(404)))

    assert download_copernicus_dem(region, tmp_path / "c1", client=client, allow_fallback=True) is None
    with pytest.raises(httpx.HTTPStatusError):
        download_copernicus_dem(region, tmp_path / "c2", client=client, allow_fallback=False)

