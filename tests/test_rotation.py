from datetime import datetime, timedelta

import numpy as np
import pytest

from ptissunspot.detection import SunspotGroup
from ptissunspot.rotation import (
    CARRINGTON_DEG_PER_DAY,
    TooFewTracksError,
    fit_rotation,
    track_groups,
)

START = datetime(2026, 11, 1)
EQUATOR_RATE = 14.52
LATITUDE_TERM = -2.84


def group_at(latitude: float, longitude: float, carrington: float) -> SunspotGroup:
    return SunspotGroup(
        latitude=latitude,
        longitude=longitude,
        carrington_longitude=carrington % 360,
        extent_deg=5.0,
        area_msh=200.0,
        umbra_area_msh=30.0,
        spot_count=3,
    )


def rotating_sun(
    latitudes: list[float], days: int, jitter_deg: float = 0.0
) -> list[tuple[datetime, list[SunspotGroup]]]:
    """Daily observations of groups that follow a known rotation law."""
    noise = np.random.default_rng(1610)
    frames: list[tuple[datetime, list[SunspotGroup]]] = []
    for day in range(days):
        groups: list[SunspotGroup] = []
        for index, latitude in enumerate(latitudes):
            rate = EQUATOR_RATE + LATITUDE_TERM * np.sin(np.radians(latitude)) ** 2
            drift = (rate - CARRINGTON_DEG_PER_DAY) * day
            wobble = noise.normal(0, jitter_deg)
            # Starting at 355 makes some tracks cross 360.
            carrington = 355 + 20 * index + drift + wobble
            # About 13.2 degrees a day as seen from the moving Earth.
            groups.append(group_at(latitude, -60 + 13.2 * day, carrington))
        frames.append((START + timedelta(days=day), groups))
    return frames


def test_known_rotation_law_is_recovered() -> None:
    frames = rotating_sun([-28, -19, -11, 4, 9, 16, 24, 31], days=9)

    law = fit_rotation(track_groups(frames))

    assert law.equator_rate == pytest.approx(EQUATOR_RATE, abs=1e-6)
    assert law.latitude_term == pytest.approx(LATITUDE_TERM, abs=1e-6)
    assert law.track_count == 8


def test_quoted_uncertainty_covers_the_error_from_position_noise() -> None:
    frames = rotating_sun(
        [-28, -19, -11, 4, 9, 16, 24, 31, -7, 13], days=9, jitter_deg=0.3
    )

    law = fit_rotation(track_groups(frames))

    assert 0 < law.equator_rate_error < 0.1
    assert abs(law.equator_rate - EQUATOR_RATE) < 3 * law.equator_rate_error
    assert abs(law.latitude_term - LATITUDE_TERM) < 3 * law.latitude_term_error


def test_groups_near_the_limb_are_left_out_of_tracks() -> None:
    frames = rotating_sun([10.0], days=11)
    (track,) = track_groups(frames)
    # Longitudes run from -60 to +72; the last one is past the limit.
    assert track.days[-1] == 9.0


def test_group_missed_for_one_day_keeps_its_track() -> None:
    frames = rotating_sun([10.0], days=8)
    frames[3] = (frames[3][0], [])
    (track,) = track_groups(frames)
    assert len(track.days) == 7


def test_new_group_at_the_same_place_a_week_later_is_a_new_track() -> None:
    first = [group_at(10, -10, 50)]
    later = [group_at(10, -10, 50)]
    frames = [
        *((START + timedelta(days=day), first) for day in range(4)),
        *((START + timedelta(days=day), later) for day in range(12, 16)),
    ]
    assert len(track_groups(frames)) == 2


def test_too_few_tracks_to_fit_is_an_error() -> None:
    tracks = track_groups(rotating_sun([10.0, 20.0], days=8))
    with pytest.raises(
        TooFewTracksError, match="needs at least 3 tracked groups, got 2"
    ):
        fit_rotation(tracks)
