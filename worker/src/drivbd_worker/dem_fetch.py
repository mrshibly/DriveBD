"""Copernicus GLO-30 DEM resampler and 16-bit BeamNG heightmap writer."""

from dataclasses import dataclass
import math
from pathlib import Path
import httpx
import numpy as np
from PIL import Image
import rasterio
from rasterio.merge import merge as rasterio_merge
from rasterio.warp import Resampling, reproject
from scipy.ndimage import distance_transform_edt, gaussian_filter

from drivbd_worker.geometry import ProjectedRegion

_COPERNICUS_BASE_URL = "https://copernicus-dem-30m.s3.amazonaws.com"


@dataclass(frozen=True)
class TerrainGrid:
    """Resampled local elevation grid and height scaling metadata for BeamNG terrain."""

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
    """Resample a DEM GeoTIFF (or flat 8 m fallback) onto a square grid and write 16-bit PNG."""
    minx, miny, maxx, maxy = region.region_utm.bounds
    half_span = max(abs(minx), abs(maxx), abs(miny), abs(maxy), 256.0)
    span_m = 2.0 * half_span
    meters_per_pixel = span_m / size_px

    if dem_tif_path is not None:
        if not dem_tif_path.exists():
            raise FileNotFoundError(f"DEM file not found: {dem_tif_path}")
        dst = np.full((size_px, size_px), np.nan, dtype=np.float32)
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
                src_nodata=src.nodata,
                dst_transform=dst_transform,
                dst_crs=f"EPSG:{region.utm_epsg}",
                dst_nodata=np.nan,
                resampling=Resampling.bilinear,
            )
        invalid = ~np.isfinite(dst)
        if np.all(invalid):
            elev = np.full((size_px, size_px), 8.0, dtype=np.float32)
        else:
            if np.any(invalid):
                indices = distance_transform_edt(invalid, return_distances=False, return_indices=True)
                dst = dst[tuple(indices)]
            elev = gaussian_filter(dst, sigma=1.2)
    else:
        # Dhaka baseline ~8m ASL when no DEM tile is supplied in offline tests
        elev = np.full((size_px, size_px), 8.0, dtype=np.float32)

    min_h = float(np.min(elev))
    max_h = max(float(np.max(elev)), min_h + 10.0)
    norm = np.clip((elev - min_h) / (max_h - min_h), 0.0, 1.0)
    uint16_img = (norm * 65535.0).astype(np.uint16)

    out_png_path.parent.mkdir(parents=True, exist_ok=True)
    # Omit explicit mode="I;16": Pillow >= 13 infers rawmode I;16 from uint16 and rejects mode="I;16".
    Image.fromarray(uint16_img).save(out_png_path)

    return TerrainGrid(
        elevations_m=elev,
        size_px=size_px,
        meters_per_pixel=meters_per_pixel,
        min_height_m=min_h,
        max_height_m=max_h,
    )


def sample_elevation_m(grid: TerrainGrid, x: float, y: float) -> float:
    """Sample nearest-grid elevation (meters) at local coordinates (x, y) centered on origin."""
    half_span = (grid.size_px * grid.meters_per_pixel) / 2.0
    col = int(np.clip((x + half_span) / grid.meters_per_pixel, 0, grid.size_px - 1))
    row = int(np.clip((half_span - y) / grid.meters_per_pixel, 0, grid.size_px - 1))
    return float(grid.elevations_m[row, col])


def _copernicus_tile_name(lat: int, lon: int) -> str:
    """Format the 1x1 degree Copernicus GLO-30 COG tile identifier."""
    ns = f"N{lat:02d}" if lat >= 0 else f"S{abs(lat):02d}"
    ew = f"E{lon:03d}" if lon >= 0 else f"W{abs(lon):03d}"
    return f"Copernicus_DSM_COG_10_{ns}_00_{ew}_00_DEM"


def download_copernicus_dem(
    region: ProjectedRegion,
    cache_dir: Path,
    client: httpx.Client | None = None,
    allow_fallback: bool = True,
) -> Path | None:
    """Download and cache Copernicus GLO-30 1x1 deg DEM tile(s) covering region.bbox_wgs84."""
    min_lon, min_lat, max_lon, max_lat = region.bbox_wgs84
    lat_min, lat_max = math.floor(min_lat), math.floor(max_lat)
    lon_min, lon_max = math.floor(min_lon), math.floor(max_lon)

    cache_dir.mkdir(parents=True, exist_ok=True)
    tile_coords = [
        (lat, lon)
        for lat in range(lat_min, lat_max + 1)
        for lon in range(lon_min, lon_max + 1)
    ]

    tile_paths: list[Path] = []
    own_client = client is None
    http = client or httpx.Client(timeout=60.0, follow_redirects=True)
    try:
        for lat, lon in tile_coords:
            tile_name = _copernicus_tile_name(lat, lon)
            tile_path = cache_dir / f"{tile_name}.tif"
            if not tile_path.exists() or tile_path.stat().st_size == 0:
                url = f"{_COPERNICUS_BASE_URL}/{tile_name}/{tile_name}.tif"
                try:
                    resp = http.get(url)
                    resp.raise_for_status()
                except httpx.HTTPError:
                    if allow_fallback:
                        return None
                    raise
                tile_path.write_bytes(resp.content)
            tile_paths.append(tile_path)
    finally:
        if own_client:
            http.close()

    if len(tile_paths) == 1:
        return tile_paths[0]

    merged_path = cache_dir / f"copernicus_merged_{lat_min}_{lat_max}_{lon_min}_{lon_max}.tif"
    if not merged_path.exists():
        datasets = [rasterio.open(p) for p in tile_paths]
        try:
            mosaic, out_transform = rasterio_merge(datasets)
            out_meta = datasets[0].meta.copy()
            out_meta.update(
                {
                    "driver": "GTiff",
                    "height": mosaic.shape[1],
                    "width": mosaic.shape[2],
                    "transform": out_transform,
                }
            )
            with rasterio.open(merged_path, "w", **out_meta) as dst:
                dst.write(mosaic)
        finally:
            for ds in datasets:
                ds.close()
    return merged_path

