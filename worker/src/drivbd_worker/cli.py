"""Command-line entrypoint for running the DrivBD BeamNG.drive build pipeline."""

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
    """Parse CLI arguments, execute the map build pipeline, and write the output zip."""
    parser = argparse.ArgumentParser(description="DrivBD BeamNG.drive map builder CLI")
    parser.add_argument("--job", type=Path, required=True, help="Path to BuildJobSpec JSON")
    parser.add_argument("--dem", type=Path, default=None, help="Optional local Copernicus DEM GeoTIFF")
    parser.add_argument("--out", type=Path, default=Path("./build"), help="Output directory")
    args = parser.parse_args()

    spec = BuildJobSpec.model_validate(json.loads(args.job.read_text(encoding="utf-8")))
    region = prepare_region(spec)
    osm = fetch_osm_bundle(region, cache_dir=args.out / "cache" / spec.map_name)
    grid = build_terrain_grid(region, dem_tif_path=args.dem, out_png_path=args.out / "heightmap.png")
    roads = process_roads(osm.roads, grid)
    level_dir = export_beamng_level(spec, region, grid, roads, osm.buildings, out_root=args.out)
    zip_path = package_level_zip(level_dir, spec.map_name, args.out / f"{spec.map_name}.zip")
    print(f"Built {zip_path} ({zip_path.stat().st_size / 1_048_576:.2f} MB)")


if __name__ == "__main__":
    main()
