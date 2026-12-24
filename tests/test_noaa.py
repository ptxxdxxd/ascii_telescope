import json
from datetime import date
from pathlib import Path

import pytest

from ptissunspot.noaa import NoaaError, NoaaRegion, parse_regions

SAVED = Path(__file__).parents[1] / "validation" / "noaa_regions_2026-12-24.json"


def test_west_is_positive_as_on_our_side() -> None:
    # The feed's own longitude field has the opposite sign: S03W32 is -32.
    regions = parse_regions(SAVED.read_bytes())
    assert NoaaRegion(date(2026, 12, 10), 4587, -3, 32, 300, 9) in regions
    assert NoaaRegion(date(2026, 11, 25), 4582, 18, -36, 10, 1) in regions


def test_regions_without_spots_are_left_out() -> None:
    # 4582 had lost its spots by 28 November but stayed on the list.
    regions = parse_regions(SAVED.read_bytes())
    numbers = {r.number for r in regions if r.observed == date(2026, 11, 28)}
    assert numbers == {4583, 4584, 4585}


def test_regions_past_the_limb_are_left_out() -> None:
    # S03W0* marks a region that has rotated out of view, listed with the
    # area it had when last seen.
    regions = parse_regions(SAVED.read_bytes())
    numbers = {r.number for r in regions if r.observed == date(2026, 12, 15)}
    assert numbers == {4588, 4592, 4593}


def test_unreadable_location_is_reported_with_its_entry() -> None:
    row = {
        "observed_date": "2026-12-10",
        "region": 4587,
        "location": "X03W32",
        "area": 300,
        "number_spots": 9,
    }
    with pytest.raises(NoaaError, match=r"unexpected entry .*X03W32"):
        parse_regions(json.dumps([row]).encode())


def test_row_without_an_expected_field_is_reported() -> None:
    with pytest.raises(NoaaError, match="unexpected entry in the region list"):
        parse_regions(b'[{"region": 4587, "location": "S03W32"}]')


def test_reply_that_is_not_json_is_reported() -> None:
    with pytest.raises(NoaaError, match="region list is not JSON"):
        parse_regions(b"<html>")
