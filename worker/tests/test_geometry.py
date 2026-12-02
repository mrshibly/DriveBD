import pytest
from shapely.geometry import LineString, Point
from drivbd_worker.config import BuildJobSpec
from drivbd_worker.geometry import GeometryLimitError, prepare_region, wgs84_to_local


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
    assert region.centerline_utm is not None
    assert region.region_utm.centroid.x == pytest.approx(0.0, abs=1e-6)
    assert region.region_utm.centroid.y == pytest.approx(0.0, abs=1e-6)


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


def test_western_bd_area_uses_utm_45n_and_centers_origin():
    # ~2km x 2km box in Khulna (lon < 90.0 -> EPSG:32645)
    spec = BuildJobSpec(
        map_name="khulna_center",
        mode="area",
        geometry={
            "type": "Polygon",
            "coordinates": [[
                [89.54, 22.80],
                [89.56, 22.80],
                [89.56, 22.82],
                [89.54, 22.82],
                [89.54, 22.80],
            ]],
        },
    )
    region = prepare_region(spec)
    assert region.utm_epsg == 32645
    assert region.length_km is None
    assert region.centerline_utm is None
    assert 3.0 < region.area_km2 < 6.0
    assert region.region_utm.is_valid
    assert region.region_utm.centroid.x == pytest.approx(0.0, abs=1e-6)
    assert region.region_utm.centroid.y == pytest.approx(0.0, abs=1e-6)


def test_invalid_or_empty_geometry_raises():
    # Self-intersecting bowtie polygon
    bowtie = BuildJobSpec(
        map_name="bad_bowtie",
        mode="area",
        geometry={
            "type": "Polygon",
            "coordinates": [[
                [90.39, 23.75],
                [90.41, 23.77],
                [90.41, 23.75],
                [90.39, 23.77],
                [90.39, 23.75],
            ]],
        },
    )
    with pytest.raises(GeometryLimitError, match="empty or invalid"):
        prepare_region(bowtie)

    empty_line = BuildJobSpec(
        map_name="empty_line",
        mode="road",
        geometry={"type": "LineString", "coordinates": []},
    )
    with pytest.raises(GeometryLimitError, match="empty or invalid"):
        prepare_region(empty_line)


def test_mismatched_geometry_type_for_mode_raises():
    polygon_in_road = BuildJobSpec(
        map_name="poly_road",
        mode="road",
        geometry={
            "type": "Polygon",
            "coordinates": [[
                [90.39, 23.75],
                [90.40, 23.75],
                [90.40, 23.76],
                [90.39, 23.76],
                [90.39, 23.75],
            ]],
        },
    )
    with pytest.raises(GeometryLimitError, match="LineString"):
        prepare_region(polygon_in_road)

    line_in_area = BuildJobSpec(
        map_name="line_area",
        mode="area",
        geometry={
            "type": "LineString",
            "coordinates": [[90.3980, 23.7500], [90.4150, 23.7580]],
        },
    )
    with pytest.raises(GeometryLimitError, match="Polygon"):
        prepare_region(line_in_area)


def test_wgs84_to_local_transforms_2d_and_3d_geometries():
    spec = BuildJobSpec(
        map_name="dhaka_local_check",
        mode="road",
        geometry={
            "type": "LineString",
            "coordinates": [[90.3980, 23.7500], [90.4150, 23.7580]],
        },
    )
    region = prepare_region(spec)

    local_line = wgs84_to_local(
        LineString([[90.3980, 23.7500], [90.4150, 23.7580]]),
        region.utm_epsg,
        region.origin_utm,
    )
    assert local_line.equals_exact(region.centerline_utm, tolerance=1e-6)

    local_pt_3d = wgs84_to_local(
        Point(90.4065, 23.7540, 12.5),
        region.utm_epsg,
        region.origin_utm,
    )
    assert local_pt_3d.has_z
    assert local_pt_3d.z == pytest.approx(12.5)
    assert abs(local_pt_3d.x) < 100.0
    assert abs(local_pt_3d.y) < 100.0
