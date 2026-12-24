import numpy as np
import pytest
from synthetic_sun import PlantedSpot, full_disk_geometry, render_sun

from ptissunspot.detection import BlankImageError, find_groups


def test_spot_is_measured_where_it_was_planted() -> None:
    geometry = full_disk_geometry()
    planted = PlantedSpot(17.0, -34.0, radius_deg=2.0, umbra_radius_deg=0.9)

    (group,) = find_groups(render_sun(geometry, [planted]), geometry)

    assert group.latitude == pytest.approx(17.0, abs=0.05)
    assert group.longitude == pytest.approx(-34.0, abs=0.05)
    assert group.carrington_longitude == pytest.approx(211.4 - 34.0, abs=0.05)
    assert group.area_msh == pytest.approx(planted.area_msh, rel=0.05)
    assert group.umbra_area_msh == pytest.approx(planted.umbra_area_msh, rel=0.1)
    assert group.spot_count == 1


@pytest.mark.parametrize("longitude", [0.0, 45.0, 65.0])
def test_area_does_not_shrink_with_foreshortening(longitude: float) -> None:
    geometry = full_disk_geometry()
    planted = PlantedSpot(-12.0, longitude, radius_deg=2.5)

    (group,) = find_groups(render_sun(geometry, [planted]), geometry)

    assert group.area_msh == pytest.approx(planted.area_msh, rel=0.05)


def test_quiet_sun_has_no_groups() -> None:
    geometry = full_disk_geometry()
    assert find_groups(render_sun(geometry, []), geometry) == []


def test_leader_and_follower_form_one_group_with_two_spots() -> None:
    geometry = full_disk_geometry()
    leader = PlantedSpot(14.0, 20.0, radius_deg=1.5)
    follower = PlantedSpot(16.0, 14.0, radius_deg=1.0)

    (group,) = find_groups(render_sun(geometry, [leader, follower]), geometry)

    assert group.spot_count == 2
    assert group.area_msh == pytest.approx(
        leader.area_msh + follower.area_msh, rel=0.05
    )
    # From the follower's eastern edge to the leader's western edge.
    assert group.extent_deg == pytest.approx(21.55 - 12.96, abs=0.3)
    # The centre is weighted by area, so it sits nearer the leader.
    assert 17.0 < group.longitude < 20.0


def test_spots_in_opposite_hemispheres_are_separate_groups() -> None:
    geometry = full_disk_geometry()
    spots = [PlantedSpot(9.0, 5.0, 1.5), PlantedSpot(-9.0, 5.0, 1.0)]

    groups = find_groups(render_sun(geometry, spots), geometry)

    assert [round(group.latitude) for group in groups] == [9, -9]


def test_missing_pixels_are_not_spots() -> None:
    # HMI marks pixels it could not reconstruct as NaN.
    geometry = full_disk_geometry()
    image = render_sun(geometry, [])
    image[500:520, 400:420] = np.nan
    assert find_groups(image, geometry) == []


def test_blank_frame_is_rejected() -> None:
    geometry = full_disk_geometry()
    with pytest.raises(BlankImageError, match="no usable pixels on the solar disk"):
        find_groups(np.full((1024, 1024), np.nan), geometry)
