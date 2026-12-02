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

