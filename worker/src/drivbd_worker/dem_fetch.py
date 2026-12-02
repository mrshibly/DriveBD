"""Copernicus GLO-30 DEM resampler and 16-bit BeamNG heightmap writer."""

from dataclasses import dataclass
from pathlib import Path
import numpy as np
from PIL import Image
import rasterio
from rasterio.warp import Resampling, reproject
from scipy.ndimage import distance_transform_edt, gaussian_filter

from drivbd_worker.geometry import ProjectedRegion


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

