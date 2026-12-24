from datetime import date

import pytest

from ptissunspot.detection import SunspotGroup
from ptissunspot.noaa import NoaaRegion
from ptissunspot.validation import (
    DayComparison,
    NothingMatchedError,
    match_regions,
    summarize,
)

DAY = date(2026, 12, 10)


def group(latitude: float, longitude: float, area: float = 100.0) -> SunspotGroup:
    return SunspotGroup(latitude, longitude, 0.0, 5.0, area, 10.0, 3)


def region(number: int, latitude: int, longitude: int, area: int = 100) -> NoaaRegion:
    return NoaaRegion(DAY, number, latitude, longitude, area, 3)


def test_each_group_goes_to_its_nearest_region() -> None:
    north, south = group(12.2, 30.4), group(-9.6, 31.0)
    day = match_regions([south, north], [region(1, 12, 30), region(2, -10, 31)])
    assert [(m.region.number, m.group) for m in day.matches] == [(1, north), (2, south)]
    assert day.missed == []
    assert day.unlisted == []


def test_a_group_is_matched_only_once() -> None:
    # NOAA splits what we see as one group into two regions.
    day = match_regions([group(10, 20)], [region(1, 10, 20), region(2, 10, 24)])
    assert [m.region.number for m in day.matches] == [1]
    assert [r.number for r in day.missed] == [2]


def test_distant_group_is_unlisted_and_region_missed() -> None:
    day = match_regions([group(10, 20)], [region(1, 10, 28)])
    assert day.matches == []
    assert [r.number for r in day.missed] == [1]
    assert day.unlisted == [group(10, 20)]


def test_longitude_differences_count_less_at_high_latitude() -> None:
    # 8 degrees of longitude at latitude 60 are 4 degrees on the sphere.
    day = match_regions([group(60, 20)], [region(1, 60, 28)])
    assert day.matches[0].separation_deg == pytest.approx(4.0, abs=0.01)


def test_near_limb_regions_and_groups_are_not_scored() -> None:
    day = match_regions([group(10, 74)], [region(1, -10, 74)])
    assert day.missed == []
    assert day.unlisted == []


def test_group_inside_the_cutoff_whose_region_is_outside_is_not_unlisted() -> None:
    # 11 December 2026: NOAA had 4590 at W74 and we measured it at W69.7.
    day = match_regions([group(16.8, 69.7)], [region(4590, 16, 74)])
    assert day == DayComparison(matches=[], missed=[], unlisted=[])


def test_summary_of_two_days() -> None:
    first = match_regions(
        [group(12, 31, area=150), group(-20, 0)], [region(1, 12, 30, area=100)]
    )
    second = match_regions(
        [group(12, 45, area=130)], [region(1, 12, 44, area=100), region(2, 5, 5)]
    )

    summary = summarize([first, second])

    assert summary.regions == 3
    assert summary.matched == 2
    assert summary.unlisted == 1
    assert summary.median_separation_deg == pytest.approx(0.98, abs=0.01)
    assert summary.median_area_ratio == pytest.approx(1.4)


def test_summary_without_any_match_is_an_error() -> None:
    with pytest.raises(NothingMatchedError, match="no NOAA region was matched"):
        summarize([match_regions([], [region(1, 10, 10)])])
