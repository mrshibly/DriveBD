from pathlib import Path
import numpy as np
from PIL import Image
from shapely.geometry import LineString, Point, Polygon

from drivbd_worker.config import BuildJobSpec
from drivbd_worker.geometry import prepare_region
from drivbd_worker.landcover_fetch import LandCoverSummary, generate_landcover_masks


def test_generate_landcover_masks_creates_pngs_and_scatters_trees_outside_exclusions(tmp_path: Path):
    spec = BuildJobSpec(
        map_name="dhaka_lc",
        mode="area",
        geometry={
            "type": "Polygon",
            "coordinates": [
                [[90.400, 23.750], [90.410, 23.750], [90.410, 23.760], [90.400, 23.760], [90.400, 23.750]]
            ],
        },
    )
    region = prepare_region(spec)
    water_poly = Polygon([(-100, -100), (100, -100), (100, 100), (-100, 100), (-100, -100)])
    building_poly = Polygon([(150, 150), (200, 150), (200, 200), (150, 200), (150, 150)])
    road_line = LineString([(-300, 0), (300, 0)])

    summary = generate_landcover_masks(
        region=region,
        osm_water=[{"id": 1, "geom": water_poly, "tags": {"natural": "water"}}],
        size_px=128,
        out_dir=tmp_path / "lc",
        roads=[{"id": 2, "geom": road_line, "tags": {"highway": "primary"}}],
        buildings=[{"id": 3, "geom": building_poly, "tags": {"building": "yes"}}],
        osm_trees=[(250.0, 250.0), (0.0, 0.0)],  # (0,0) is inside water, should be filtered out
        include_trees=True,
    )

    assert isinstance(summary, LandCoverSummary)
    for mask_path in (
        summary.grass_mask_path,
        summary.urban_mask_path,
        summary.water_mask_path,
        summary.trees_mask_path,
    ):
        assert mask_path.exists()
        img = Image.open(mask_path)
        assert img.size == (128, 128)
        assert img.mode == "L"

    assert summary.water_coverage_ratio > 0.0
    assert summary.urban_coverage_ratio > 0.0
    assert len(summary.tree_points) >= 20
    assert (250.0, 250.0) in summary.tree_points
    assert (0.0, 0.0) not in summary.tree_points

    for tx, ty in summary.tree_points:
        pt = Point(tx, ty)
        assert not water_poly.contains(pt)
        assert not building_poly.buffer(2.0).contains(pt)
        assert not road_line.buffer(6.5).contains(pt)


def test_generate_landcover_masks_skips_trees_when_disabled(tmp_path: Path):
    spec = BuildJobSpec(
        map_name="dhaka_no_trees",
        mode="road",
        geometry={"type": "LineString", "coordinates": [[90.400, 23.750], [90.405, 23.752]]},
    )
    region = prepare_region(spec)
    summary = generate_landcover_masks(
        region=region,
        osm_water=[],
        size_px=64,
        out_dir=tmp_path / "lc",
        include_trees=False,
    )
    assert summary.tree_points == []
    assert summary.tree_coverage_ratio == 0.0
    arr = np.array(Image.open(summary.trees_mask_path))
    assert np.all(arr == 0)
